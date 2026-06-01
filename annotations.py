"""
アノテーション（注釈・コメント）データモデル
"""

import json
import uuid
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

    def save(self, path: str):
        """アノテーションをJSONファイルに保存"""
        data = {
            "version": "1.0",
            "pdf_path": self._pdf_path,
            "annotations": [a.to_dict() for a in self._annotations]
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def load(self, path: str):
        """アノテーションをJSONファイルから読み込む"""
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._annotations = [Annotation.from_dict(a) for a in data.get("annotations", [])]
        except Exception as e:
            print(f"Annotation load error: {e}")
            self._annotations = []

    def _auto_save(self):
        """自動保存"""
        if self._pdf_path:
            annot_path = self._get_annot_path(self._pdf_path)
            if annot_path:
                try:
                    self.save(annot_path)
                except Exception as e:
                    print(f"Auto-save error: {e}")

    def clear(self):
        self._annotations = []
