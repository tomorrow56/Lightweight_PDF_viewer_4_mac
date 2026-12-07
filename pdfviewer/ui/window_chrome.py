import re

from PyQt6.QtCore import Qt, QSize, QRectF, QPointF, QObject, QEvent
from PyQt6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (QToolBar, QToolButton, QWidgetAction, QStyle,
                             QInputDialog, QApplication)

from pdfviewer.ui.page_widget import ToolMode


TOOL_LABELS = {
  ToolMode.SELECT: '注釈を選択',
  ToolMode.TEXT_SELECT: '文字を選択',
  ToolMode.TEXT_NOTE: '付箋コメント',
  ToolMode.HIGHLIGHT: 'ハイライト',
  ToolMode.UNDERLINE: '下線',
  ToolMode.FREEHAND: '手書き',
  ToolMode.RECTANGLE: '矩形',
  ToolMode.ELLIPSE: '楕円',
  ToolMode.ARROW: '矢印',
  ToolMode.TEXT_BOX: 'テキストボックス',
  ToolMode.STAMP: 'スタンプ',
}


class MenuSwitcher(QObject):
  """メニューが開いている間、隣のメニューボタンへのホバーで切替える
  ポップアップはマウスイベントを捕捉するため、アプリケーション全体の
  MouseMove を監視してカーソル位置で判定する"""

  def __init__(self, window):
    super().__init__(window)
    self.openMenu = None
    self.buttons = []

  def eventFilter(self, obj, event):
    if (self.openMenu is not None and
        event.type() == QEvent.Type.MouseMove):
      pos = event.globalPosition().toPoint()
      for button in self.buttons:
        if button.rect().contains(button.mapFromGlobal(pos)):
          if button.menu() is not self.openMenu:
            self.openMenu.hide()
            button.showMenu()
          break
    return False


def toolIcon(mode):
  pixmap = QPixmap(48, 48)
  pixmap.setDevicePixelRatio(2)
  pixmap.fill(Qt.GlobalColor.transparent)
  painter = QPainter(pixmap)
  painter.setRenderHint(QPainter.RenderHint.Antialiasing)
  painter.setPen(QPen(QColor('#263645'), 1.7))
  if mode in ('zoomIn', 'zoomOut'):
    painter.drawEllipse(QRectF(3, 3, 13, 13))
    painter.drawLine(QPointF(15, 15), QPointF(22, 22))
    painter.drawLine(QPointF(6, 9.5), QPointF(13, 9.5))
    if mode == 'zoomIn':
      painter.drawLine(QPointF(9.5, 6), QPointF(9.5, 13))
  elif mode == ToolMode.TEXT_NOTE:
    painter.setBrush(QColor('#ffe873'))
    painter.drawRoundedRect(QRectF(3, 3, 18, 15), 2, 2)
    painter.drawLine(QPointF(6, 18), QPointF(6, 22))
    painter.drawLine(QPointF(6, 22), QPointF(11, 18))
    painter.drawLine(QPointF(7, 8), QPointF(17, 8))
    painter.drawLine(QPointF(7, 12), QPointF(15, 12))
  elif mode == ToolMode.HIGHLIGHT:
    painter.fillRect(QRectF(2, 12, 20, 8), QColor('#ffe34c'))
    painter.drawText(QRectF(2, 1, 20, 22), Qt.AlignmentFlag.AlignCenter, 'ab')
  elif mode in (ToolMode.RECTANGLE, ToolMode.ELLIPSE):
    painter.setPen(QPen(QColor('#d53c3c'), 1.7))
    rect = QRectF(3, 5, 18, 14)
    if mode == ToolMode.RECTANGLE:
      painter.drawRect(rect)
    else:
      painter.drawEllipse(rect)
  elif mode == ToolMode.ARROW:
    painter.setPen(QPen(QColor('#d53c3c'), 1.8))
    painter.drawLine(QPointF(3, 20), QPointF(20, 4))
    painter.drawLine(QPointF(20, 4), QPointF(12, 5))
    painter.drawLine(QPointF(20, 4), QPointF(19, 12))
  elif mode == ToolMode.FREEHAND:
    painter.setPen(QPen(QColor('#2864ad'), 2))
    points = [(3, 17), (8, 6), (9, 18), (15, 10), (20, 15)]
    for first, second in zip(points, points[1:]):
      painter.drawLine(QPointF(*first), QPointF(*second))
  elif mode == ToolMode.REGION:
    painter.setPen(QPen(QColor('#2864ad'), 1.5, Qt.PenStyle.DashLine))
    painter.drawRect(QRectF(3, 3, 18, 18))
  elif mode == ToolMode.SELECT:
    points = [(5, 2), (5, 20), (10, 15), (15, 22), (18, 20), (13, 13),
              (20, 12), (5, 2)]
    for first, second in zip(points, points[1:]):
      painter.drawLine(QPointF(*first), QPointF(*second))
  else:
    if mode == ToolMode.TEXT_BOX:
      painter.drawRect(QRectF(2, 3, 20, 18))
    elif mode == ToolMode.STAMP:
      painter.setPen(QPen(QColor('#b63131'), 1.6))
      painter.drawRoundedRect(QRectF(2, 5, 20, 14), 2, 2)
    symbol = {ToolMode.UNDERLINE: 'U', ToolMode.TEXT_SELECT: 'I',
              ToolMode.STAMP: '済'}.get(mode, 'T')
    painter.drawText(QRectF(2, 1, 20, 22), Qt.AlignmentFlag.AlignCenter,
                     symbol)
    if mode == ToolMode.UNDERLINE:
      painter.drawLine(QPointF(5, 21), QPointF(19, 21))
  painter.end()
  return QIcon(pixmap)


def actionKey(text):
  return re.sub(r'\(&.\)', '', text).replace('&', '')


def syncChromeTools(window):
  mode = window.canvas.tool_mode
  for tool, action in getattr(window, 'chromeToolActions', {}).items():
    action.setChecked(tool == mode)
  window.tool_btn_group.setExclusive(False)
  for tool, button in window.tool_buttons.items():
    button.setChecked(tool == mode)
  window.tool_btn_group.setExclusive(True)


def arrangeChrome(window):
  menuBar = window.menuBar()
  originalMenus = [entry.menu() for entry in menuBar.actions() if entry.menu()]
  actions = {actionKey(action.text()): action for menu in originalMenus
             for action in menu.actions() if not action.isSeparator()}
  for key, action in actions.items():
    action.setText(key)
  actions['終了'].setMenuRole(QAction.MenuRole.QuitRole)
  actions['Mac PDF Viewer について'].setMenuRole(QAction.MenuRole.AboutRole)
  originalBars = (window.toolbar, window.searchBar)
  widgetActions = {action.defaultWidget(): (bar, action)
                   for bar in originalBars for action in bar.actions()
                   if isinstance(action, QWidgetAction)}
  searchActions = {action.text(): action for action in window.searchBar.actions()
                   if not action.isSeparator()}
  for menu in originalMenus:
    menuBar.removeAction(menu.menuAction())
    for action in menu.actions():
      menu.removeAction(action)
    menu.deleteLater()

  def addMenu(title, entries):
    menu = menuBar.addMenu(title)
    for entry in entries:
      if entry is None:
        menu.addSeparator()
      else:
        menu.addAction(actions[entry])
    return menu

  fileMenu = addMenu('ファイル', ['開く...', None, '注釈を保存', 'PDFを別名で保存...',
                    '注釈をエクスポート...', None, '印刷...', None,
                    '閉じる', '終了'])
  addMenu('編集', ['取り消す', 'やり直す', None, '選択文字をコピー', None, '検索'])
  viewMenu = addMenu('表示', ['拡大', '縮小', '幅に合わせる',
                           'ページ全体を表示', None, 'サムネイルパネル',
                           'コメントパネル'])
  documentMenu = addMenu(
    'ドキュメント',
    ['最初のページ', '前のページ', '次のページ', '最後のページ'])
  window.recentFilesMenu = fileMenu.addMenu('最近開いたファイル')
  fileMenu.insertMenu(fileMenu.actions()[1], window.recentFilesMenu)
  documentMenu.addSeparator()
  searchMenu = documentMenu.addMenu('検索')
  searchMenu.addAction(actions['検索'])
  searchMenu.addSeparator()
  for key in ('前の結果', '次の結果'):
    searchMenu.addAction(searchActions[key])
  commentMenu = addMenu(
    'コメント', ['テキスト注釈', 'ハイライト', '下線', None, '手書き',
               '矩形', '矢印', 'テキストボックス', 'スタンプ'])
  addMenu('ツール', ['選択ツール', '文字選択ツール', None,
                   '領域キャプチャ...', 'ページキャプチャ...'])
  windowMenu = menuBar.addMenu('ウインドウ')
  windowMenu.addAction('最小化', window.showMinimized)
  windowMenu.addAction('ウインドウを元のサイズに戻す', window.showNormal)
  addMenu('ヘルプ', ['Mac PDF Viewer について', 'キーボードショートカット'])
  actions['注釈を保存'].setText('保存')
  actions['PDFを別名で保存...'].setText('別名で保存...')
  actions['テキスト注釈'].setText('付箋コメント')
  actions['選択ツール'].setText('注釈を選択')
  actions['文字選択ツール'].setText('文字を選択')

  # ツールバーの全機能をメニューからも操作できるようにする
  def gotoPage():
    if not window.doc.is_open:
      return
    number, ok = QInputDialog.getInt(
      window, 'ページへ移動', 'ページ番号:', window.current_page + 1,
      1, window.doc.page_count)
    if ok:
      window.go_to_page(number - 1)

  gotoAction = QAction('ページへ移動...', window)
  gotoAction.setShortcut('Ctrl+G')
  gotoAction.triggered.connect(gotoPage)
  documentMenu.addSeparator()
  documentMenu.addAction(gotoAction)

  zoomMenu = viewMenu.addMenu('倍率')
  for pct in ('50%', '75%', '100%', '125%', '150%', '200%', '300%', '400%'):
    zoomMenu.addAction(
      pct, lambda checked=False, value=pct:
      window.zoom_combo.setCurrentText(value))

  commentMenu.addSeparator()
  colorAction = QAction('注釈の色...', window)
  colorAction.triggered.connect(window.color_btn.click)
  commentMenu.addAction(colorAction)

  widthMenu = commentMenu.addMenu('線幅')
  window.lineWidthActions = []
  for width in ('1', '2', '3', '4', '6', '8'):
    widthAction = QAction(f'{width} pt', window, checkable=True)
    widthAction.triggered.connect(
      lambda checked, value=width: window.line_width_combo.setCurrentText(value))
    widthMenu.addAction(widthAction)
    window.lineWidthActions.append((width, widthAction))

  def syncLineWidth(text):
    for width, widthAction in window.lineWidthActions:
      widthAction.setChecked(width == text)

  window.line_width_combo.currentTextChanged.connect(syncLineWidth)
  syncLineWidth(window.line_width_combo.currentText())

  for bar in originalBars:
    window.removeToolBarBreak(bar)
    window.removeToolBar(bar)
    bar.hide()

  def toolbar(title, name):
    bar = QToolBar(title, window)
    bar.setObjectName(name)
    bar.setMovable(False)
    bar.setIconSize(QSize(24, 24))
    bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    bar.setStyleSheet('''
      QToolBar { background: #f1f3f5; border-bottom: 1px solid #cbd0d7;
                 spacing: 2px; padding: 2px 6px; }
      QToolButton { color: #202b36; padding: 2px; border: 1px solid transparent;
                    border-radius: 3px; min-height: 22px; }
      QToolButton:hover { background: #e1eaf5; border-color: #a3bfdf; }
      QToolButton:checked { background: #d2e5fb; border-color: #5e98da; }
      QToolBar::separator { background: #c9cfd7; width: 1px; margin: 4px 6px; }
    ''')
    window.addToolBar(bar)
    return bar

  def moveWidget(widget, bar):
    source, action = widgetActions[widget]
    action.setParent(window)
    source.removeAction(action)
    bar.addAction(action)

  def addAction(bar, key, standardIcon=None):
    action = actions[key]
    if standardIcon is not None:
      action.setIcon(window.style().standardIcon(standardIcon))
    action.setToolTip(actionKey(action.text()))
    bar.addAction(action)
    if bar is window.fileToolbar and key not in ('開く...', '領域キャプチャ...'):
      bar.widgetForAction(action).setToolButtonStyle(
        Qt.ToolButtonStyle.ToolButtonIconOnly)
    return action

  standard = QStyle.StandardPixmap
  window.fileToolbar = toolbar('ファイルと編集', 'fileToolbar')
  for key, icon in [('開く...', standard.SP_DialogOpenButton),
                    ('注釈を保存', standard.SP_DialogSaveButton),
                    ('PDFを別名で保存...', standard.SP_FileIcon),
                    ('印刷...', standard.SP_FileDialogDetailedView)]:
    addAction(window.fileToolbar, key, icon)
  window.fileToolbar.addSeparator()
  addAction(window.fileToolbar, '取り消す', standard.SP_ArrowBack)
  addAction(window.fileToolbar, 'やり直す', standard.SP_ArrowForward)
  window.fileToolbar.addSeparator()
  for mode, key in [(ToolMode.SELECT, '選択ツール'),
                     (ToolMode.TEXT_SELECT, '文字選択ツール')]:
    if mode not in window.tool_buttons:
      button = QToolButton()
      button.setCheckable(True)
      button.clicked.connect(actions[key].trigger)
      window.tool_btn_group.addButton(button)
      window.tool_buttons[mode] = button
      window.fileToolbar.addWidget(button)
    else:
      moveWidget(window.tool_buttons[mode], window.fileToolbar)
  window.fileToolbar.addSeparator()
  addAction(window.fileToolbar, '領域キャプチャ...', standard.SP_DesktopIcon)

  window.addToolBarBreak()
  window.navigationToolbar = toolbar('ページ・倍率・検索', 'navigationToolbar')
  nav = window.navigationToolbar
  for key, icon in [('最初のページ', standard.SP_MediaSkipBackward),
                    ('前のページ', standard.SP_ArrowLeft)]:
    action = addAction(nav, key, icon)
    nav.widgetForAction(action).setToolButtonStyle(
      Qt.ToolButtonStyle.ToolButtonIconOnly)
  moveWidget(window.page_spin, nav)
  moveWidget(window.page_total_label, nav)
  for key, icon in [('次のページ', standard.SP_ArrowRight),
                    ('最後のページ', standard.SP_MediaSkipForward)]:
    action = addAction(nav, key, icon)
    nav.widgetForAction(action).setToolButtonStyle(
      Qt.ToolButtonStyle.ToolButtonIconOnly)
  nav.addSeparator()
  action = addAction(nav, '縮小')
  action.setIcon(toolIcon('zoomOut'))
  nav.widgetForAction(action).setToolButtonStyle(
    Qt.ToolButtonStyle.ToolButtonIconOnly)
  moveWidget(window.zoom_combo, nav)
  action = addAction(nav, '拡大')
  action.setIcon(toolIcon('zoomIn'))
  nav.widgetForAction(action).setToolButtonStyle(
    Qt.ToolButtonStyle.ToolButtonIconOnly)
  for key, caption in (('幅に合わせる', '幅合わせ'),
                       ('ページ全体を表示', '全体表示')):
    actions[key].setIconText(caption)
    actions[key].setToolTip(key)
    nav.addAction(actions[key])
  nav.addSeparator()
  window.searchInput.setMaximumWidth(230)
  window.searchInput.setMinimumWidth(130)
  window.searchInput.setPlaceholderText('文書内を検索')
  moveWidget(window.searchInput, nav)
  for key in ('検索', '前の結果', '次の結果'):
    action = searchActions[key]
    action.setParent(window)
    window.searchBar.removeAction(action)
    nav.addAction(action)
    if key != '検索':
      icon = (standard.SP_ArrowUp if key == '前の結果'
              else standard.SP_ArrowDown)
      action.setIcon(window.style().standardIcon(icon))
      action.setToolTip(key)
      nav.widgetForAction(action).setToolButtonStyle(
        Qt.ToolButtonStyle.ToolButtonIconOnly)
  moveWidget(window.searchCount, nav)

  window.addToolBarBreak()
  window.annotationToolbar = toolbar('コメントと注釈', 'annotationToolbar')
  annotationBar = window.annotationToolbar
  for mode, button in window.tool_buttons.items():
    button.setIcon(toolIcon(mode))
    button.setIconSize(QSize(24, 24))
    button.setText(TOOL_LABELS[mode])
    button.setAccessibleName(TOOL_LABELS[mode])
    button.setMinimumSize(34, 34)
    button.setMaximumWidth(160)
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
    if mode in (ToolMode.SELECT, ToolMode.TEXT_SELECT):
      button.setFixedWidth(116)
      button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    else:
      moveWidget(button, annotationBar)
      if mode in (ToolMode.TEXT_NOTE, ToolMode.HIGHLIGHT):
        button.setFixedWidth(118)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
  ellipse = QAction('楕円', window)
  ellipse.triggered.connect(lambda: window._set_tool(ToolMode.ELLIPSE))
  commentMenu.insertAction(actions['矢印'], ellipse)
  annotationBar.addSeparator()
  moveWidget(window.color_btn, annotationBar)
  window.color_btn.setToolTip('新しく作成する注釈の色')
  for widget in widgetActions:
    if hasattr(widget, 'text') and widget.text().strip() == '線幅:':
      moveWidget(widget, annotationBar)
  moveWidget(window.line_width_combo, annotationBar)
  window.line_width_combo.setToolTip('線幅（PDFポイント）')
  annotationBar.addSeparator()
  annotationBar.addAction(actions['ページキャプチャ...'])
  viewMenu.addSeparator()
  barsMenu = viewMenu.addMenu('ツールバー')
  for bar in (window.fileToolbar, nav, annotationBar):
    barsMenu.addAction(bar.toggleViewAction())
  window.toolbar = annotationBar
  window.searchBar = nav
  window.chromeToolActions = {
    ToolMode.SELECT: actions['選択ツール'],
    ToolMode.TEXT_SELECT: actions['文字選択ツール'],
    ToolMode.REGION: actions['領域キャプチャ...'],
    ToolMode.TEXT_NOTE: actions['テキスト注釈'],
    ToolMode.HIGHLIGHT: actions['ハイライト'],
    ToolMode.UNDERLINE: actions['下線'],
    ToolMode.FREEHAND: actions['手書き'],
    ToolMode.RECTANGLE: actions['矩形'],
    ToolMode.ELLIPSE: ellipse,
    ToolMode.ARROW: actions['矢印'],
    ToolMode.TEXT_BOX: actions['テキストボックス'],
    ToolMode.STAMP: actions['スタンプ'],
  }
  for mode, action in window.chromeToolActions.items():
    action.setCheckable(True)
    action.setIcon(toolIcon(mode))
    action.setChecked(mode == window.canvas.tool_mode)
    if mode in window.tool_buttons:
      shortcut = action.shortcut().toString()
      suffix = f' ({shortcut})' if shortcut else ''
      window.tool_buttons[mode].setToolTip(TOOL_LABELS[mode] + suffix)

  # ウインドウ内メニュー行をツールバー領域の最上段に配置する
  # ネイティブメニューと同じQMenuを共有するため、両方の操作は常に同期する
  menuToolbar = toolbar('メニュー', 'menuToolbar')
  menuToolbar.setMovable(False)
  menuToolbar.setStyleSheet('''
    QToolBar { border-bottom: 1px solid #ccc; }
    QToolButton { border: none; background: transparent;
                  padding: 2px 4px; margin: 0px; font-size: 13px; }
    QToolButton:hover { background: rgba(0, 0, 0, 0.08);
                        border-radius: 4px; }
    QToolButton::menu-indicator { image: none; width: 0; }
    QToolButton::menu-button { border: none; width: 0; }
    QToolButton::menu-arrow { image: none; width: 0; }
  ''')
  menuToolbar.layout().setSpacing(0)
  window.insertToolBar(window.fileToolbar, menuToolbar)
  window.insertToolBarBreak(window.fileToolbar)
  switcher = MenuSwitcher(window)
  window.menuSwitcher = switcher
  QApplication.instance().installEventFilter(switcher)
  for top in menuBar.actions():
    if top.menu():
      menu = top.menu()
      button = QToolButton()
      button.setText(menu.title())
      button.setMenu(menu)
      button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
      switcher.buttons.append(button)
      menu.aboutToShow.connect(
        lambda m=menu: setattr(switcher, 'openMenu', m))
      menu.aboutToHide.connect(
        lambda m=menu: (setattr(switcher, 'openMenu', None)
                        if switcher.openMenu is m else None))
      menuToolbar.addWidget(button)

  for bar in originalBars:
    bar.deleteLater()
