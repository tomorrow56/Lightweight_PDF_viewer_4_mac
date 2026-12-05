from datetime import datetime

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QPoint
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygon
from PyQt6.QtWidgets import (
  QFrame, QVBoxLayout, QHBoxLayout, QLabel, QToolButton, QTextEdit,
  QSizeGrip,
)


class CommentPopup(QFrame):
  textCommitted = pyqtSignal(str, str)

  def __init__(self, parent):
    super().__init__(parent, Qt.WindowType.SubWindow)
    self.annotationId = None
    self.originalText = ''
    self.timer = QTimer(self)
    self.timer.setSingleShot(True)
    self.timer.timeout.connect(self.flush)
    self.setObjectName('commentPopup')
    self.setStyleSheet('''
      QFrame#commentPopup { background: #fff7ac; border: 1px solid #958500; }
      QTextEdit { background: #fffbd5; color: #202020; border: none; }
      QLabel { color: #282600; background: transparent; }
      QToolButton { color: #282600; border: none; background: #eee060; }
    ''')
    self.resize(290, 180)
    self.setMinimumSize(180, 110)
    layout = QVBoxLayout(self)
    layout.setContentsMargins(12, 4, 5, 3)
    layout.setSpacing(3)
    header = QHBoxLayout()
    self.heading = QLabel()
    self.heading.setTextFormat(Qt.TextFormat.PlainText)
    self.heading.setToolTip('作成者・更新日時')
    header.addWidget(self.heading, 1)
    closeButton = QToolButton()
    closeButton.setText('×')
    closeButton.setToolTip('コメントを閉じる（注釈は削除しません）')
    closeButton.clicked.connect(self.closeComment)
    header.addWidget(closeButton)
    layout.addLayout(header)
    self.editor = QTextEdit()
    self.editor.setAcceptRichText(False)
    self.editor.setPlaceholderText('コメントを入力してください')
    self.editor.textChanged.connect(lambda: self.timer.start(350))
    layout.addWidget(self.editor, 1)
    footer = QHBoxLayout()
    footer.addStretch()
    footer.addWidget(QSizeGrip(self))
    layout.addLayout(footer)
    self.hide()

  def showAnnotation(self, annotation, focus=False):
    if self.annotationId != annotation.id:
      self.flush()
      self.annotationId = annotation.id
      self.originalText = annotation.text
      self.editor.blockSignals(True)
      self.editor.setPlainText(annotation.text)
      self.editor.blockSignals(False)
    elif not self.timer.isActive() and self.originalText != annotation.text:
      self.originalText = annotation.text
      self.editor.blockSignals(True)
      self.editor.setPlainText(annotation.text)
      self.editor.blockSignals(False)
    date = annotation.modified_at or annotation.created_at
    try:
      timestamp = (datetime.strptime(date[2:16], '%Y%m%d%H%M%S')
                   if date.startswith('D:') else datetime.fromisoformat(date))
      date = timestamp.strftime('%Y/%m/%d %H:%M')
    except ValueError:
      date = date.replace('T', ' ')[:16]
    author = annotation.author or 'コメント'
    self.heading.setText(f'{author}  {date}')
    self.heading.setToolTip(f'{author}\n{date}')
    self.show()
    self.raise_()
    if focus:
      self.editor.setFocus()

  def flush(self):
    self.timer.stop()
    text = self.editor.toPlainText()
    if self.annotationId and text != self.originalText:
      self.originalText = text
      self.textCommitted.emit(self.annotationId, text)

  def closeComment(self):
    self.flush()
    self.hide()

  def forget(self):
    self.timer.stop()
    self.annotationId = None
    self.hide()

  def paintEvent(self, event):
    super().paintEvent(event)
    painter = QPainter(self)
    painter.setPen(QPen(QColor('#958500')))
    painter.setBrush(QColor('#eee060'))
    painter.drawPolygon(QPolygon([QPoint(0, 18), QPoint(9, 11), QPoint(9, 25)]))
