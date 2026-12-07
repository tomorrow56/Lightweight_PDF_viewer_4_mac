"""
メインウィンドウ
ツールバー・メニュー・サイドパネル・PDFビュー統合
"""

import os
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QScrollArea, QToolBar, QStatusBar, QLabel,
    QFileDialog, QMessageBox, QSplitter, QSpinBox,
    QComboBox, QSlider, QDockWidget, QFrame,
    QSizePolicy, QToolButton, QButtonGroup, QPushButton,
    QColorDialog, QInputDialog, QApplication
)
from PyQt6.QtCore import Qt, QSize, QTimer, pyqtSignal, QSettings
from PyQt6.QtGui import (
    QAction, QKeySequence, QIcon, QColor, QPixmap,
    QPainter, QFont, QActionGroup
)

from pdfviewer.core.pdf_document import PDFDocument
from pdfviewer.core.annotations import AnnotationStore, Annotation
from pdfviewer.ui.page_widget import PageCanvas, ToolMode
from pdfviewer.ui.thumbnail_panel import ThumbnailPanel
from pdfviewer.ui.annotation_panel import AnnotationPanel
from pdfviewer.features.capture import CaptureDialog
from pdfviewer.features.document_actions import DocumentActions
import math
import fitz


class ColorButton(QPushButton):
    """カラーピッカー付きボタン"""
    color_changed = pyqtSignal(QColor)

    def __init__(self, color: QColor = QColor("#FFD700"), parent=None):
        super().__init__(parent)
        self._color = color
        self.setFixedSize(28, 28)
        self.setToolTip("描画色を選択")
        self._update_icon()
        self.clicked.connect(self._pick_color)

    def _update_icon(self):
        pix = QPixmap(20, 20)
        pix.fill(self._color)
        painter = QPainter(pix)
        painter.setPen(QColor(100, 100, 100))
        painter.drawRect(0, 0, 19, 19)
        painter.end()
        self.setIcon(QIcon(pix))
        self.setIconSize(QSize(20, 20))

    def _pick_color(self):
        color = QColorDialog.getColor(self._color, self, "描画色を選択")
        if color.isValid():
            self._color = color
            self._update_icon()
            self.color_changed.emit(color)

    @property
    def color(self):
        return self._color

    def set_color(self, color: QColor):
        self._color = color
        self._update_icon()


class PDFViewerWindow(DocumentActions, QMainWindow):
    """メインウィンドウ"""

    def __init__(self):
        super().__init__()
        self.doc = PDFDocument()
        self.annot_store = AnnotationStore()
        self.current_page = 0
        self.zoom_level = 1.0
        self._zoom_fit_width = False

        self.setWindowTitle("Mac PDF Viewer")
        self.setMinimumSize(900, 700)
        self.resize(1200, 850)

        self._setup_ui()
        self._setup_menu()
        self._setup_toolbar()
        self._setup_statusbar()
        self._setup_shortcuts()
        self.setupDocumentActions()
        from pdfviewer.ui.window_chrome import arrangeChrome
        arrangeChrome(self)
        self.restorePreferences()

    def restorePreferences(self):
        self.preferences = QSettings('MacPDFViewer', 'Mac PDF Viewer')
        settings = self.preferences
        self.recentFiles = list(dict.fromkeys(
            settings.value('files/recent', [], type=list)))[:10]
        self.refreshRecentFiles()
        geometry = settings.value('window/geometry')
        if geometry is not None:
            self.restoreGeometry(geometry)
        sizes = settings.value('window/splitter')
        if sizes is not None:
            self.splitter.restoreState(sizes)
        for widget in (self.fileToolbar, self.navigationToolbar,
                       self.annotationToolbar):
            visible = settings.value('visibility/' + widget.objectName(),
                                     True, type=bool)
            widget.setVisible(visible)
        for key, widget, action in (
                ('thumbnails', self.thumbnail_panel, self.thumbnailAction),
                ('comments', self.annot_panel, self.commentPanelAction)):
            visible = settings.value('visibility/' + key, True, type=bool)
            widget.setVisible(visible)
            action.setChecked(visible)
        color = QColor(settings.value('annotation/color', '#ffd700'))
        if color.isValid():
            self.color_btn.set_color(color)
            self.canvas.current_color = color
        width = settings.value('annotation/lineWidth', '2', type=str)
        if width in ('1', '2', '3', '4', '6', '8'):
            self.line_width_combo.setCurrentText(width)

    def refreshRecentFiles(self):
        self.recentFilesMenu.clear()
        if not self.recentFiles:
            action = self.recentFilesMenu.addAction('履歴はありません')
            action.setEnabled(False)
        for index, path in enumerate(self.recentFiles, 1):
            action = self.recentFilesMenu.addAction(
                f'{index}. {os.path.basename(path).replace("&", "&&")}')
            action.setToolTip(path)
            action.setData(path)
            action.triggered.connect(
                lambda checked=False, value=path: self.open_pdf(value))

    def rememberRecentFile(self, path):
        path = os.path.realpath(os.path.abspath(os.fspath(path)))
        self.recentFiles = [path] + [
            entry for entry in self.recentFiles if entry != path]
        self.recentFiles = self.recentFiles[:10]
        self.preferences.setValue('files/recent', self.recentFiles)
        self.preferences.sync()
        self.refreshRecentFiles()

    def savePreferences(self):
        settings = self.preferences
        settings.setValue('window/geometry', self.saveGeometry())
        settings.setValue('window/splitter', self.splitter.saveState())
        for widget in (self.fileToolbar, self.navigationToolbar,
                       self.annotationToolbar):
            settings.setValue('visibility/' + widget.objectName(),
                              not widget.isHidden())
        settings.setValue('visibility/thumbnails',
                          self.thumbnailAction.isChecked())
        settings.setValue('visibility/comments',
                          self.commentPanelAction.isChecked())
        settings.setValue('annotation/color', self.color_btn.color.name())
        settings.setValue('annotation/lineWidth',
                          self.line_width_combo.currentText())
        settings.sync()

    # ─── UI構築 ──────────────────────────────────────────────────────

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # スプリッター（サムネイル | PDF | アノテーション）
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(2)
        self.splitter.setStyleSheet("QSplitter::handle { background: #ddd; }")

        # ── 左：サムネイルパネル ──
        self.thumbnail_panel = ThumbnailPanel()
        self.thumbnail_panel.page_selected.connect(self.go_to_page)
        self.splitter.addWidget(self.thumbnail_panel)

        # ── 中央：PDFスクロールエリア ──
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(False)
        self.scroll_area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll_area.setStyleSheet("""
            QScrollArea {
                background: #525659;
                border: none;
            }
            QScrollBar:vertical {
                background: #3a3a3a;
                width: 12px;
                border-radius: 6px;
            }
            QScrollBar::handle:vertical {
                background: #888;
                border-radius: 6px;
                min-height: 30px;
            }
            QScrollBar::handle:vertical:hover { background: #aaa; }
            QScrollBar:horizontal {
                background: #3a3a3a;
                height: 12px;
                border-radius: 6px;
            }
            QScrollBar::handle:horizontal {
                background: #888;
                border-radius: 6px;
                min-width: 30px;
            }
        """)

        # キャンバスコンテナ（影付き）
        self.canvas_container = QWidget()
        self.canvas_container.setStyleSheet("background: #525659;")
        container_layout = QVBoxLayout(self.canvas_container)
        container_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        container_layout.setContentsMargins(20, 20, 20, 20)

        self.canvas = PageCanvas()
        self.canvas.annot_store = self.annot_store
        self.canvas.annotation_added.connect(self._on_annotation_added)
        self.canvas.annotation_deleted.connect(self._on_annotation_deleted)
        self.canvas.annotation_selected.connect(self._on_annotation_selected)
        self.canvas.setStyleSheet("""
            PageCanvas {
                background: white;
                border: 1px solid #333;
                border-radius: 0;
            }
        """)

        container_layout.addWidget(self.canvas, 0, Qt.AlignmentFlag.AlignCenter)
        self.scroll_area.setWidget(self.canvas_container)
        self.splitter.addWidget(self.scroll_area)

        # ── 右：アノテーションパネル ──
        self.annot_panel = AnnotationPanel()
        self.annot_panel.jump_to_page.connect(self.go_to_page)
        self.annot_panel.annotation_focus.connect(self._on_annotation_focus)
        self.annot_panel.annotation_deleted.connect(self._on_annotation_deleted_from_panel)
        self.splitter.addWidget(self.annot_panel)

        self.splitter.setSizes([140, 860, 200])
        main_layout.addWidget(self.splitter)

        # 空の状態表示
        self.empty_label = QLabel("PDFファイルを開いてください\n\nFile → 開く  または  ⌘O")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet("""
            QLabel {
                color: #aaa;
                font-size: 18px;
                background: #525659;
            }
        """)
        self.canvas_container.layout().addWidget(self.empty_label)
        self.canvas.setVisible(False)

    def _setup_menu(self):
        menubar = self.menuBar()
        menubar.setStyleSheet("""
            QMenuBar {
                background: #f5f5f7;
                color: #333;
                font-size: 13px;
            }
            QMenuBar::item:selected { background: #007AFF; color: white; }
            QMenu { background: white; color: #333; border: 1px solid #ccc; }
            QMenu::item:selected { background: #007AFF; color: white; }
            QMenu::separator { height: 1px; background: #eee; margin: 4px 0; }
        """)

        # ─ File ─
        file_menu = menubar.addMenu("ファイル(&F)")
        open_action = QAction("開く(&O)...", self)
        open_action.setShortcut(QKeySequence.StandardKey.Open)
        open_action.triggered.connect(self.open_pdf_dialog)
        file_menu.addAction(open_action)

        file_menu.addSeparator()

        save_annot_action = QAction("注釈を保存(&S)", self)
        save_annot_action.setShortcut(QKeySequence.StandardKey.Save)
        save_annot_action.triggered.connect(self.save_annotations)
        file_menu.addAction(save_annot_action)

        export_annot_action = QAction("注釈をエクスポート...", self)
        export_annot_action.triggered.connect(self.export_annotations)
        file_menu.addAction(export_annot_action)

        file_menu.addSeparator()

        capture_action = QAction("ページキャプチャ(&C)...", self)
        capture_action.setShortcut('Ctrl+Alt+S')
        capture_action.triggered.connect(self.open_capture_dialog)
        file_menu.addAction(capture_action)

        file_menu.addSeparator()

        close_action = QAction("閉じる", self)
        close_action.setShortcut(QKeySequence.StandardKey.Close)
        close_action.triggered.connect(self.close_pdf)
        file_menu.addAction(close_action)

        quit_action = QAction("終了(&Q)", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        # ─ View ─
        view_menu = menubar.addMenu("表示(&V)")

        zoom_in_action = QAction("拡大(&+)", self)
        zoom_in_action.setShortcut(QKeySequence.StandardKey.ZoomIn)
        zoom_in_action.triggered.connect(self.zoom_in)
        view_menu.addAction(zoom_in_action)

        zoom_out_action = QAction("縮小(&-)", self)
        zoom_out_action.setShortcut(QKeySequence.StandardKey.ZoomOut)
        zoom_out_action.triggered.connect(self.zoom_out)
        view_menu.addAction(zoom_out_action)

        fit_width_action = QAction("幅に合わせる(&W)", self)
        fit_width_action.setShortcut('Ctrl+Alt+W')
        fit_width_action.triggered.connect(self.zoom_fit_width)
        view_menu.addAction(fit_width_action)

        fit_page_action = QAction("ページ全体を表示(&P)", self)
        fit_page_action.setShortcut("Ctrl+Shift+W")
        fit_page_action.triggered.connect(self.zoom_fit_page)
        view_menu.addAction(fit_page_action)

        view_menu.addSeparator()

        thumb_action = QAction("サムネイルパネル", self)
        self.thumbnailAction = thumb_action
        thumb_action.setCheckable(True)
        thumb_action.setChecked(True)
        thumb_action.triggered.connect(
            lambda checked: self.thumbnail_panel.setVisible(checked)
        )
        view_menu.addAction(thumb_action)

        annot_panel_action = QAction("コメントパネル", self)
        self.commentPanelAction = annot_panel_action
        annot_panel_action.setCheckable(True)
        annot_panel_action.setChecked(True)
        annot_panel_action.triggered.connect(
            lambda checked: self.annot_panel.setVisible(checked)
        )
        view_menu.addAction(annot_panel_action)

        # ─ Navigate ─
        nav_menu = menubar.addMenu("移動(&N)")

        prev_action = QAction("前のページ", self)
        prev_action.setShortcut(QKeySequence.StandardKey.MoveToPreviousPage)
        prev_action.triggered.connect(self.prev_page)
        nav_menu.addAction(prev_action)

        next_action = QAction("次のページ", self)
        next_action.setShortcut(QKeySequence.StandardKey.MoveToNextPage)
        next_action.triggered.connect(self.next_page)
        nav_menu.addAction(next_action)

        first_action = QAction("最初のページ", self)
        first_action.setShortcut("Ctrl+Home")
        first_action.triggered.connect(lambda: self.go_to_page(0))
        nav_menu.addAction(first_action)

        last_action = QAction("最後のページ", self)
        last_action.setShortcut("Ctrl+End")
        last_action.triggered.connect(lambda: self.go_to_page(self.doc.page_count - 1))
        nav_menu.addAction(last_action)

        # ─ Tools ─
        tools_menu = menubar.addMenu("ツール(&T)")

        select_action = QAction("選択ツール", self)
        select_action.setShortcut("Escape")
        select_action.triggered.connect(lambda: self._set_tool(ToolMode.SELECT))
        tools_menu.addAction(select_action)

        tools_menu.addSeparator()

        note_action = QAction("テキスト注釈", self)
        note_action.setShortcut("N")
        note_action.triggered.connect(lambda: self._set_tool(ToolMode.TEXT_NOTE))
        tools_menu.addAction(note_action)

        highlight_action = QAction("ハイライト", self)
        highlight_action.setShortcut("H")
        highlight_action.triggered.connect(lambda: self._set_tool(ToolMode.HIGHLIGHT))
        tools_menu.addAction(highlight_action)

        freehand_action = QAction("手書き", self)
        freehand_action.setShortcut("F")
        freehand_action.triggered.connect(lambda: self._set_tool(ToolMode.FREEHAND))
        tools_menu.addAction(freehand_action)

        rect_action = QAction("矩形", self)
        rect_action.setShortcut("R")
        rect_action.triggered.connect(lambda: self._set_tool(ToolMode.RECTANGLE))
        tools_menu.addAction(rect_action)

        arrow_action = QAction("矢印", self)
        arrow_action.setShortcut("A")
        arrow_action.triggered.connect(lambda: self._set_tool(ToolMode.ARROW))
        tools_menu.addAction(arrow_action)

        textbox_action = QAction("テキストボックス", self)
        textbox_action.setShortcut("T")
        textbox_action.triggered.connect(lambda: self._set_tool(ToolMode.TEXT_BOX))
        tools_menu.addAction(textbox_action)

        stamp_action = QAction("スタンプ", self)
        stamp_action.setShortcut("S")
        stamp_action.triggered.connect(lambda: self._set_tool(ToolMode.STAMP))
        tools_menu.addAction(stamp_action)

        # ─ Help ─
        help_menu = menubar.addMenu("ヘルプ(&?)")
        about_action = QAction("Mac PDF Viewer について", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

        shortcut_action = QAction("キーボードショートカット", self)
        shortcut_action.triggered.connect(self._show_shortcuts)
        help_menu.addAction(shortcut_action)

    def _setup_toolbar(self):
        self.toolbar = QToolBar("メインツールバー")
        self.toolbar.setIconSize(QSize(20, 20))
        self.toolbar.setMovable(False)
        self.toolbar.setStyleSheet("""
            QToolBar {
                background: #f0f0f2;
                border-bottom: 1px solid #ccc;
                spacing: 4px;
                padding: 4px 8px;
            }
            QToolButton {
                background: transparent;
                border: 1px solid transparent;
                border-radius: 5px;
                padding: 4px 6px;
                font-size: 13px;
                color: #333;
                min-width: 28px;
                min-height: 28px;
            }
            QToolButton:hover {
                background: #e0e0e5;
                border-color: #ccc;
            }
            QToolButton:checked {
                background: #007AFF;
                color: white;
                border-color: #0066DD;
            }
            QToolButton:pressed {
                background: #d0d0d5;
            }
        """)
        self.addToolBar(self.toolbar)

        def make_btn(text, tooltip, shortcut=None):
            btn = QToolButton()
            btn.setText(text)
            btn.setToolTip(tooltip + (f" ({shortcut})" if shortcut else ""))
            btn.setCheckable(False)
            return btn

        # ── ファイル操作 ──
        open_btn = make_btn("📂", "PDFを開く (⌘O)")
        open_btn.clicked.connect(self.open_pdf_dialog)
        self.toolbar.addWidget(open_btn)

        self.toolbar.addSeparator()

        # ── ページナビゲーション ──
        prev_btn = make_btn("◀", "前のページ (←)")
        prev_btn.clicked.connect(self.prev_page)
        self.toolbar.addWidget(prev_btn)

        self.page_spin = QSpinBox()
        self.page_spin.setMinimum(1)
        self.page_spin.setMaximum(1)
        self.page_spin.setFixedWidth(55)
        self.page_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_spin.setStyleSheet("""
            QSpinBox {
                border: 1px solid #ccc;
                border-radius: 4px;
                padding: 2px 4px;
                font-size: 12px;
                background: white;
            }
            QSpinBox::up-button, QSpinBox::down-button { width: 0; }
        """)
        self.page_spin.valueChanged.connect(lambda v: self.go_to_page(v - 1))
        self.toolbar.addWidget(self.page_spin)

        self.page_total_label = QLabel(" / 0")
        self.page_total_label.setStyleSheet("font-size: 12px; color: #555; padding: 0 4px;")
        self.toolbar.addWidget(self.page_total_label)

        next_btn = make_btn("▶", "次のページ (→)")
        next_btn.clicked.connect(self.next_page)
        self.toolbar.addWidget(next_btn)

        self.toolbar.addSeparator()

        # ── ズーム ──
        zoom_out_btn = make_btn("🔍−", "縮小 (⌘-)")
        zoom_out_btn.clicked.connect(self.zoom_out)
        self.toolbar.addWidget(zoom_out_btn)

        self.zoom_combo = QComboBox()
        self.zoom_combo.setFixedWidth(80)
        self.zoom_combo.setEditable(True)
        zoom_levels = ["50%", "75%", "100%", "125%", "150%", "200%", "幅に合わせる", "全体表示"]
        self.zoom_combo.addItems(zoom_levels)
        self.zoom_combo.setCurrentText("100%")
        self.zoom_combo.setStyleSheet("""
            QComboBox {
                border: 1px solid #ccc;
                border-radius: 4px;
                padding: 2px 4px;
                font-size: 12px;
                background: white;
            }
        """)
        self.zoom_combo.currentTextChanged.connect(self._on_zoom_combo_changed)
        self.toolbar.addWidget(self.zoom_combo)

        zoom_in_btn = make_btn("🔍+", "拡大 (⌘+)")
        zoom_in_btn.clicked.connect(self.zoom_in)
        self.toolbar.addWidget(zoom_in_btn)

        self.toolbar.addSeparator()

        # ── 注釈ツール ──
        self.tool_buttons = {}
        self.tool_btn_group = QButtonGroup(self)
        self.tool_btn_group.setExclusive(True)

        tools = [
            (ToolMode.SELECT,    "↖",  "選択ツール (Esc)"),
            (ToolMode.TEXT_NOTE, "✎",  "テキスト注釈 (N)"),
            (ToolMode.HIGHLIGHT, "▬",  "ハイライト (H)"),
            (ToolMode.UNDERLINE, "U̲",  "下線 (U)"),
            (ToolMode.FREEHAND,  "✏",  "手書き (F)"),
            (ToolMode.RECTANGLE, "▭",  "矩形 (R)"),
            (ToolMode.ELLIPSE,   "○",  "楕円 (E)"),
            (ToolMode.ARROW,     "→",  "矢印 (A)"),
            (ToolMode.TEXT_BOX,  "T",  "テキストボックス (T)"),
            (ToolMode.STAMP,     "⬡",  "スタンプ (S)"),
        ]

        for mode, icon, tooltip in tools:
            btn = QToolButton()
            btn.setText(icon)
            btn.setToolTip(tooltip)
            btn.setCheckable(True)
            btn.setFixedSize(32, 32)
            btn.clicked.connect(lambda checked, m=mode: self._set_tool(m))
            self.tool_buttons[mode] = btn
            self.tool_btn_group.addButton(btn)
            self.toolbar.addWidget(btn)

        self.tool_buttons[ToolMode.SELECT].setChecked(True)

        self.toolbar.addSeparator()

        # ── 描画色・線幅 ──
        self.color_btn = ColorButton(QColor("#FFD700"))
        self.color_btn.color_changed.connect(self._on_color_changed)
        self.toolbar.addWidget(self.color_btn)

        lw_label = QLabel(" 線幅:")
        lw_label.setStyleSheet("font-size: 11px; color: #555;")
        self.toolbar.addWidget(lw_label)

        self.line_width_combo = QComboBox()
        self.line_width_combo.addItems(["1", "2", "3", "4", "6", "8"])
        self.line_width_combo.setCurrentText("2")
        self.line_width_combo.setFixedWidth(50)
        self.line_width_combo.setStyleSheet("""
            QComboBox {
                border: 1px solid #ccc;
                border-radius: 4px;
                padding: 2px 4px;
                font-size: 12px;
                background: white;
            }
        """)
        self.line_width_combo.currentTextChanged.connect(self._on_line_width_changed)
        self.toolbar.addWidget(self.line_width_combo)

        self.toolbar.addSeparator()

        # ── キャプチャ ──
        capture_btn = make_btn("📷", "ページキャプチャ (⌘⌥S)")
        capture_btn.clicked.connect(self.open_capture_dialog)
        self.toolbar.addWidget(capture_btn)

    def _setup_statusbar(self):
        self.statusbar = QStatusBar()
        self.statusbar.setStyleSheet("""
            QStatusBar {
                background: #f0f0f2;
                border-top: 1px solid #ccc;
                font-size: 11px;
                color: #555;
            }
        """)
        self.setStatusBar(self.statusbar)

        self.status_file_label = QLabel("ファイルを開いていません")
        self.statusbar.addWidget(self.status_file_label, 1)

        self.status_page_label = QLabel("")
        self.statusbar.addPermanentWidget(self.status_page_label)

        self.status_zoom_label = QLabel("")
        self.statusbar.addPermanentWidget(self.status_zoom_label)

        self.status_tool_label = QLabel("ツール: 選択")
        self.statusbar.addPermanentWidget(self.status_tool_label)

    def _setup_shortcuts(self):
        from PyQt6.QtGui import QShortcut
        for key, callback in (('Left', self.prev_page), ('Right', self.next_page),
                              ('Up', self.prev_page), ('Down', self.next_page),
                              ('E', lambda: self._set_tool(ToolMode.ELLIPSE))):
            shortcut = QShortcut(QKeySequence(key), self.canvas, callback)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)

    # ─── PDF操作 ─────────────────────────────────────────────────────

    def open_pdf_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "PDFファイルを開く", os.path.expanduser("~"),
            "PDFファイル (*.pdf);;すべてのファイル (*)"
        )
        if path:
            self.open_pdf(path)

    def open_pdf(self, path: str):
        if not self.confirmUnsaved():
            return
        if not self.doc.open(path):
            QMessageBox.critical(self, 'エラー',
                                 f'PDFを開けませんでした:\n{self.doc.error}')
            return

        self.commentPopup.forget()
        self.savedPath = None
        self.current_page = 0
        self.zoom_level = 1.0
        self.searchResults = []
        self.searchIndex = -1
        self.searchCount.setText('0件')
        self.canvas.searchRects = []
        self.annot_store.reset(self.doc.originalAnnotations, path)
        if not self.prepareRecovery(path):
            self.importLegacy(path)

        # サムネイル読み込み
        self.thumbnail_panel.load_thumbnails(self.doc)

        # ページ表示
        self.canvas.setVisible(True)
        self.empty_label.setVisible(False)
        self.page_spin.setMaximum(self.doc.page_count)
        self.page_total_label.setText(f" / {self.doc.page_count}")

        # アノテーションパネル更新
        self.annot_panel.refresh(self.annot_store)

        self._render_page()
        self._update_status()

        # タイトル更新
        filename = os.path.basename(path)
        self.documentChanged()
        self.zoom_combo.setCurrentText('100%')
        self.rememberRecentFile(path)

    def close_pdf(self):
        if not self.confirmUnsaved():
            return
        self.commentPopup.forget()
        self.savedPath = None
        self.recoveryTimer.stop()
        self.recoveryFile = None
        self.doc.close()
        self.annot_store.clear()
        self.canvas.setVisible(False)
        self.empty_label.setText('PDFファイルを開いてください\n\nファイル → 開く または ⌘O')
        self.empty_label.setVisible(True)
        self.thumbnail_panel.clear()
        self.annot_panel.clear()
        self.canvas.set_pixmap(QPixmap(), 0, 1.0)
        self.canvas.set_annotations([])
        self.page_spin.setMaximum(1)
        self.page_total_label.setText(" / 0")
        self.documentChanged()
        self._update_status()

    def _render_page(self):
        if not self.doc.is_open:
            return
        try:
            pixmap = self.doc.get_page_pixmap(
                self.current_page, zoom=self.zoom_level, dpi=96)
            if pixmap.isNull():
                raise ValueError('ページを描画できませんでした。')
        except Exception as error:
            self.canvas.setVisible(False)
            self.empty_label.setText('表示できません。倍率を下げてください。')
            self.empty_label.setVisible(True)
            self.statusbar.showMessage(f'描画できません: {error}', 8000)
            return
        self.canvas.setVisible(True)
        self.empty_label.setVisible(False)
        self.canvas.annotationsBaked = True
        self.canvas.set_pixmap(pixmap, self.current_page, self.zoom_level * 96 / 72)
        self.canvas.words = self.doc.getCharacters(self.current_page)
        self.canvas.searchRects = [r for p, r in self.searchResults
                                   if p == self.current_page]
        self.canvas.activeSearchRect = None
        if 0 <= self.searchIndex < len(self.searchResults):
            page, rect = self.searchResults[self.searchIndex]
            if page == self.current_page:
                self.canvas.activeSearchRect = rect
        annotations = self.annot_store.get_page_annotations(self.current_page)
        self.canvas.set_annotations(annotations)
        self.canvas.annot_store = self.annot_store
        self.refreshAnnotationLayer()

        # スクロールエリアのサイズ更新
        self.canvas_container.adjustSize()

        # ページスピン更新
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(self.current_page + 1)
        self.page_spin.blockSignals(False)

        self.thumbnail_panel.set_current_page(self.current_page)
        self._update_status()

    # ─── ページナビゲーション ─────────────────────────────────────────

    def go_to_page(self, page_num: int):
        if not self.doc.is_open:
            return
        page_num = max(0, min(page_num, self.doc.page_count - 1))
        if page_num != self.current_page:
            self.commentPopup.closeComment()
            self.current_page = page_num
            self._render_page()

    def prev_page(self):
        self.go_to_page(self.current_page - 1)

    def next_page(self):
        self.go_to_page(self.current_page + 1)

    # ─── ズーム ──────────────────────────────────────────────────────

    def zoom_in(self):
        levels = [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0]
        for lv in levels:
            if lv > self.zoom_level + 0.01:
                self._set_zoom(lv)
                return

    def zoom_out(self):
        levels = [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0]
        for lv in reversed(levels):
            if lv < self.zoom_level - 0.01:
                self._set_zoom(lv)
                return

    def zoom_fit_width(self):
        if not self.doc.is_open:
            return
        w, h = self.doc.get_page_size(self.current_page)
        available_w = self.scroll_area.viewport().width() - 48
        zoom = available_w / (w * 96 / 72)
        self._set_zoom(max(0.1, zoom))

    def zoom_fit_page(self):
        if not self.doc.is_open:
            return
        w, h = self.doc.get_page_size(self.current_page)
        available_w = self.scroll_area.viewport().width() - 48
        available_h = self.scroll_area.viewport().height() - 48
        zoom_w = available_w / (w * 96 / 72)
        zoom_h = available_h / (h * 96 / 72)
        self._set_zoom(max(0.1, min(zoom_w, zoom_h)))

    def _set_zoom(self, zoom: float):
        if not math.isfinite(zoom):
            return
        zoom = min(4.0, max(0.25, zoom))
        self.zoom_level = zoom
        self._render_page()
        self.positionComment()
        pct = int(zoom * 100)
        self.zoom_combo.blockSignals(True)
        self.zoom_combo.setCurrentText(f"{pct}%")
        self.zoom_combo.blockSignals(False)
        self._update_status()

    def _on_zoom_combo_changed(self, text: str):
        if text == "幅に合わせる":
            self.zoom_fit_width()
            return
        if text == "全体表示":
            self.zoom_fit_page()
            return
        text = text.replace("%", "").strip()
        try:
            pct = float(text)
            self._set_zoom(pct / 100.0)
        except ValueError:
            pass

    def wheelEvent(self, event):
        """Ctrl+ホイールでズーム"""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta > 0:
                self.zoom_in()
            else:
                self.zoom_out()
            event.accept()
        else:
            super().wheelEvent(event)

    # ─── ツール ──────────────────────────────────────────────────────

    def _set_tool(self, mode: str):
        if not self.doc.is_open:
            return
        from pdfviewer.ui.window_chrome import syncChromeTools
        if mode in ('highlight', 'underline') and self.markupSelectedText(mode):
            syncChromeTools(self)
            return
        self.canvas.set_tool(mode)
        syncChromeTools(self)
        self.canvas.current_color = self.color_btn.color
        if mode in self.tool_buttons:
            self.tool_buttons[mode].setChecked(True)

        tool_names = {
            ToolMode.SELECT:    "注釈を選択",
            ToolMode.TEXT_SELECT: "文字を選択",
            ToolMode.REGION:    "領域キャプチャ",
            ToolMode.TEXT_NOTE: "付箋コメント",
            ToolMode.HIGHLIGHT: "ハイライト",
            ToolMode.UNDERLINE: "下線",
            ToolMode.FREEHAND:  "手書き",
            ToolMode.RECTANGLE: "矩形",
            ToolMode.ELLIPSE:   "楕円",
            ToolMode.ARROW:     "矢印",
            ToolMode.TEXT_BOX:  "テキストボックス",
            ToolMode.STAMP:     "スタンプ",
        }
        self.status_tool_label.setText(f"ツール: {tool_names.get(mode, mode)}")

    def _on_color_changed(self, color: QColor):
        self.canvas.current_color = color

    def _on_line_width_changed(self, text: str):
        try:
            self.canvas.current_line_width = int(text)
        except ValueError:
            pass

    # ─── アノテーションイベント ───────────────────────────────────────

    def _on_annotation_added(self, annot: Annotation):
        self.annot_panel.refresh(self.annot_store)
        self.statusbar.showMessage(f"注釈を追加しました", 2000)

    def _on_annotation_deleted(self, annot_id: str):
        self.annot_panel.refresh(self.annot_store)

    def _on_annotation_selected(self, annot):
        if annot:
            self.statusbar.showMessage(
                f"注釈選択: {annot.type}  ページ {annot.page + 1}", 2000
            )

    def _on_annotation_focus(self, annot: Annotation):
        """アノテーションパネルからフォーカス"""
        self.go_to_page(annot.page)
        self.canvas._selected_annot = annot
        self.canvas.update()
        if annot.type == AnnotationType.TEXT_NOTE.value:
            self.openComment(annot)

    def _on_annotation_deleted_from_panel(self, annot_id: str):
        """パネルから削除された場合、キャンバスも更新"""
        annotations = self.annot_store.get_page_annotations(self.current_page)
        self.canvas.set_annotations(annotations)
        if self.canvas._selected_annot and self.canvas._selected_annot.id == annot_id:
            self.canvas._selected_annot = None
        self.canvas.update()

    # ─── 保存・エクスポート ───────────────────────────────────────────

    def save_annotations(self):
        return self.savePdf()

    def export_annotations(self):
        if not self.doc.is_open:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "注釈をエクスポート",
            os.path.splitext(self.doc.file_path)[0] + "_annotations.json",
            "JSONファイル (*.json)"
        )
        if path:
            try:
                self.annot_store.save(path)
            except Exception as error:
                QMessageBox.critical(self, 'エクスポート失敗', str(error))
                return
            self.statusbar.showMessage(f"注釈をエクスポートしました: {path}", 3000)

    # ─── キャプチャ ──────────────────────────────────────────────────

    def open_capture_dialog(self):
        if not self.doc.is_open:
            QMessageBox.information(self, "情報", "PDFを開いてからキャプチャしてください。")
            return
        dialog = CaptureDialog(
            self.doc, self.annot_store, self.current_page, self
        )
        dialog.exec()

    # ─── ステータス更新 ───────────────────────────────────────────────

    def _update_status(self):
        if self.doc.is_open:
            filename = os.path.basename(self.doc.file_path)
            self.status_file_label.setText(filename)
            self.status_page_label.setText(
                f"ページ: {self.current_page + 1} / {self.doc.page_count}"
            )
            self.status_zoom_label.setText(f"  ズーム: {int(self.zoom_level * 100)}%  ")
        else:
            self.status_file_label.setText("ファイルを開いていません")
            self.status_page_label.setText("")
            self.status_zoom_label.setText("")

    # ─── ヘルプ ──────────────────────────────────────────────────────

    def _show_about(self):
        QMessageBox.about(
            self, "Mac PDF Viewer について",
            "<h2>Mac PDF Viewer</h2>"
            "<p>バージョン 0.2.0</p>"
            "<p>軽量・高機能なMac用PDFビュワー</p>"
            "<p>PDF-XChange Viewer風のコメント追加・ページキャプチャ機能を搭載</p>"
            "<hr>"
            "<p>使用ライブラリ: PyQt6, PyMuPDF</p>"
        )

    def _show_shortcuts(self):
        shortcuts = """
<h3>キーボードショートカット</h3>
<table>
<tr><td><b>⌘O</b></td><td>PDFを開く</td></tr>
<tr><td><b>⌘S</b></td><td>注釈を保存</td></tr>
<tr><td><b>⌘⌥S</b></td><td>ページキャプチャ</td></tr>
<tr><td><b>←/→ または ↑/↓</b></td><td>前/次のページ</td></tr>
<tr><td><b>⌘+ / ⌘-</b></td><td>拡大/縮小</td></tr>
<tr><td><b>Ctrl+ホイール</b></td><td>ズーム</td></tr>
<tr><td><b>Esc</b></td><td>選択ツール</td></tr>
<tr><td><b>N</b></td><td>テキスト注釈</td></tr>
<tr><td><b>H</b></td><td>ハイライト</td></tr>
<tr><td><b>F</b></td><td>手書き</td></tr>
<tr><td><b>R</b></td><td>矩形</td></tr>
<tr><td><b>E</b></td><td>楕円</td></tr>
<tr><td><b>A</b></td><td>矢印</td></tr>
<tr><td><b>T</b></td><td>テキストボックス</td></tr>
<tr><td><b>S</b></td><td>スタンプ</td></tr>
<tr><td><b>Delete/Backspace</b></td><td>選択注釈を削除</td></tr>
</table>
"""
        msg = QMessageBox(self)
        msg.setWindowTitle("キーボードショートカット")
        msg.setText(shortcuts)
        msg.exec()

    def closeEvent(self, event):
        if not self.confirmUnsaved():
            event.ignore()
            return
        self.savePreferences()
        self.recoveryTimer.stop()
        self.doc.close()
        event.accept()
