"""
アノテーションリストパネル
コメント一覧の表示・ジャンプ・削除
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QPushButton,
    QMenu, QInputDialog
)
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QColor, QIcon, QFont

from pdfviewer.core.annotations import AnnotationStore, Annotation, AnnotationType


TYPE_ICONS = {
    AnnotationType.TEXT_NOTE.value:  "✎",
    AnnotationType.HIGHLIGHT.value:  "▬",
    AnnotationType.UNDERLINE.value:  "U̲",
    AnnotationType.FREEHAND.value:   "✏",
    AnnotationType.RECTANGLE.value:  "▭",
    AnnotationType.ELLIPSE.value:    "○",
    AnnotationType.ARROW.value:      "→",
    AnnotationType.TEXT_BOX.value:   "T",
    AnnotationType.STAMP.value:      "⬡",
}

TYPE_LABELS = {
    AnnotationType.TEXT_NOTE.value:  "テキスト注釈",
    AnnotationType.HIGHLIGHT.value:  "ハイライト",
    AnnotationType.UNDERLINE.value:  "下線",
    AnnotationType.FREEHAND.value:   "手書き",
    AnnotationType.RECTANGLE.value:  "矩形",
    AnnotationType.ELLIPSE.value:    "楕円",
    AnnotationType.ARROW.value:      "矢印",
    AnnotationType.TEXT_BOX.value:   "テキストボックス",
    AnnotationType.STAMP.value:      "スタンプ",
}


class AnnotationListItem(QListWidgetItem):
    def __init__(self, annot: Annotation):
        super().__init__()
        self.annot = annot
        self._refresh()

    def _refresh(self):
        annot = self.annot
        self.viewKey = (annot.type, annot.page, annot.text, annot.color)
        icon = TYPE_ICONS.get(annot.type, "?")
        label = TYPE_LABELS.get(annot.type, annot.type)
        text_preview = annot.text[:30] + ("…" if len(annot.text) > 30 else "") if annot.text else ""

        display = f"{icon} [{label}]  p.{annot.page + 1}"
        if text_preview:
            display += f"\n    {text_preview}"

        self.setText(display)
        self.setForeground(QColor('#000000'))
        self.setSizeHint(QSize(200, 44))


class AnnotationPanel(QWidget):
    """アノテーション一覧パネル"""

    jump_to_page = pyqtSignal(int)
    annotation_focus = pyqtSignal(object)
    annotation_deleted = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.annot_store: AnnotationStore = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # ヘッダー
        header = QHBoxLayout()
        title = QLabel("コメント一覧")
        title.setStyleSheet("""
            QLabel {
                font-size: 11px;
                font-weight: bold;
                color: #555;
            }
        """)
        header.addWidget(title)
        header.addStretch()

        self.count_label = QLabel("0件")
        self.count_label.setStyleSheet("font-size: 10px; color: #888;")
        header.addWidget(self.count_label)
        layout.addLayout(header)

        # リスト
        self.list_widget = QListWidget()
        self.list_widget.setStyleSheet("""
            QListWidget {
                background: #fafafa;
                border: 1px solid #ddd;
                border-radius: 4px;
                outline: none;
                font-size: 11px;
            }
            QListWidget::item {
                padding: 4px 6px;
                border-bottom: 1px solid #eee;
            }
            QListWidget::item:selected {
                background: #e8f0fe;
                color: #000000;
            }
            QListWidget::item:hover {
                background: #f0f4ff;
            }
        """)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._show_context_menu)
        layout.addWidget(self.list_widget)

        # ボタン行
        btn_layout = QHBoxLayout()
        del_btn = QPushButton("削除")
        del_btn.setFixedHeight(26)
        del_btn.setStyleSheet("""
            QPushButton {
                background: #ff3b30;
                color: white;
                border: none;
                border-radius: 4px;
                font-size: 11px;
                padding: 2px 10px;
            }
            QPushButton:hover { background: #e0352b; }
        """)
        del_btn.clicked.connect(self._delete_selected)
        btn_layout.addStretch()
        btn_layout.addWidget(del_btn)
        layout.addLayout(btn_layout)

        self.setFixedWidth(200)
        self.setStyleSheet("background: #f5f5f7;")

    def refresh(self, annot_store: AnnotationStore):
        """アノテーション一覧を更新"""
        self.annot_store = annot_store
        existing = {self.list_widget.item(i).annot.id: self.list_widget.item(i)
                    for i in range(self.list_widget.count())}
        annotations = sorted(annot_store.get_all(), key=lambda a: (a.page, a.created_at))
        for index, annot in enumerate(annotations):
            item = existing.pop(annot.id, None)
            if item is None:
                item = AnnotationListItem(annot)
                self.list_widget.insertItem(index, item)
            else:
                item.annot = annot
                key = (annot.type, annot.page, annot.text, annot.color)
                if item.viewKey != key:
                    item._refresh()
                if self.list_widget.item(index) is not item:
                    self.list_widget.takeItem(self.list_widget.row(item))
                    self.list_widget.insertItem(index, item)
        for item in existing.values():
            self.list_widget.takeItem(self.list_widget.row(item))
        self.count_label.setText(f"{len(annotations)}件")

    def _on_item_double_clicked(self, item: QListWidgetItem):
        if isinstance(item, AnnotationListItem):
            self.jump_to_page.emit(item.annot.page)
            self.annotation_focus.emit(item.annot)

    def _show_context_menu(self, pos):
        item = self.list_widget.itemAt(pos)
        if not isinstance(item, AnnotationListItem):
            return
        menu = QMenu(self)
        jump_action = menu.addAction("このページへジャンプ")
        edit_action = menu.addAction("テキストを編集")
        menu.addSeparator()
        del_action = menu.addAction("削除")

        action = menu.exec(self.list_widget.mapToGlobal(pos))
        if action == jump_action:
            self.jump_to_page.emit(item.annot.page)
        elif action == edit_action:
            if item.annot.text is not None:
                text, ok = QInputDialog.getMultiLineText(
                    self, "テキスト編集", "テキストを編集:", item.annot.text
                )
                if ok:
                    item.annot.text = text
                    item._refresh()
                    if self.annot_store:
                        self.annot_store.update(item.annot)
        elif action == del_action:
            self._delete_item(item)

    def _delete_selected(self):
        item = self.list_widget.currentItem()
        if isinstance(item, AnnotationListItem):
            self._delete_item(item)

    def _delete_item(self, item: AnnotationListItem):
        annot_id = item.annot.id
        row = self.list_widget.row(item)
        self.list_widget.takeItem(row)
        total = self.list_widget.count()
        self.count_label.setText(f"{total}件")
        if self.annot_store:
            self.annot_store.delete(annot_id)
        self.annotation_deleted.emit(annot_id)

    def clear(self):
        self.list_widget.clear()
        self.count_label.setText("0件")
        self.annot_store = None
