import copy
import json
import os
import tempfile
import unittest
from unittest.mock import patch, Mock
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import fitz
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtWidgets import QApplication, QMessageBox, QFileDialog
from PyQt6.QtTest import QTest

from pdfviewer.core.annotations import Annotation, AnnotationStore
from pdfviewer.features.document_actions import renderImage
from pdfviewer.core.pdf_annotations import readAnnotations, saveDocument, buildDocument
from pdfviewer.core.pdf_document import PDFDocument
from pdfviewer.ui.viewer_window import PDFViewerWindow
from pdfviewer.ui.page_widget import ToolMode
from main import PDFApplication


APP = QApplication.instance() or PDFApplication([])


class PdfViewerTests(unittest.TestCase):
  def setUp(self):
    self.temporary = tempfile.TemporaryDirectory()
    self.addCleanup(self.temporary.cleanup)
    from PyQt6.QtCore import QSettings
    settingsPath = os.path.join(self.temporary.name, 'preferences.ini')
    settingsPatch = patch(
      'pdfviewer.ui.viewer_window.QSettings',
      side_effect=lambda *args: QSettings(
        settingsPath, QSettings.Format.IniFormat))
    settingsPatch.start()
    self.addCleanup(settingsPatch.stop)
    self.source = os.path.join(self.temporary.name, '原本.pdf')
    self.output = os.path.join(self.temporary.name, '注釈.pdf')
    with fitz.open() as doc:
      page = doc.new_page(width=400, height=500)
      page.insert_text((40, 60), 'Hello PDF search test')
      page = doc.new_page(width=400, height=500)
      page.insert_text((40, 60), 'Hello rotated page')
      page.set_rotation(90)
      doc.save(self.source)

  def test_standard_annotation_round_trip(self):
    items = []
    for index, kind in enumerate((
        'text_note', 'highlight', 'underline', 'freehand',
        'rectangle', 'ellipse', 'arrow', 'text_box', 'stamp')):
      items.append(Annotation(
        type=kind, page=0, x=40, y=80 + index * 40,
        width=100, height=25, text='日本語の注釈',
        points=[{'x': 40, 'y': 200}, {'x': 100, 'y': 220}],
      ))
    original = Path(self.source).read_bytes()
    with fitz.open(self.source) as doc:
      saveDocument(doc, items, [], self.output)
      fixture = os.environ.get('PDF_VIEWER_SAMPLE')
      if fixture:
        saveDocument(doc, items, [], fixture)
    with fitz.open(self.output) as doc:
      page = doc[0]
      natives = list(page.annots())
      self.assertEqual(len(natives), 9)
      self.assertTrue(all(a.info['content'] == '日本語の注釈'
                          for a in natives))
      self.assertTrue(all(a.flags & fitz.PDF_ANNOT_IS_PRINT for a in natives))
      self.assertEqual(len(readAnnotations(doc)), 9)
    self.assertEqual(Path(self.source).read_bytes(), original)

  def test_rotated_coordinates_and_region(self):
    item = Annotation(type='rectangle', page=1, x=60, y=70,
                      width=100, height=30)
    with fitz.open(self.source) as doc:
      saveDocument(doc, [item], [], self.output)
    with fitz.open(self.output) as doc:
      restored = readAnnotations(doc)[0]
      self.assertAlmostEqual(restored.x, item.x, delta=3)
      self.assertAlmostEqual(restored.y, item.y, delta=3)
      image = renderImage(doc, 1, 144, (20, 30, 120, 90))
      self.assertEqual((image.width(), image.height()), (200, 120))

  def test_edit_delete_and_preserve_unsupported(self):
    with fitz.open(self.source) as doc:
      page = doc[0]
      page.add_rect_annot((20, 20, 50, 50))
      page.add_stamp_annot((80, 80, 180, 110))
      doc.save(self.output)
    with fitz.open(self.output) as doc:
      originals = readAnnotations(doc)
      self.assertEqual(len(originals), 1)
      result = buildDocument(doc, [], originals)
      try:
        page = result[0]
        remaining = list(page.annots())
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0].type[0], fitz.PDF_ANNOT_STAMP)
      finally:
        result.close()

  def test_history_tracks_mutation_and_saved_state(self):
    store = AnnotationStore()
    store.reset([])
    item = Annotation(type='rectangle', x=10, y=20, width=30, height=40)
    store.add(item)
    store.markSaved()
    item.x = 90
    store.update(item)
    self.assertTrue(store.dirty)
    store.undo()
    self.assertEqual(store.get_all()[0].x, 10)
    self.assertFalse(store.dirty)
    store.redo()
    self.assertEqual(store.get_all()[0].x, 90)
    store.delete(item.id)
    store.undo()
    self.assertEqual(len(store.get_all()), 1)

  def test_failed_save_preserves_existing_file(self):
    with fitz.open(self.source) as doc:
      with open(self.output, 'wb') as stream:
        stream.write(b'original bytes')
      with patch('pdfviewer.core.pdf_annotations.os.replace', side_effect=OSError('denied')):
        with self.assertRaises(OSError):
          saveDocument(doc, [], [], self.output)
    with open(self.output, 'rb') as stream:
      self.assertEqual(stream.read(), b'original bytes')

  def test_failed_open_preserves_current_document(self):
    doc = PDFDocument()
    self.addCleanup(doc.close)
    self.assertTrue(doc.open(self.source))
    self.assertFalse(doc.open(self.output))
    self.assertTrue(doc.is_open)
    self.assertEqual(doc.page_count, 2)

  def test_legacy_migration_and_invalid_data(self):
    path = os.path.join(self.temporary.name, 'legacy.pdfannot')
    with open(path, 'w') as stream:
      json.dump({'version': '1.0', 'annotations': [
        Annotation(x=150, y=300).to_dict()]}, stream)
    store = AnnotationStore()
    store.load(path)
    self.assertEqual(store.get_all()[0].x, 72)
    self.assertEqual(store.get_all()[0].y, 144)
    with open(path, 'w') as stream:
      stream.write('{broken')
    with self.assertRaises(ValueError):
      store.load(path)
    self.assertEqual(store.get_all()[0].x, 72)

  def createWindow(self):
    window = PDFViewerWindow()
    window.recoveryRoot = os.path.join(self.temporary.name, 'recovery')
    window.open_pdf(self.source)
    def cleanup():
      window.annot_store.markSaved()
      window.close()
    self.addCleanup(cleanup)
    return window

  def test_search_arrows_center_and_mark_current_result(self):
    window = self.createWindow()
    window.show()
    window.zoom_level = 2
    window._render_page()
    APP.processEvents()
    from PyQt6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    window.searchResults = [(0, (40, 50, 120, 65)),
                            (0, (40, 420, 120, 435)),
                            (1, (50, 60, 100, 75))]
    window.searchIndex = -1
    window.stepSearch(1)
    APP.processEvents()
    self.assertEqual(window.canvas.activeSearchRect,
                     window.searchResults[0][1])
    first = window.scroll_area.verticalScrollBar().value()
    from PyQt6.QtWidgets import QToolButton
    nextButton = next(button for button in
                      window.navigationToolbar.findChildren(QToolButton)
                      if button.defaultAction() is not None and
                      button.defaultAction().toolTip() == '次の結果')
    QTest.mouseClick(nextButton, Qt.MouseButton.LeftButton)
    APP.processEvents()
    self.assertEqual(window.searchIndex, 1)
    self.assertGreater(window.scroll_area.verticalScrollBar().value(), first)
    self.assertEqual(window.canvas.activeSearchRect,
                     window.searchResults[1][1])
    window.stepSearch(1)
    APP.processEvents()
    self.assertEqual(window.current_page, 1)
    self.assertEqual(window.canvas.activeSearchRect,
                     window.searchResults[2][1])
    previousButton = next(button for button in
                          window.navigationToolbar.findChildren(QToolButton)
                          if button.defaultAction() is not None and
                          button.defaultAction().toolTip() == '前の結果')
    QTest.mouseClick(previousButton, Qt.MouseButton.LeftButton)
    APP.processEvents()
    self.assertEqual(window.current_page, 0)
    self.assertEqual(window.searchIndex, 1)

  def test_recent_files_limit_order_restore_and_open(self):
    import shutil
    window = self.createWindow()
    paths = []
    for index in range(11):
      path = os.path.join(self.temporary.name, f'document-{index}.pdf')
      shutil.copyfile(self.source, path)
      window.open_pdf(path)
      paths.append(os.path.realpath(path))
    self.assertEqual(window.recentFiles, list(reversed(paths))[:10])
    window.open_pdf(paths[4])
    self.assertEqual(window.recentFiles[0], paths[4])
    self.assertEqual(len(window.recentFiles), 10)
    restored = PDFViewerWindow()
    self.addCleanup(restored.close)
    self.assertEqual(restored.recentFiles, window.recentFiles)
    action = restored.recentFilesMenu.actions()[1]
    target = action.data()
    action.trigger()
    self.assertEqual(os.path.realpath(restored.doc.file_path), target)
    self.assertEqual(restored.recentFiles[0], target)
    before = list(restored.recentFiles)
    with patch.object(QMessageBox, 'critical'):
      restored.open_pdf(os.path.join(self.temporary.name, 'missing.pdf'))
    self.assertEqual(restored.recentFiles, before)

  def test_document_search_menu_shares_working_actions(self):
    from PyQt6.QtCore import QCoreApplication, QEvent
    window = self.createWindow()
    window.show()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    document = next(action.menu() for action in window.menuBar().actions()
                    if action.text() == 'ドキュメント')
    search = next(action.menu() for action in document.actions()
                  if action.text() == '検索')
    window.activateWindow()
    APP.processEvents()
    search.actions()[0].trigger()
    self.assertTrue(window.searchInput.hasFocus())
    for title, expected in (('次の結果', 1), ('前の結果', 0)):
      window.searchResults = [(0, (40, 50, 120, 65)),
                              (0, (40, 420, 120, 435))]
      window.searchIndex = 0 if expected == 1 else 1
      action = next(action for action in search.actions()
                    if action.text() == title)
      self.assertIn(action, window.navigationToolbar.actions())
      action.trigger()
      self.assertEqual(window.searchIndex, expected)

  def test_preferences_round_trip(self):
    from PyQt6.QtGui import QColor
    window = self.createWindow()
    window.fileToolbar.hide()
    window.annotationToolbar.hide()
    window.thumbnailAction.trigger()
    window.commentPanelAction.trigger()
    window.color_btn.set_color(QColor('#123456'))
    window.line_width_combo.setCurrentText('6')
    window.savePreferences()
    restored = self.createWindow()
    self.assertTrue(restored.fileToolbar.isHidden())
    self.assertTrue(restored.annotationToolbar.isHidden())
    self.assertFalse(restored.navigationToolbar.isHidden())
    self.assertFalse(restored.thumbnailAction.isChecked())
    self.assertTrue(restored.thumbnail_panel.isHidden())
    self.assertFalse(restored.commentPanelAction.isChecked())
    self.assertEqual(restored.canvas.current_color.name(), '#123456')
    self.assertEqual(restored.canvas.current_line_width, 6)
    restored.fileToolbar.show()
    restored.savePreferences()
    window.restorePreferences()
    self.assertFalse(window.fileToolbar.isHidden())

  def test_resize_annotation_handles_and_undo(self):
    window = self.createWindow()
    item = Annotation(type='text_box', page=0, x=50, y=80,
                      width=100, height=50, text='resize')
    window.annot_store.add(item)
    canvas = window.canvas
    canvas.set_tool(ToolMode.SELECT)
    canvas._selected_annot = item
    z = canvas.zoom
    from PyQt6.QtCore import QPoint
    start = QPoint(round(150 * z), round(130 * z))
    end = QPoint(round(190 * z), round(160 * z))
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
    self.assertEqual(canvas._resize_handle, 7)
    QTest.mouseMove(canvas, end)
    self.assertEqual(item.width, 100)
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=end)
    resized = window.annot_store.get_all()[0]
    self.assertAlmostEqual(resized.width, 140, delta=1 / z)
    self.assertAlmostEqual(resized.height, 80, delta=1 / z)
    window.annot_store.undo()
    original = window.annot_store.get_all()[0]
    self.assertEqual((original.width, original.height), (100, 50))
    window.annot_store.redo()
    self.assertAlmostEqual(window.annot_store.get_all()[0].width,
                           140, delta=1 / z)

  def test_annotation_edit_reuses_page_raster(self):
    import time
    window = self.createWindow()
    if os.environ.get('PDF_VIEWER_BENCHMARK'):
      with fitz.open() as document:
        for index in range(8):
          page = document.new_page(width=600, height=800)
          image = fitz.Pixmap(fitz.csRGB, 1000, 1000,
                              os.urandom(3_000_000), False)
          page.insert_image(page.rect, pixmap=image)
        document.save(self.output)
      window.open_pdf(self.output)
    raster = window.canvas.pixmap.cacheKey()
    characters = window.canvas.words
    with patch('pdfviewer.core.pdf_annotations.buildDocument', wraps=buildDocument) as rebuild:
      start = time.perf_counter()
      for index in range(5):
        window.annot_store.add(Annotation(
          type='rectangle', x=40 + index * 10, y=100,
          width=80, height=30))
      elapsed = (time.perf_counter() - start) * 1000 / 5
      print(f'\nAnnotation add average: {elapsed:.2f} ms', flush=True)
      self.assertEqual(rebuild.call_count, 0)
      self.assertEqual(window.canvas.pixmap.cacheKey(), raster)
      self.assertIs(window.canvas.words, characters)

  def test_viewer_preserves_filled_form_appearance(self):
    from PyQt6.QtGui import QImage
    from pdfviewer.features.document_actions import renderImage
    with fitz.open() as document:
      page = document.new_page(width=400, height=500)
      hidden = page.add_rect_annot(fitz.Rect(10, 10, 200, 200))
      hidden.set_flags(fitz.PDF_ANNOT_IS_HIDDEN)
      hidden.update()
      widget = fitz.Widget()
      widget.field_name = 'filled-field'
      widget.field_type = fitz.PDF_WIDGET_TYPE_TEXT
      widget.rect = fitz.Rect(40, 60, 300, 120)
      widget.field_value = 'Filled form value'
      page.add_widget(widget)
      document.save(self.output)
    viewer = PDFDocument()
    self.addCleanup(viewer.close)
    self.assertTrue(viewer.open(self.output))
    actual = viewer.get_page_pixmap(0, dpi=96).toImage().convertToFormat(
      QImage.Format.Format_RGB32)
    expected = renderImage(viewer.doc, 0, 96).convertToFormat(
      QImage.Format.Format_RGB32)
    self.assertEqual(actual, expected)
    self.assertEqual(viewer.annotationRenderer.sprites(
      0, viewer.originalAnnotations, 96 / 72), [])

  def test_pdf_note_identifiers_are_unique_across_pages(self):
    with fitz.open() as document:
      for _ in range(2):
        page = document.new_page()
        page.add_text_annot((40, 60), 'ページごとのコメント')
      items = readAnnotations(document)
      self.assertEqual(len({item.id for item in items}), 2)
      with buildDocument(document, items[1:], items) as edited:
        self.assertEqual(len(list(edited[0].annots() or [])), 0)
        self.assertEqual(len(list(edited[1].annots() or [])), 1)

  def test_comment_popup_edit_save_reopen_and_switch(self):
    from PyQt6.QtCore import QPointF
    window = self.createWindow()
    window.show()
    window.canvas._create_text_note(QPointF(100, 120))
    popup = window.commentPopup
    self.assertTrue(popup.isVisible())
    self.assertEqual(popup.windowType(), Qt.WindowType.SubWindow)
    APP.processEvents()
    self.assertTrue(popup.editor.hasFocus())
    QTest.keyClicks(popup.editor, 'draft comment')
    self.assertEqual(popup.editor.toPlainText(), 'draft comment')
    item = window.annot_store.get_all()[0]
    self.assertEqual(item.type, 'text_note')
    popup.closeComment()
    window.annot_store.markSaved()
    window.canvas.set_tool(ToolMode.SELECT)
    position = QPointF((item.x + 5) * window.canvas.zoom,
                       (item.y + 5) * window.canvas.zoom).toPoint()
    QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton, pos=position)
    self.assertTrue(popup.isVisible())
    self.assertFalse(window.annot_store.dirty)
    popup.editor.setPlainText('吹き出しのコメントです。')
    window.go_to_page(1)
    self.assertFalse(popup.isVisible())
    self.assertEqual(item.text, '吹き出しのコメントです。')
    window.go_to_page(0)
    window.canvas._edit_annotation(item)
    self.assertTrue(popup.isVisible())
    popup.editor.setPlainText('保存直前の変更')
    with patch('pdfviewer.features.document_actions.QFileDialog.getSaveFileName',
               return_value=(self.output, 'PDF')):
      self.assertTrue(window.savePdf())
    with fitz.open(self.output) as document:
      page = document[0]
      note = next(page.annots())
      self.assertEqual(note.info['content'], '保存直前の変更')
      self.assertTrue(note.has_popup)
      self.assertFalse(note.popup_rect.is_empty)
    window.annot_store.undo()
    self.assertEqual(popup.editor.toPlainText(), '吹き出しのコメントです。')
    window.annot_store.delete(item.id)
    self.assertFalse(popup.isVisible())

  def test_annotation_layer_matches_pdf_rotation_and_crop(self):
    from PyQt6.QtGui import QPainter, QImage
    from PyQt6.QtCore import QRectF
    from pdfviewer.features.document_actions import renderImage
    window = self.createWindow()
    for rotation in (0, 90, 180, 270):
      with fitz.open() as document:
        page = document.new_page(width=500, height=650)
        page.set_cropbox(fitz.Rect(30, 40, 480, 620))
        page.set_rotation(rotation)
        document.save(self.output)
      window.open_pdf(self.output)
      items = [
        Annotation(type='rectangle', x=40, y=70, width=110, height=60),
        Annotation(type='text_note', x=170, y=100, text='コメント'),
        Annotation(type='text_box', x=50, y=180, width=180, height=60,
                   text='日本語の吹き出し'),
      ]
      for item in items:
        window.annot_store.add(item)
      image = window.canvas.pixmap.toImage().convertToFormat(
        QImage.Format.Format_RGB32)
      painter = QPainter(image)
      for _, pixmap, rect in window.canvas.annotationSprites:
        target = QRectF(rect.x() * window.canvas.zoom,
                        rect.y() * window.canvas.zoom,
                        rect.width() * window.canvas.zoom,
                        rect.height() * window.canvas.zoom)
        painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
      painter.end()
      with buildDocument(window.doc.doc, items, []) as document:
        expected = renderImage(document, 0, 96).convertToFormat(
          QImage.Format.Format_RGB32)
      actualBytes = image.constBits().asstring(image.sizeInBytes())
      expectedBytes = expected.constBits().asstring(expected.sizeInBytes())
      differences = sum(abs(a - b) > 30 for a, b in
                        zip(actualBytes, expectedBytes))
      self.assertLess(differences / len(actualBytes), 0.005, rotation)
      window.annot_store.markSaved()
      window.close_pdf()
      os.unlink(self.output)

  def test_search_selection_markup_and_save(self):
    window = self.createWindow()
    window.searchInput.setText('Hello')
    window.searchDocument()
    self.assertEqual(len(window.searchResults), 2)
    window.stepSearch(1)
    self.assertEqual(window.current_page, 1)
    window.go_to_page(0)
    window.canvas.selectedWords = window.canvas.words[:2]
    window.canvas.selectedText = 'Hello PDF'
    self.assertTrue(window.markupSelectedText('highlight'))
    self.assertTrue(window.annot_store.canUndo)
    with patch.object(QFileDialog, 'getSaveFileName',
                      return_value=(self.output, 'PDF')):
      self.assertTrue(window.savePdf())
    self.assertFalse(window.annot_store.dirty)
    with fitz.open(self.output) as doc:
      page = doc[0]
      self.assertEqual(list(page.annots())[0].type[0],
                       fitz.PDF_ANNOT_HIGHLIGHT)

  def test_canvas_scale_selection_and_freehand_move(self):
    window = self.createWindow()
    canvas = window.canvas
    self.assertAlmostEqual(canvas.zoom, 96 / 72)
    window._set_tool(ToolMode.TEXT_SELECT)
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton,
                     pos=QPointF(30, 40).toPoint())
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton,
                       pos=QPointF(300, 100).toPoint())
    self.assertIn('Hello', canvas.selectedText)
    item = Annotation(type='freehand', x=20, y=20, width=30, height=30,
                      points=[{'x': 20, 'y': 20}, {'x': 50, 'y': 50}])
    window.annot_store.add(item)
    window._set_tool(ToolMode.SELECT)
    start = QPointF(30 * canvas.zoom, 30 * canvas.zoom).toPoint()
    end = QPointF(60 * canvas.zoom, 60 * canvas.zoom).toPoint()
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
    self.assertFalse(window.thumbnail_panel.loadTimer.isActive())
    QTest.mouseMove(canvas, end)
    self.assertEqual(item.x, 20)
    self.assertEqual(item.points[0]['x'], 20)
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=end)
    self.assertTrue(window.thumbnailResumeTimer.isActive())
    self.assertAlmostEqual(item.points[0]['x'], item.x)
    window.annot_store.undo()
    self.assertEqual(window.annot_store.get_all()[0].x, 20)
    window.go_to_page(1)
    self.assertIsNone(canvas._selected_annot)

  def test_recovery_restores_edits_and_preserves_damaged_file(self):
    window = self.createWindow()
    window.annot_store.add(Annotation(type='rectangle', x=40, y=100,
                                      width=80, height=30))
    window.writeRecovery()
    path = window.recoveryFile
    window.annot_store.reset(window.doc.originalAnnotations, self.source)
    with patch.object(QMessageBox, 'question',
                      return_value=QMessageBox.StandardButton.Yes):
      self.assertTrue(window.prepareRecovery(self.source))
    self.assertTrue(window.annot_store.dirty)
    self.assertEqual(len(window.annot_store.get_all()), 1)
    Path(path).write_text('{broken')
    with patch.object(QMessageBox, 'warning'):
      self.assertFalse(window.prepareRecovery(self.source))
    window.writeRecovery()
    self.assertEqual(Path(path).read_text(), '{broken')

  def test_print_to_pdf_and_region_clipboard(self):
    from PyQt6.QtPrintSupport import QPrinter
    from PyQt6.QtCore import QRectF
    from PyQt6.QtGui import QPainter
    drawn = []
    class RecordingPainter(QPainter):
      def drawImage(self, rect, image):
        drawn.append(QRectF(rect))
        super().drawImage(rect, image)
    window = self.createWindow()
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(self.output)
    with patch('pdfviewer.features.document_actions.QPrinter') as printerType, \
         patch('pdfviewer.features.document_actions.QPrintDialog') as dialogType, \
         patch('pdfviewer.features.document_actions.QPainter', RecordingPainter), \
         patch.object(QMessageBox, 'critical') as error:
      printerType.PrinterMode = QPrinter.PrinterMode
      printerType.Unit = QPrinter.Unit
      printerType.return_value = printer
      dialogType.DialogCode.Accepted = 1
      dialogType.return_value.exec.return_value = 1
      window.printDocument()
      error.assert_not_called()
    with fitz.open(self.output) as doc:
      self.assertEqual(doc.page_count, 2)
    printable = printer.pageRect(QPrinter.Unit.DevicePixel)
    self.assertTrue(drawn)
    for rect in drawn:
      self.assertGreaterEqual(rect.left(), 0)
      self.assertGreaterEqual(rect.top(), 0)
      self.assertLessEqual(rect.right(), printable.width())
      self.assertLessEqual(rect.bottom(), printable.height())
    with patch('pdfviewer.features.document_actions.QInputDialog.getItem',
               return_value=('144', True)), \
         patch.object(QMessageBox, 'question',
                      return_value=QMessageBox.StandardButton.Yes), \
         patch.object(QFileDialog, 'getSaveFileName', return_value=('', '')), \
         patch.object(QMessageBox, 'critical') as error:
      window.captureRegion(QRectF(20, 30, 100, 60))
      error.assert_not_called()
    image = APP.clipboard().image()
    self.assertEqual((image.width(), image.height()), (200, 120))

  def test_panel_delete_and_save_failure_keep_state(self):
    window = self.createWindow()
    window.annot_store.add(Annotation())
    item = window.annot_panel.list_widget.item(0)
    window.annot_panel._delete_item(item)
    self.assertEqual(window.annot_panel.list_widget.count(), 0)
    window.annot_store.undo()
    with patch.object(QFileDialog, 'getSaveFileName',
                      return_value=(self.output, 'PDF')), \
         patch('pdfviewer.features.document_actions.saveDocument', side_effect=OSError('denied')), \
         patch.object(QMessageBox, 'critical'):
      self.assertFalse(window.savePdf())
    self.assertTrue(window.annot_store.dirty)
    self.assertEqual(len(window.annot_store.get_all()), 1)

  def test_finder_open_event_and_search_typing(self):
    from PyQt6.QtCore import QEvent
    window = self.createWindow()
    APP.window = window
    self.addCleanup(setattr, APP, 'window', None)
    event = Mock()
    event.type.return_value = QEvent.Type.FileOpen
    event.file.return_value = self.source
    with patch.object(window, 'open_pdf') as opened:
      APP.event(event)
      APP.processEvents()
      opened.assert_called_once_with(self.source)
    window.show()
    window.searchInput.setFocus()
    QTest.keyClicks(window.searchInput, 'Hello NARF')
    self.assertEqual(window.searchInput.text(), 'Hello NARF')
    self.assertEqual(window.canvas.tool_mode, ToolMode.SELECT)

  def test_comment_list_uses_black_without_changing_annotation_colors(self):
    window = self.createWindow()
    for color in ('#ffff00', '#ff0000', '#007aff'):
      note = Annotation(type='text_note', text='コメント', color=color)
      window.annot_store.add(note)
      item = window.annot_panel.list_widget.item(
        window.annot_panel.list_widget.count() - 1)
      self.assertEqual(item.foreground().color().name(), '#000000')
      self.assertEqual(note.color, color)
      note.color = '#00ff00'
      window.annot_store.update(note)
      self.assertEqual(item.foreground().color().name(), '#000000')
      self.assertEqual(note.color, '#00ff00')

  def test_review_toolbars_and_menu_actions_stay_connected(self):
    from PyQt6.QtCore import QCoreApplication, QEvent
    from PyQt6.QtWidgets import QToolBar
    window = self.createWindow()
    window.show()
    APP.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    menus = ['ファイル', '編集', '表示', 'ドキュメント', 'コメント',
             'ツール', 'ウインドウ', 'ヘルプ']
    native = [action.text() for action in window.menuBar().actions()]
    self.assertEqual(menus, native)
    menuToolbar = window.findChild(QToolBar, 'menuToolbar')
    self.assertIsNotNone(menuToolbar)
    menuButtons = [menuToolbar.widgetForAction(action)
                   for action in menuToolbar.actions()]
    self.assertEqual([button.text() for button in menuButtons], menus)
    self.assertTrue(all(button.menu() for button in menuButtons))
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QMouseEvent
    switcher = window.menuSwitcher
    shown = []
    menuButtons[1].showMenu = (
      lambda b=menuButtons[1]: shown.append(b))
    switcher.openMenu = menuButtons[0].menu()
    over = menuButtons[1].mapToGlobal(
      menuButtons[1].rect().center())
    move = QMouseEvent(QEvent.Type.MouseMove, QPointF(0, 0),
                       QPointF(over), Qt.MouseButton.NoButton,
                       Qt.MouseButton.NoButton,
                       Qt.KeyboardModifier.NoModifier)
    QCoreApplication.sendEvent(menuButtons[0].menu(), move)
    self.assertEqual(shown, [menuButtons[1]])
    switcher.openMenu = None
    QCoreApplication.sendEvent(menuButtons[0].menu(), move)
    self.assertEqual(shown, [menuButtons[1]])
    bars = window.findChildren(QToolBar)
    self.assertEqual(len(bars), 4)
    self.assertTrue(all(bar.isVisible() for bar in bars))
    self.assertIs(window.searchInput.parent(), window.navigationToolbar)
    self.assertIs(window.page_spin.parent(), window.navigationToolbar)
    self.assertIs(window.color_btn.parent(), window.annotationToolbar)
    window.chromeToolActions[ToolMode.TEXT_NOTE].trigger()
    self.assertEqual(window.canvas.tool_mode, ToolMode.TEXT_NOTE)
    self.assertTrue(window.tool_buttons[ToolMode.TEXT_NOTE].isChecked())
    QTest.mouseClick(window.tool_buttons[ToolMode.TEXT_SELECT],
                     Qt.MouseButton.LeftButton)
    self.assertEqual(window.canvas.tool_mode, ToolMode.TEXT_SELECT)
    self.assertTrue(window.chromeToolActions[ToolMode.TEXT_SELECT].isChecked())
    self.assertFalse(window.chromeToolActions[ToolMode.TEXT_NOTE].isChecked())
    window.chromeToolActions[ToolMode.REGION].trigger()
    self.assertEqual(window.canvas.tool_mode, ToolMode.REGION)
    self.assertFalse(any(button.isChecked()
                         for button in window.tool_buttons.values()))
    window.page_spin.setValue(2)
    self.assertEqual(window.current_page, 1)
    window.zoom_combo.setCurrentText('125%')
    self.assertEqual(window.zoom_level, 1.25)
    window.searchInput.setText('Hello')
    QTest.keyClick(window.searchInput, Qt.Key.Key_Return)
    self.assertTrue(window.searchResults)
    window._set_tool(ToolMode.TEXT_SELECT)
    window.canvas.selectedWords = window.canvas.words[:2]
    window.canvas.selectedText = 'Hello PDF'
    window.chromeToolActions[ToolMode.HIGHLIGHT].trigger()
    self.assertTrue(window.chromeToolActions[ToolMode.TEXT_SELECT].isChecked())
    self.assertTrue(window.tool_buttons[ToolMode.TEXT_SELECT].isChecked())
    self.assertFalse(window.tool_buttons[ToolMode.HIGHLIGHT].isChecked())
    window.resize(900, 700)
    APP.processEvents()
    self.assertTrue(window.searchInput.isVisible())
    self.assertTrue(window.page_spin.isVisible())
    entries = {action.text() for menu in window.menuBar().actions()
               for action in (menu.menu().actions() if menu.menu() else [])}
    for label in ('ページへ移動...', '注釈の色...', '領域キャプチャ...',
                  'ページキャプチャ...', '検索'):
      self.assertIn(label, entries)
    viewEntries = window.menuBar().actions()[2].menu()
    self.assertEqual(viewEntries.actions()[-1].text(), 'ツールバー')
    commentMenu = window.menuBar().actions()[4].menu()
    widthMenu = next(a.menu() for a in commentMenu.actions() if a.menu())
    self.assertEqual(widthMenu.title(), '線幅')
    window.lineWidthActions[2][1].trigger()
    self.assertEqual(window.canvas.current_line_width, 3)

  def test_menu_shortcuts_are_unique(self):
    window = self.createWindow()
    shortcuts = {}
    for entry in window.menuBar().actions():
      if entry.menu():
        for action in entry.menu().actions():
          shortcut = action.shortcut().toString()
          if shortcut:
            self.assertNotIn(shortcut, shortcuts,
                             f'{action.text()} / {shortcuts.get(shortcut)}')
            shortcuts[shortcut] = action.text()

  def test_visual_smoke(self):
    window = self.createWindow()
    window.annot_store.add(Annotation(
      type='text_box', page=0, x=40, y=100, width=280, height=60,
      text='日本語の注釈 / PDF annotation', color='#007aff'))
    window.show()
    note = Annotation(type='text_note', page=0, x=100, y=220,
                      text='この画像は先月のものなので、差し替えてください。',
                      author='レビュー担当')
    window.annot_store.add(note)
    window.openComment(note)
    APP.processEvents()
    screenshot = os.environ.get('PDF_VIEWER_SCREENSHOT')
    if screenshot:
      self.assertTrue(window.grab().save(screenshot))
    self.assertTrue(window.isVisible())
    self.assertFalse(window.canvas.pixmap.isNull())

  def test_zoom_limits_and_unsaved_cancel(self):
    window = self.createWindow()
    window._set_zoom(0)
    self.assertEqual(window.zoom_level, 0.25)
    window._set_zoom(100)
    self.assertEqual(window.zoom_level, 4)
    window._set_zoom(float('nan'))
    self.assertEqual(window.zoom_level, 4)
    window.annot_store.add(Annotation())
    with patch.object(QMessageBox, 'warning',
                      return_value=QMessageBox.StandardButton.Cancel):
      window.close_pdf()
    self.assertTrue(window.doc.is_open)
    self.assertTrue(window.annot_store.dirty)


if __name__ == '__main__':
  unittest.main()
