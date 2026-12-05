#!/usr/bin/env python3
"""
Mac PDF Viewer - 軽量PDFビュワー
PDF-XChange Viewer風のコメント追加・ページキャプチャ機能付き
"""

import sys
import os

# PyQt6のインポート
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt, QEvent, QTimer
from PyQt6.QtGui import QIcon

from pdfviewer.ui.viewer_window import PDFViewerWindow


class PDFApplication(QApplication):
    def __init__(self, args):
        super().__init__(args)
        self.window = None
        self.pendingFiles = []

    def event(self, event):
        if event.type() == QEvent.Type.FileOpen:
            path = event.file()
            if self.window:
                QTimer.singleShot(0, lambda: self.window.open_pdf(path))
            else:
                self.pendingFiles.append(path)
            return True
        return super().event(event)


def main():
    app = PDFApplication(sys.argv)
    app.setApplicationName("Mac PDF Viewer")
    app.setApplicationVersion("1.2.0")
    app.setOrganizationName("MacPDFViewer")

    # macOS風スタイル
    app.setStyle("Fusion")

    # ダークモード対応のパレット設定
    from PyQt6.QtGui import QPalette, QColor
    palette = app.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor(245, 245, 247))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(30, 30, 30))
    palette.setColor(QPalette.ColorRole.Base, QColor(255, 255, 255))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(240, 240, 242))
    palette.setColor(QPalette.ColorRole.Button, QColor(230, 230, 235))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(30, 30, 30))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(0, 122, 255))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
    app.setPalette(palette)

    window = PDFViewerWindow()
    app.window = window
    window.show()
    if app.pendingFiles:
        path = app.pendingFiles[-1]
        QTimer.singleShot(0, lambda: window.open_pdf(path))

    # コマンドライン引数でPDFを開く
    if len(sys.argv) > 1:
        pdf_path = sys.argv[1]
        if os.path.exists(pdf_path) and pdf_path.lower().endswith('.pdf'):
            window.open_pdf(pdf_path)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
