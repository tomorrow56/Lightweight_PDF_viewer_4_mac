"""
PDFドキュメント管理モジュール
PyMuPDFを使用してPDFの読み込み・レンダリングを行う
"""

import fitz  # PyMuPDF
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtCore import QByteArray
import os


class PDFDocument:
    """PDFドキュメントの管理クラス"""

    def __init__(self):
        self.doc = None
        self.file_path = None
        self.current_page = 0
        self.zoom = 1.0
        self._page_cache = {}
        self.displayLists = {}
        self.displayDoc = None
        self.originalAnnotations = []
        self.error = ''
        self.annotationRenderer = None
        self.textCache = {}

    def open(self, file_path: str) -> bool:
        """PDFファイルを開く"""
        try:
            from pdfviewer.core.pdf_annotations import readAnnotations
            candidate = fitz.open(file_path)
            try:
                if not candidate.is_pdf or candidate.needs_pass:
                    raise ValueError('暗号化PDFまたはPDF以外の形式には対応していません。')
                if not candidate.page_count:
                    raise ValueError('ページがありません。')
                originals = readAnnotations(candidate)
                from pdfviewer.core.page_renderer import AnnotationRenderer
                renderer = AnnotationRenderer(candidate, originals)
            except Exception:
                candidate.close()
                raise
            self.close()
            self.doc = candidate
            self.annotationRenderer = renderer
            self.originalAnnotations = originals
            self.file_path = file_path
            self.current_page = 0
            self.error = ''
            return True
        except Exception as e:
            self.error = str(e)
            return False

    def close(self):
        """PDFを閉じる"""
        if self.annotationRenderer is not None:
            self.annotationRenderer.close()
            self.annotationRenderer = None
        self.textCache.clear()
        self.displayLists.clear()
        if self.doc:
            self.doc.close()
            self.doc = None
        if self.displayDoc:
            self.displayDoc.close()
            self.displayDoc = None
        self._page_cache.clear()

    @property
    def page_count(self) -> int:
        """総ページ数"""
        if self.doc:
            return len(self.doc)
        return 0

    @property
    def is_open(self) -> bool:
        return self.doc is not None

    def get_page_pixmap(self, page_num: int, zoom: float = 1.0, dpi: int = 150) -> QPixmap:
        """指定ページをQPixmapとして返す"""
        if not self.doc or page_num < 0 or page_num >= self.page_count:
            return QPixmap()

        cache_key = (page_num, zoom, dpi)
        if cache_key in self._page_cache:
            cached = self._page_cache.pop(cache_key)
            self._page_cache[cache_key] = cached
            return cached

        try:
            page = self.doc[page_num]
            scale = zoom * dpi / 72
            if not 0 < scale <= 20:
                raise ValueError('表示倍率が範囲外です。')
            if page.rect.width * page.rect.height * scale * scale > 50_000_000:
                raise ValueError('描画画像が大きすぎます。倍率を下げてください。')
            mat = fitz.Matrix(scale, scale)
            if page_num not in self.displayLists:
                if next(page.widgets(), None) is None:
                    displayList = page.get_displaylist(annots=False)
                else:
                    with fitz.open() as base:
                        base.insert_pdf(self.doc, from_page=page_num,
                                        to_page=page_num, links=False,
                                        annots=False, widgets=True)
                        displayList = base[0].get_displaylist(annots=True)
                self.displayLists[page_num] = displayList
                if len(self.displayLists) > 3:
                    del self.displayLists[next(iter(self.displayLists))]
            pix = self.displayLists[page_num].get_pixmap(matrix=mat, alpha=False)

            # PyMuPDF pixmap → QPixmap
            from pdfviewer.core.page_renderer import toPixmap
            pixmap = toPixmap(pix)

            # キャッシュに保存（最大10ページ）
            budget = 96 * 1024 * 1024
            size = pixmap.width() * pixmap.height() * 4
            used = sum(p.width() * p.height() * 4
                       for p in self._page_cache.values())
            while self._page_cache and (len(self._page_cache) >= 10
                                       or used + size > budget):
                oldest = next(iter(self._page_cache))
                removed = self._page_cache.pop(oldest)
                used -= removed.width() * removed.height() * 4
            if size <= budget:
                self._page_cache[cache_key] = pixmap
            return pixmap
        except Exception as e:
            print(f"Page render error: {e}")
            return QPixmap()

    def get_page_size(self, page_num: int) -> tuple:
        """ページサイズを返す (width, height) in points"""
        if not self.doc or page_num < 0 or page_num >= self.page_count:
            return (595, 842)  # A4デフォルト
        page = self.doc[page_num]
        rect = page.rect
        return (rect.width, rect.height)

    def get_page_text(self, page_num: int) -> str:
        """ページのテキストを抽出"""
        if not self.doc or page_num < 0 or page_num >= self.page_count:
            return ""
        page = self.doc[page_num]
        return page.get_text()

    def get_page_pixmap_raw(self, page_num: int, zoom: float = 1.0, dpi: int = 150) -> fitz.Pixmap:
        """PyMuPDF Pixmapオブジェクトを返す（キャプチャ用）"""
        if not self.doc or page_num < 0 or page_num >= self.page_count:
            return None
        page = self.doc[page_num]
        mat = fitz.Matrix(zoom * dpi / 72, zoom * dpi / 72)
        return page.get_pixmap(matrix=mat, alpha=False)

    def get_metadata(self) -> dict:
        """PDFメタデータを返す"""
        if not self.doc:
            return {}
        return self.doc.metadata

    def getCharacters(self, pageNumber):
        if pageNumber not in self.textCache:
            page = self.doc[pageNumber]
            words = []
            blocks = page.get_text('rawdict', sort=True)['blocks']
            for blockIndex, block in enumerate(blocks):
                for lineIndex, line in enumerate(block.get('lines', [])):
                    for span in line['spans']:
                        for char in span['chars']:
                            rect = fitz.Rect(char['bbox']) * page.rotation_matrix
                            quad = fitz.recover_char_quad(line['dir'], span, char)
                            points = [list(p * page.rotation_matrix) for p in quad]
                            words.append((*tuple(rect), char['c'], blockIndex,
                                          lineIndex, points))
            self.textCache[pageNumber] = words
            if len(self.textCache) > 10:
                del self.textCache[next(iter(self.textCache))]
        return self.textCache[pageNumber]

    def invalidate_cache(self):
        """キャッシュをクリア"""
        self._page_cache.clear()
