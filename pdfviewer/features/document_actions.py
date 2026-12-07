import os
import math
import json
import hashlib

import fitz
from PyQt6.QtCore import Qt, QRectF, QTimer, QStandardPaths, QEvent
from PyQt6.QtGui import QAction, QKeySequence, QPainter, QImage, QPixmap
from PyQt6.QtWidgets import (
  QApplication, QFileDialog, QInputDialog, QLineEdit, QLabel,
  QMessageBox, QProgressDialog, QToolBar, QMenu, QTextEdit,
)
from PyQt6.QtPrintSupport import QPrinter, QPrintDialog

from pdfviewer.core.annotations import Annotation, AnnotationStore
from pdfviewer.ui.page_widget import ToolMode
from pdfviewer.core.pdf_annotations import buildDocument, saveDocument


def renderImage(document, pageNumber, dpi, region=None):
  page = document[pageNumber]
  clip = fitz.Rect(region) & page.rect if region is not None else page.rect
  scale = dpi / 72
  if clip.is_empty or clip.width * clip.height * scale * scale > 50_000_000:
    raise ValueError('出力画像が大きすぎるか、領域が空です。')
  pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip,
                        alpha=False)
  return QImage(pix.samples, pix.width, pix.height, pix.stride,
                QImage.Format.Format_RGB888).copy()


class DocumentActions:
  def setupDocumentActions(self):
    from pdfviewer.ui.comment_popup import CommentPopup
    self.commentPopup = CommentPopup(self.scroll_area.viewport())
    self.commentPopup.textCommitted.connect(self.commitComment)
    self.scroll_area.viewport().installEventFilter(self)
    self.canvas.commentRequested.connect(self.openComment)
    self.thumbnailResumeTimer = QTimer(self)
    self.thumbnailResumeTimer.setSingleShot(True)
    self.thumbnailResumeTimer.timeout.connect(
      lambda: self.thumbnail_panel.loadTimer.start(100))
    self.canvas.interactionStarted.connect(self.pauseThumbnails)
    self.canvas.interactionFinished.connect(self.deferThumbnails)
    self.commentPopup.editor.textChanged.connect(self.deferThumbnails)
    self.scroll_area.horizontalScrollBar().valueChanged.connect(self.positionComment)
    self.scroll_area.verticalScrollBar().valueChanged.connect(self.positionComment)
    self.savedPath = None
    self.recoveryFile = None
    self.recoveryBlocked = False
    self.recoveryRoot = os.path.join(QStandardPaths.writableLocation(
      QStandardPaths.StandardLocation.AppLocalDataLocation), 'recovery')
    self.recoveryTimer = QTimer(self)
    self.recoveryTimer.setSingleShot(True)
    self.recoveryTimer.timeout.connect(self.writeRecovery)
    self.searchResults = []
    self.searchIndex = -1
    self.setAcceptDrops(True)
    self.annot_store.onChanged = self.documentChanged
    self.canvas.regionSelected.connect(self.captureRegion)
    self.canvas.textSelected.connect(
      lambda text: self.statusbar.showMessage(
        f'{len(text)} 文字を選択しました。⌘Cでコピー', 3000))
    menu = QMenu('編集', self)
    self.menuBar().insertMenu(self.menuBar().actions()[1], menu)
    self.undoAction = self.addDocumentAction(
      menu, '取り消す', QKeySequence.StandardKey.Undo, self.undoDocument)
    self.redoAction = self.addDocumentAction(
      menu, 'やり直す', QKeySequence.StandardKey.Redo, self.redoDocument)
    self.addDocumentAction(menu, '選択文字をコピー',
                           QKeySequence.StandardKey.Copy, self.copyText)
    self.addDocumentAction(menu, '文字選択ツール', None,
                           lambda: self._set_tool(ToolMode.TEXT_SELECT))
    self.addDocumentAction(menu, '下線', 'U',
                           lambda: self._set_tool(ToolMode.UNDERLINE))
    self.addDocumentAction(menu, '検索', QKeySequence.StandardKey.Find,
                           self.focusSearch)
    fileMenu = self.menuBar().actions()[0].menu()
    self.addDocumentAction(fileMenu, 'PDFを別名で保存...',
                           QKeySequence.StandardKey.SaveAs,
                           lambda: self.savePdf(True))
    self.addDocumentAction(fileMenu, '印刷...',
                           QKeySequence.StandardKey.Print, self.printDocument)
    self.addDocumentAction(fileMenu, '領域キャプチャ...', None,
                           lambda: self._set_tool(ToolMode.REGION))
    self.searchBar = QToolBar('検索と選択', self)
    self.addToolBarBreak()
    self.addToolBar(self.searchBar)
    self.searchInput = QLineEdit()
    self.searchInput.setPlaceholderText('文書全体を検索（Enterで実行）')
    self.searchInput.setMaximumWidth(320)
    self.searchInput.returnPressed.connect(self.searchDocument)
    self.searchBar.addWidget(self.searchInput)
    for title, callback in (
        ('検索', self.searchDocument),
        ('前の結果', lambda: self.stepSearch(-1)),
        ('次の結果', lambda: self.stepSearch(1))):
      action = QAction(title, self)
      action.triggered.connect(callback)
      self.searchBar.addAction(action)
    self.searchCount = QLabel('0件')
    self.searchBar.addWidget(self.searchCount)
    self.searchBar.addSeparator()
    self.searchBar.addAction('文字選択',
                             lambda: self._set_tool(ToolMode.TEXT_SELECT))
    self.searchBar.addAction('領域キャプチャ',
                             lambda: self._set_tool(ToolMode.REGION))
    for entry in self.menuBar().actions():
      if entry.menu():
        for action in entry.menu().actions():
          shortcut = action.shortcut().toString()
          if len(shortcut) == 1 or shortcut == 'Esc':
            action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            self.canvas.addAction(action)
    self.documentChanged()

  def addDocumentAction(self, menu, title, shortcut, callback):
    action = QAction(title, self)
    if shortcut is not None:
      action.setShortcut(QKeySequence(shortcut))
    action.triggered.connect(callback)
    menu.addAction(action)
    return action

  def documentChanged(self):
    self.canvas.set_annotations(
      self.annot_store.get_page_annotations(self.current_page))
    if self.canvas._selected_annot not in self.canvas.annotations:
      self.canvas._selected_annot = None
    self.annot_panel.refresh(self.annot_store)
    if hasattr(self, 'undoAction'):
      self.undoAction.setEnabled(self.annot_store.canUndo)
      self.redoAction.setEnabled(self.annot_store.canRedo)
    if self.doc.is_open:
      self.refreshAnnotationLayer()
      self.recoveryTimer.start(500)
    popup = self.commentPopup
    if popup.annotationId:
      item = next((a for a in self.canvas.annotations
                   if a.id == popup.annotationId), None)
      if item is None:
        popup.forget()
      elif popup.isVisible():
        popup.showAnnotation(item)
        self.positionComment()
    self.setWindowModified(self.annot_store.dirty)
    name = os.path.basename(self.savedPath or self.doc.file_path or '')
    self.setWindowTitle(f'Mac PDF Viewer — {name}[*]')

  def pauseThumbnails(self):
    self.thumbnailResumeTimer.stop()
    self.thumbnail_panel.loadTimer.stop()

  def deferThumbnails(self):
    self.thumbnail_panel.loadTimer.stop()
    self.thumbnailResumeTimer.start(500)

  def undoDocument(self):
    focused = QApplication.focusWidget()
    if isinstance(focused, QTextEdit):
      focused.undo()
    else:
      self.commentPopup.flush()
      self.annot_store.undo()

  def redoDocument(self):
    focused = QApplication.focusWidget()
    if isinstance(focused, QTextEdit):
      focused.redo()
    else:
      self.commentPopup.flush()
      self.annot_store.redo()

  def commitComment(self, identity, text):
    item = next((a for a in self.annot_store.get_all() if a.id == identity), None)
    if item and item.text != text:
      item.text = text
      self.annot_store.update(item)

  def eventFilter(self, watched, event):
    if (watched is self.scroll_area.viewport()
        and event.type() == QEvent.Type.Resize):
      QTimer.singleShot(0, self.positionComment)
    return super().eventFilter(watched, event)

  def openComment(self, annotation):
    self.commentPopup.showAnnotation(annotation, focus=True)
    self.positionComment()
    QTimer.singleShot(0, self.positionComment)

  def positionComment(self, *_):
    from PyQt6.QtCore import QPoint
    popup = self.commentPopup
    item = next((a for a in self.canvas.annotations
                 if a.id == popup.annotationId), None)
    if not item or not popup.isVisible():
      return
    anchor = self.canvas.mapTo(self.scroll_area.viewport(), QPoint(
      round((item.x + max(item.width, 24)) * self.canvas.zoom),
      round(item.y * self.canvas.zoom)))
    viewport = self.scroll_area.viewport()
    popup.move(max(0, min(anchor.x() + 12, viewport.width() - popup.width())),
               max(0, min(anchor.y(), viewport.height() - popup.height())))

  def refreshAnnotationLayer(self):
    if not self.doc.is_open:
      self.canvas.annotationSprites = []
      return
    self.canvas.annotationSprites = []
    try:
      self.canvas.annotationSprites = self.doc.annotationRenderer.sprites(
        self.current_page,
        self.annot_store.get_page_annotations(self.current_page),
        self.canvas.zoom)
      self.canvas.update()
    except Exception as error:
      self.statusbar.showMessage(f'注釈を描画できません: {error}', 8000)

  def confirmUnsaved(self):
    self.commentPopup.flush()
    if not self.annot_store.dirty:
      return True
    answer = QMessageBox.warning(
      self, '未保存の変更', '注釈の変更を保存しますか？',
      QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
      | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Save)
    if answer == QMessageBox.StandardButton.Save:
      return self.savePdf()
    if answer == QMessageBox.StandardButton.Discard:
      self.writeRecovery(False)
      return True
    return False

  def prepareRecovery(self, path):
    self.recoveryTimer.stop()
    self.recoveryBlocked = False
    stat = os.stat(path)
    identity = f'{os.path.realpath(path)}:{stat.st_size}:{stat.st_mtime_ns}'
    key = hashlib.sha256(identity.encode('utf-8')).hexdigest()
    self.recoveryFile = os.path.join(self.recoveryRoot, key + '.json')
    if not os.path.isfile(self.recoveryFile):
      return False
    try:
      with open(self.recoveryFile, encoding='utf-8') as stream:
        metadata = json.load(stream)
      if not metadata.get('recovery_pending'):
        return False
      recovered = AnnotationStore()
      recovered.load(self.recoveryFile)
      items = recovered.get_all()
      originals = {a.source_xref: a for a in self.doc.originalAnnotations}
      for item in items:
        original = originals.get(item.source_xref)
        if original and original.page == item.page:
          item.id = original.id
      if any(a.page >= self.doc.page_count for a in items):
        raise ValueError('復旧データのページ番号が不正です。')
      answer = QMessageBox.question(
        self, '編集内容の復旧', '前回の未保存の注釈を復旧しますか？',
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.Yes)
      if answer == QMessageBox.StandardButton.Yes:
        self.annot_store.replaceAll(items)
        return True
      self.writeRecovery(False)
    except Exception as error:
      self.recoveryBlocked = True
      QMessageBox.warning(self, '復旧データの読込失敗',
                          f'{error}\n復旧ファイルは上書きせず保持します。')
    return False

  def writeRecovery(self, pending=None):
    self.recoveryTimer.stop()
    if not self.recoveryFile or self.recoveryBlocked or not self.doc.is_open:
      return
    try:
      os.makedirs(self.recoveryRoot, mode=0o700, exist_ok=True)
      if pending is None:
        pending = self.annot_store.dirty
      self.annot_store.save(self.recoveryFile, recoveryPending=pending)
    except OSError as error:
      self.statusbar.showMessage(f'自動復旧用データを保存できません: {error}', 8000)

  def savePdf(self, saveAs=False):
    self.commentPopup.flush()
    if not self.doc.is_open:
      return False
    path = None if saveAs else self.savedPath
    if not path:
      initial = os.path.splitext(self.doc.file_path)[0] + '_annotated.pdf'
      path, _ = QFileDialog.getSaveFileName(
        self, '注釈付きPDFを保存', initial, 'PDF (*.pdf)')
      if not path:
        return False
      if not path.lower().endswith('.pdf'):
        path += '.pdf'
    if os.path.exists(path):
      answer = QMessageBox.question(
        self, '上書きの確認', f'既存のPDFを置き換えますか？\n{path}',
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No)
      if answer != QMessageBox.StandardButton.Yes:
        return False
    try:
      saveDocument(self.doc.doc, self.annot_store.get_all(),
                   self.doc.originalAnnotations, path)
    except Exception as error:
      QMessageBox.critical(self, '保存失敗', str(error))
      return False
    self.savedPath = path
    self.annot_store.markSaved()
    self.writeRecovery(False)
    self.statusbar.showMessage('PDFを保存しました', 3000)
    return True

  def importLegacy(self, path):
    legacy = os.path.splitext(path)[0] + '.pdfannot'
    if not os.path.isfile(legacy):
      return
    answer = QMessageBox.question(
      self, '旧形式の注釈', '同名の.pdfannotを読み込みますか？\n'
      '元ファイルは変更しません。保存済みPDFへの再読込は重複にご注意ください。',
      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
      QMessageBox.StandardButton.No)
    if answer != QMessageBox.StandardButton.Yes:
      return
    try:
      imported = AnnotationStore()
      imported.load(legacy)
      items = imported.get_all()
      if any(a.page >= self.doc.page_count for a in items):
        raise ValueError('PDFのページ数と注釈データが一致しません。')
      for item in items:
        item.source_xref = 0
        self.annot_store.add(item)
    except Exception as error:
      QMessageBox.warning(self, '移行失敗', str(error))

  def focusSearch(self):
    self.searchBar.show()
    self.searchInput.setFocus()
    self.searchInput.selectAll()

  def searchDocument(self):
    if not self.doc.is_open:
      return
    query = self.searchInput.text().strip()
    self.searchResults = []
    self.searchIndex = -1
    progress = QProgressDialog('検索中...', 'キャンセル', 0,
                               self.doc.page_count, self)
    progress.setWindowModality(Qt.WindowModality.WindowModal)
    if query:
      for page in self.doc.doc:
        progress.setValue(page.number)
        if progress.wasCanceled():
          break
        for rect in page.search_for(query):
          self.searchResults.append(
            (page.number, tuple(rect * page.rotation_matrix)))
    progress.close()
    self.stepSearch(1)

  def stepSearch(self, direction):
    if self.searchResults:
      self.searchIndex = (self.searchIndex + direction) % len(self.searchResults)
      page, rect = self.searchResults[self.searchIndex]
      self.go_to_page(page)
      self.canvas.searchRects = [r for p, r in self.searchResults if p == page]
      self.canvas.activeSearchRect = rect
      self.centerSearchResult()
      QTimer.singleShot(0, self.centerSearchResult)
    else:
      self.canvas.searchRects = []
      self.canvas.activeSearchRect = None
    self.searchCount.setText(
      f'{self.searchIndex + 1} / {len(self.searchResults)}件')
    self.canvas.update()

  def centerSearchResult(self):
    if not self.searchResults or self.searchIndex < 0:
      return
    page, rect = self.searchResults[self.searchIndex]
    if page != self.current_page:
      return
    from PyQt6.QtCore import QPoint
    scale = self.canvas.zoom
    point = self.canvas.mapTo(self.canvas_container, QPoint(
      round((rect[0] + rect[2]) * scale / 2),
      round((rect[1] + rect[3]) * scale / 2)))
    for bar, value in (
        (self.scroll_area.horizontalScrollBar(), point.x()),
        (self.scroll_area.verticalScrollBar(), point.y())):
      bar.setValue(value - bar.pageStep() // 2)

  def copyText(self):
    focused = QApplication.focusWidget()
    if isinstance(focused, (QLineEdit, QTextEdit)):
      focused.copy()
    elif self.canvas.selectedText:
      QApplication.clipboard().setText(self.canvas.selectedText)

  def markupSelectedText(self, mode):
    words = self.canvas.selectedWords
    if not words:
      return False
    quads = [w[7] if len(w) > 7 else
             [[w[0], w[1]], [w[2], w[1]], [w[0], w[3]], [w[2], w[3]]]
             for w in words]
    rect = fitz.Rect(words[0][:4])
    for word in words[1:]:
      rect |= fitz.Rect(word[:4])
    self.annot_store.add(Annotation(
      type=mode, page=self.current_page,
      x=rect.x0, y=rect.y0, width=rect.width, height=rect.height,
      quads=quads, color=self.color_btn.color.name(), opacity=0.35,
      text=self.canvas.selectedText,
    ))
    self.canvas.selectedWords = []
    self.canvas.selectedText = ''
    self.canvas.update()
    return True

  def captureRegion(self, rect):
    if not self.doc.is_open:
      return
    dpi, ok = QInputDialog.getItem(
      self, '領域キャプチャ', '解像度 (DPI)',
      ['72', '96', '150', '200', '300'], 2, False)
    if not ok:
      return
    include = QMessageBox.question(
      self, '領域キャプチャ', '注釈を含めますか？',
      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
      | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Yes)
    if include == QMessageBox.StandardButton.Cancel:
      return
    try:
      document = (buildDocument(self.doc.doc, self.annot_store.get_all(),
                               self.doc.originalAnnotations)
                  if include == QMessageBox.StandardButton.Yes else
                  fitz.open(stream=self.doc.doc.tobytes(), filetype='pdf'))
      try:
        if include == QMessageBox.StandardButton.No:
          for page in document:
            for annot in list(page.annots() or []):
              page.delete_annot(annot)
        image = renderImage(document, self.current_page, int(dpi),
                            (rect.left(), rect.top(), rect.right(), rect.bottom()))
      finally:
        document.close()
      QApplication.clipboard().setImage(image)
      path, _ = QFileDialog.getSaveFileName(
        self, '画像を保存（クリップボードにはコピー済み）',
        'capture.png', 'PNG (*.png);;JPEG (*.jpg);;BMP (*.bmp)')
      if path and not image.save(path):
        raise OSError('画像を保存できませんでした。')
      self.statusbar.showMessage('領域をクリップボードへコピーしました', 3000)
    except Exception as error:
      QMessageBox.critical(self, 'キャプチャ失敗', str(error))

  def printDocument(self):
    if not self.doc.is_open:
      return
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    dialog = QPrintDialog(printer, self)
    dialog.setMinMax(1, self.doc.page_count)
    if dialog.exec() != QPrintDialog.DialogCode.Accepted:
      return
    first = max(1, printer.fromPage()) - 1
    last = printer.toPage() or self.doc.page_count
    document = None
    painter = QPainter()
    try:
      document = buildDocument(self.doc.doc, self.annot_store.get_all(),
                               self.doc.originalAnnotations)
      if not painter.begin(printer):
        raise OSError('印刷を開始できませんでした。')
      for index in range(first, min(last, self.doc.page_count)):
        if index > first and not printer.newPage():
          raise OSError('印刷ページを追加できませんでした。')
        image = renderImage(document, index, 150)
        pageRect = printer.pageRect(QPrinter.Unit.DevicePixel)
        target = QRectF(0, 0, pageRect.width(), pageRect.height())
        size = image.size().scaled(target.size().toSize(),
                                    Qt.AspectRatioMode.KeepAspectRatio)
        destination = QRectF(0, 0, size.width(), size.height())
        destination.moveCenter(target.center())
        painter.drawImage(destination, image)
    except Exception as error:
      printer.abort()
      QMessageBox.critical(self, '印刷失敗', str(error))
    finally:
      if painter.isActive():
        painter.end()
      if document:
        document.close()

  def dragEnterEvent(self, event):
    urls = event.mimeData().urls()
    if len(urls) == 1 and urls[0].isLocalFile():
      if urls[0].toLocalFile().lower().endswith('.pdf'):
        event.acceptProposedAction()

  def dropEvent(self, event):
    urls = event.mimeData().urls()
    if len(urls) == 1 and urls[0].isLocalFile():
      self.open_pdf(urls[0].toLocalFile())
      event.acceptProposedAction()
