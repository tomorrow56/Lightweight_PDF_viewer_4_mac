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

    def open(self, file_path: str) -> bool:
        """PDFファイルを開く"""
        try:
            if self.doc:
                self.doc.close()
            self._page_cache.clear()
            self.doc = fitz.open(file_path)
            self.file_path = file_path
            self.current_page = 0
            return True
        except Exception as e:
            print(f"PDF open error: {e}")
            return False

    def close(self):
        """PDFを閉じる"""
        if self.doc:
            self.doc.close()
            self.doc = None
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
            return self._page_cache[cache_key]

        try:
            page = self.doc[page_num]
            mat = fitz.Matrix(zoom * dpi / 72, zoom * dpi / 72)
            pix = page.get_pixmap(matrix=mat, alpha=False)

            # PyMuPDF pixmap → QPixmap
            img_data = pix.tobytes("ppm")
            qimg = QImage.fromData(QByteArray(img_data))
            pixmap = QPixmap.fromImage(qimg)

            # キャッシュに保存（最大10ページ）
            if len(self._page_cache) >= 10:
                oldest = next(iter(self._page_cache))
                del self._page_cache[oldest]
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

    def invalidate_cache(self):
        """キャッシュをクリア"""
        self._page_cache.clear()
