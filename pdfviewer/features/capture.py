"""
ページキャプチャ機能モジュール
PDFページをPNG/JPEGとして保存する
"""

import os
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QSpinBox, QFileDialog, QGroupBox, QCheckBox,
    QProgressDialog, QMessageBox, QSlider, QScrollArea,
    QWidget, QRubberBand
)
from PyQt6.QtCore import Qt, QRect, QSize, QPoint, pyqtSignal
from PyQt6.QtGui import QPixmap, QPainter, QColor, QPen, QBrush

from pdfviewer.core.pdf_document import PDFDocument
from pdfviewer.core.annotations import AnnotationStore, Annotation, AnnotationType
from pdfviewer.ui.page_widget import PageCanvas


class CaptureDialog(QDialog):
    """ページキャプチャダイアログ"""

    def __init__(self, doc: PDFDocument, annot_store: AnnotationStore,
                 current_page: int, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.annot_store = annot_store
        self.current_page = current_page
        self.setWindowTitle("ページキャプチャ")
        self.setMinimumWidth(500)
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # ─── キャプチャ対象 ───
        target_group = QGroupBox("キャプチャ対象")
        target_layout = QVBoxLayout(target_group)

        self.scope_combo = QComboBox()
        self.scope_combo.addItems([
            "現在のページ",
            "すべてのページ",
            "ページ範囲を指定",
        ])
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)
        target_layout.addWidget(self.scope_combo)

        range_widget = QWidget()
        range_layout = QHBoxLayout(range_widget)
        range_layout.setContentsMargins(0, 0, 0, 0)
        range_layout.addWidget(QLabel("開始:"))
        self.start_spin = QSpinBox()
        self.start_spin.setMinimum(1)
        self.start_spin.setMaximum(self.doc.page_count)
        self.start_spin.setValue(self.current_page + 1)
        range_layout.addWidget(self.start_spin)
        range_layout.addWidget(QLabel("終了:"))
        self.end_spin = QSpinBox()
        self.end_spin.setMinimum(1)
        self.end_spin.setMaximum(self.doc.page_count)
        self.end_spin.setValue(self.current_page + 1)
        range_layout.addWidget(self.end_spin)
        range_layout.addStretch()
        self.range_widget = range_widget
        self.range_widget.setVisible(False)
        target_layout.addWidget(range_widget)

        layout.addWidget(target_group)

        # ─── 出力設定 ───
        output_group = QGroupBox("出力設定")
        output_layout = QVBoxLayout(output_group)

        fmt_layout = QHBoxLayout()
        fmt_layout.addWidget(QLabel("フォーマット:"))
        self.format_combo = QComboBox()
        self.format_combo.addItems(["PNG", "JPEG", "BMP"])
        fmt_layout.addWidget(self.format_combo)
        fmt_layout.addStretch()
        output_layout.addLayout(fmt_layout)

        dpi_layout = QHBoxLayout()
        dpi_layout.addWidget(QLabel("解像度 (DPI):"))
        self.dpi_combo = QComboBox()
        self.dpi_combo.addItems(["72", "96", "150", "200", "300"])
        self.dpi_combo.setCurrentText("150")
        dpi_layout.addWidget(self.dpi_combo)
        dpi_layout.addStretch()
        output_layout.addLayout(dpi_layout)

        self.include_annot_check = QCheckBox("アノテーションを含める")
        self.include_annot_check.setChecked(True)
        output_layout.addWidget(self.include_annot_check)

        layout.addWidget(output_group)

        # ─── 保存先 ───
        save_group = QGroupBox("保存先")
        save_layout = QHBoxLayout(save_group)
        self.save_path_label = QLabel("保存先フォルダを選択してください")
        self.save_path_label.setStyleSheet("color: #666; font-size: 11px;")
        save_layout.addWidget(self.save_path_label, 1)
        browse_btn = QPushButton("参照...")
        browse_btn.clicked.connect(self._browse_save_path)
        save_layout.addWidget(browse_btn)
        self.save_dir = os.path.expanduser("~/Desktop")
        self.save_path_label.setText(self.save_dir)
        layout.addWidget(save_group)

        # ─── ボタン ───
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = QPushButton("キャンセル")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        capture_btn = QPushButton("キャプチャ実行")
        capture_btn.setDefault(True)
        capture_btn.setStyleSheet("""
            QPushButton {
                background: #007AFF;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 8px 20px;
                font-weight: bold;
            }
            QPushButton:hover { background: #0066DD; }
            QPushButton:pressed { background: #0055BB; }
        """)
        capture_btn.clicked.connect(self._do_capture)
        btn_layout.addWidget(capture_btn)
        layout.addLayout(btn_layout)

    def _on_scope_changed(self, index):
        self.range_widget.setVisible(index == 2)

    def _browse_save_path(self):
        path = QFileDialog.getExistingDirectory(
            self, "保存先フォルダを選択", self.save_dir
        )
        if path:
            self.save_dir = path
            self.save_path_label.setText(path)

    def _get_page_range(self):
        scope = self.scope_combo.currentIndex()
        if scope == 0:
            return [self.current_page]
        elif scope == 1:
            return list(range(self.doc.page_count))
        else:
            start = self.start_spin.value() - 1
            end = self.end_spin.value() - 1
            return list(range(min(start, end), max(start, end) + 1))

    def _do_capture(self):
        pages = self._get_page_range()
        fmt = self.format_combo.currentText().lower()
        dpi = int(self.dpi_combo.currentText())
        include_annot = self.include_annot_check.isChecked()
        save_dir = self.save_dir

        try:
            os.makedirs(save_dir, exist_ok=True)
        except OSError as error:
            QMessageBox.critical(self, '保存先エラー', str(error))
            return

        progress = QProgressDialog("キャプチャ中...", "キャンセル", 0, len(pages), self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.show()

        saved_files = []
        pdf_name = os.path.splitext(os.path.basename(self.doc.file_path))[0]

        for i, page_num in enumerate(pages):
            if progress.wasCanceled():
                break
            progress.setValue(i)
            progress.setLabelText(f"ページ {page_num + 1} をキャプチャ中...")

            # ページをレンダリング
            from pdfviewer.features.document_actions import renderImage
            from pdfviewer.core.pdf_annotations import buildDocument
            try:
                document = buildDocument(
                    self.doc.doc, self.annot_store.get_all(),
                    self.doc.originalAnnotations)
                try:
                    if not include_annot:
                        page = document[page_num]
                        for annot in list(page.annots() or []):
                            page.delete_annot(annot)
                    pixmap = QPixmap.fromImage(renderImage(document, page_num, dpi))
                finally:
                    document.close()
            except Exception as error:
                progress.close()
                QMessageBox.critical(self, 'キャプチャ失敗', str(error))
                return

            # アノテーションを合成
            if pixmap.isNull():
                continue

            # ファイル名
            if len(pages) == 1:
                filename = f"{pdf_name}_page{page_num + 1}.{fmt}"
            else:
                filename = f"{pdf_name}_page{page_num + 1:04d}.{fmt}"

            save_path = os.path.join(save_dir, filename)

            # 保存
            quality = 95 if fmt == "jpeg" else -1
            base, extension = os.path.splitext(save_path)
            suffix = 1
            while os.path.exists(save_path):
                save_path = f'{base}_{suffix}{extension}'
                suffix += 1
            if not pixmap.save(save_path, fmt.upper(), quality):
                progress.close()
                QMessageBox.critical(self, '出力失敗',
                                     f'画像を保存できませんでした:\n{save_path}')
                return

            saved_files.append(save_path)

        progress.setValue(len(pages))
        progress.close()

        if saved_files:
            QMessageBox.information(
                self, "キャプチャ完了",
                f"{len(saved_files)} ページをキャプチャしました。\n\n"
                f"保存先: {save_dir}"
            )
            self.accept()
        else:
            QMessageBox.warning(self, "エラー", "キャプチャに失敗しました。")

    def _composite_annotations(self, pixmap: QPixmap, annotations, dpi: int) -> QPixmap:
        """アノテーションをピクスマップに合成する"""
        result = QPixmap(pixmap.size())
        result.fill(Qt.GlobalColor.white)
        painter = QPainter(result)
        painter.drawPixmap(0, 0, pixmap)

        # ズーム比率（DPIベース）
        zoom = dpi / 72.0

        # PageCanvasの描画ロジックを再利用
        canvas = PageCanvas()
        canvas.zoom = zoom
        canvas.page_num = 0
        canvas.annotations = list(annotations)

        for annot in annotations:
            canvas._draw_annotation(painter, annot)

        painter.end()
        return result


class RegionCaptureOverlay(QWidget):
    """領域選択キャプチャ用オーバーレイ"""

    region_selected = pyqtSignal(QRect)
    cancelled = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._start = QPoint()
        self._end = QPoint()
        self._selecting = False

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = event.pos()
            self._end = event.pos()
            self._selecting = True

    def mouseMoveEvent(self, event):
        if self._selecting:
            self._end = event.pos()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._selecting:
            self._selecting = False
            rect = QRect(self._start, self._end).normalized()
            if rect.width() > 10 and rect.height() > 10:
                self.region_selected.emit(rect)
            self.hide()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._selecting = False
            self.cancelled.emit()
            self.hide()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 60))
        if self._selecting:
            sel_rect = QRect(self._start, self._end).normalized()
            painter.fillRect(sel_rect, QColor(255, 255, 255, 30))
            painter.setPen(QPen(QColor(0, 122, 255), 2))
            painter.drawRect(sel_rect)
        painter.end()
