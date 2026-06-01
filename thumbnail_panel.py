"""
サムネイルパネル - ページ一覧表示
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QListWidget, QListWidgetItem,
    QLabel, QSizePolicy
)
from PyQt6.QtCore import Qt, pyqtSignal, QSize, QThread, pyqtSlot
from PyQt6.QtGui import QPixmap, QIcon, QColor
from pdf_document import PDFDocument


class ThumbnailPanel(QWidget):
    """PDFページのサムネイル一覧パネル"""

    page_selected = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: PDFDocument = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        title = QLabel("ページ一覧")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("""
            QLabel {
                font-size: 11px;
                font-weight: bold;
                color: #555;
                padding: 4px;
                background: #e8e8ea;
                border-radius: 4px;
            }
        """)
        layout.addWidget(title)

        self.list_widget = QListWidget()
        self.list_widget.setIconSize(QSize(100, 130))
        self.list_widget.setSpacing(4)
        self.list_widget.setStyleSheet("""
            QListWidget {
                background: #f0f0f2;
                border: none;
                outline: none;
            }
            QListWidget::item {
                background: white;
                border: 1px solid #ddd;
                border-radius: 4px;
                padding: 4px;
                margin: 2px;
            }
            QListWidget::item:selected {
                background: #e8f0fe;
                border: 2px solid #007AFF;
            }
            QListWidget::item:hover {
                background: #f5f5f7;
                border: 1px solid #aaa;
            }
        """)
        self.list_widget.currentRowChanged.connect(self._on_row_changed)
        layout.addWidget(self.list_widget)

        self.setFixedWidth(140)
        self.setStyleSheet("background: #f0f0f2;")

    def load_thumbnails(self, doc: PDFDocument):
        self.doc = doc
        self.list_widget.clear()

        for i in range(doc.page_count):
            item = QListWidgetItem(f"  {i + 1}")
            item.setSizeHint(QSize(120, 150))

            # サムネイル生成（低解像度）
            pixmap = doc.get_page_pixmap(i, zoom=1.0, dpi=36)
            if not pixmap.isNull():
                scaled = pixmap.scaled(
                    100, 130,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation
                )
                item.setIcon(QIcon(scaled))

            self.list_widget.addItem(item)

        if doc.page_count > 0:
            self.list_widget.setCurrentRow(0)

    def set_current_page(self, page_num: int):
        self.list_widget.blockSignals(True)
        self.list_widget.setCurrentRow(page_num)
        self.list_widget.blockSignals(False)

    def _on_row_changed(self, row: int):
        if row >= 0:
            self.page_selected.emit(row)

    def clear(self):
        self.list_widget.clear()
        self.doc = None
