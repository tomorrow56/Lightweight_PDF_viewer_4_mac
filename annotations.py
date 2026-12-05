"""
アノテーション（注釈・コメント）データモデル
"""

import json
import copy
import os
import tempfile
import math
import uuid
import re
from dataclasses import dataclass, field, asdict
from typing import List, Optional
from enum import Enum


class AnnotationType(Enum):
    TEXT_NOTE = "text_note"        # テキスト付箋
    HIGHLIGHT = "highlight"        # ハイライト
    UNDERLINE = "underline"        # 下線
    FREEHAND = "freehand"          # フリーハンド描画
    RECTANGLE = "rectangle"        # 矩形
    ELLIPSE = "ellipse"            # 楕円
    ARROW = "arrow"                # 矢印
    TEXT_BOX = "text_box"          # テキストボックス
    STAMP = "stamp"                # スタンプ


@dataclass
class Point:
    x: float
    y: float

    def to_dict(self):
        return {"x": self.x, "y": self.y}

    @classmethod
    def from_dict(cls, d):
        return cls(x=d["x"], y=d["y"])


@dataclass
class Annotation:
    """アノテーションの基底データクラス"""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    type: str = AnnotationType.TEXT_NOTE.value
    page: int = 0
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0
    color: str = "#FFD700"         # 色 (hex)
    opacity: float = 0.8
    text: str = ""                 # テキスト内容
    author: str = ""
    points: List[dict] = field(default_factory=list)  # フリーハンド用
    font_size: int = 12
    line_width: int = 2
    created_at: str = ""
    modified_at: str = ""
    source_xref: int = 0
    quads: List[list] = field(default_factory=list)
    line_ends: List[int] = field(default_factory=lambda: [0, 5])

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


class AnnotationStore:
    """アノテーションの保存・管理クラス"""

    def __init__(self):
        self._annotations: List[Annotation] = []
        self._pdf_path: Optional[str] = None
        self.onChanged = None
        self._snapshot = []
        self._saved = []
        self._undo = []
        self._redo = []
        self.loadError = None

    def set_pdf(self, pdf_path: str):
        """PDFファイルに紐付けてアノテーションを読み込む"""
        self._pdf_path = pdf_path
        self._annotations = []
        annot_path = self._get_annot_path(pdf_path)
        if annot_path and __import__("os").path.exists(annot_path):
            self.load(annot_path)

    def _get_annot_path(self, pdf_path: str) -> Optional[str]:
        """アノテーションファイルのパスを返す"""
        if not pdf_path:
            return None
        base = __import__("os").path.splitext(pdf_path)[0]
        return base + ".pdfannot"

    def add(self, annotation: Annotation):
        """アノテーションを追加"""
        import datetime
        now = datetime.datetime.now().isoformat()
        if not annotation.created_at:
            annotation.created_at = now
        annotation.modified_at = now
        self._annotations.append(annotation)
        self._auto_save()

    def update(self, annotation: Annotation):
        """アノテーションを更新"""
        import datetime
        annotation.modified_at = datetime.datetime.now().isoformat()
        for i, a in enumerate(self._annotations):
            if a.id == annotation.id:
                self._annotations[i] = annotation
                break
        self._auto_save()

    def delete(self, annotation_id: str):
        """アノテーションを削除"""
        self._annotations = [a for a in self._annotations if a.id != annotation_id]
        self._auto_save()

    def get_page_annotations(self, page: int) -> List[Annotation]:
        """指定ページのアノテーションを返す"""
        return [a for a in self._annotations if a.page == page]

    def get_all(self) -> List[Annotation]:
        return list(self._annotations)

    def save(self, path: str, recoveryPending=None):
        """アノテーションをJSONファイルに保存"""
        data = {
            "version": "1.0",
            "pdf_path": self._pdf_path,
            "annotations": [a.to_dict() for a in self._annotations]
        }
        data['version'] = '2.0'
        if recoveryPending is not None:
            data['recovery_pending'] = recoveryPending
        directory = os.path.dirname(os.path.abspath(path))
        fd, temporary = tempfile.mkstemp(dir=directory, suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def load(self, path: str):
        """アノテーションをJSONファイルから読み込む"""
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get('version') not in ('1.0', '2.0'):
                raise ValueError('未対応の注釈ファイル形式です。')
            items = [Annotation.from_dict(a) for a in data['annotations']]
            for item in items:
                values = (item.x, item.y, item.width, item.height,
                          item.opacity, item.font_size, item.line_width)
                if (item.type not in {t.value for t in AnnotationType}
                        or not isinstance(item.page, int) or item.page < 0
                        or not all(math.isfinite(v) for v in values)
                        or not 0 <= item.opacity <= 1
                        or not 1 <= item.font_size <= 500
                        or not 0 < item.line_width <= 100):
                    raise ValueError('注釈データが不正です。')
                if (not isinstance(item.color, str)
                        or not re.fullmatch(r'#[0-9a-fA-F]{6}', item.color)
                        or not all(isinstance(value, str) for value in (
                            item.id, item.text, item.author,
                            item.created_at, item.modified_at))
                        or not isinstance(item.source_xref, int)
                        or item.source_xref < 0):
                    raise ValueError('注釈の色・文字・識別子が不正です。')
                if (not isinstance(item.line_ends, list)
                        or len(item.line_ends) != 2
                        or any(not isinstance(end, int) or not 0 <= end <= 9
                               for end in item.line_ends)):
                    raise ValueError('線の端点形式が不正です。')
                if not isinstance(item.points, list) or not isinstance(item.quads, list):
                    raise ValueError('注釈の点列が不正です。')
                for point in item.points:
                    if not all(math.isfinite(point[key]) for key in ('x', 'y')):
                        raise ValueError('手書きの座標が不正です。')
                for quad in item.quads:
                    if len(quad) != 4 or any(
                            len(point) != 2 or not all(map(math.isfinite, point))
                            for point in quad):
                        raise ValueError('文字マークアップの座標が不正です。')
                if item.type == 'freehand' and len(item.points) < 2:
                    raise ValueError('手書きの点列が不足しています。')
            if data['version'] == '1.0':
                factor = 72 / 150
                for item in items:
                    for key in ('x', 'y', 'width', 'height'):
                        setattr(item, key, getattr(item, key) * factor)
                    for point in item.points:
                        point['x'] *= factor
                        point['y'] *= factor
            self._annotations = items
            self.loadError = None
        except Exception as e:
            self.loadError = str(e)
            raise ValueError(f'注釈ファイルを読み込めません: {e}') from e

    def _auto_save(self):
        """自動保存"""
        current = copy.deepcopy(self._annotations)
        if current != self._snapshot:
            self._undo.append(self._snapshot)
            self._undo = self._undo[-100:]
            self._redo.clear()
            self._snapshot = current
            self._notify()

    def _notify(self):
        if self.onChanged:
            self.onChanged()

    @property
    def dirty(self):
        return self._annotations != self._saved

    @property
    def canUndo(self):
        return bool(self._undo)

    @property
    def canRedo(self):
        return bool(self._redo)

    def reset(self, items, path=None):
        self._annotations = copy.deepcopy(items)
        self._pdf_path = path
        self._snapshot = copy.deepcopy(items)
        self._saved = copy.deepcopy(items)
        self._undo.clear()
        self._redo.clear()

    def replaceAll(self, items):
        self._annotations = copy.deepcopy(items)
        self._auto_save()

    def markSaved(self):
        self._saved = copy.deepcopy(self._annotations)
        self._notify()

    def undo(self):
        if self._undo:
            self._redo.append(copy.deepcopy(self._snapshot))
            self._annotations = copy.deepcopy(self._undo.pop())
            self._snapshot = copy.deepcopy(self._annotations)
            self._notify()

    def redo(self):
        if self._redo:
            self._undo.append(copy.deepcopy(self._snapshot))
            self._annotations = copy.deepcopy(self._redo.pop())
            self._snapshot = copy.deepcopy(self._annotations)
            self._notify()

    def clear(self):
        self.reset([])
