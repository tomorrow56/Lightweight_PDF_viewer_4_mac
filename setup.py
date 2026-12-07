"""
py2app セットアップスクリプト
Mac用スタンドアロン .app バンドルを生成する

使用方法:
    python3 setup.py py2app
"""

from setuptools import setup
from pathlib import Path

APP = ['main.py']
DATA_FILES = []
OPTIONS = {
    'argv_emulation': False,
    'iconfile': 'icon.icns' if Path('icon.icns').is_file() else None,  # アイコンファイル（任意）
    'arch': 'arm64',
    'plist': {
        'CFBundleName': 'Mac PDF Viewer',
        'CFBundleDisplayName': 'Mac PDF Viewer',
        'CFBundleGetInfoString': "軽量PDFビュワー",
        'CFBundleIdentifier': "com.macpdfviewer.app",
        'CFBundleVersion': "0.2.0",
        'CFBundleShortVersionString': "0.2.0",
        'NSHumanReadableCopyright': u"Mac PDF Viewer",
        'CFBundleDocumentTypes': [
            {
                'CFBundleTypeName': 'PDF Document',
                'CFBundleTypeExtensions': ['pdf'],
                'CFBundleTypeRole': 'Editor',
                'LSItemContentTypes': ['com.adobe.pdf'],
                'LSHandlerRank': 'Alternate',
            }
        ],
        'NSHighResolutionCapable': True,
        'LSMinimumSystemVersion': '14.0',
    },
    'packages': ['fitz', 'pymupdf'],
    'qt_plugins': ['platforms/libqcocoa.dylib', 'imageformats'],
    'excludes': ['tkinter', 'test', 'unittest'],
    'strip': False,
    'includes': [
        'pdfviewer',
        'pdfviewer.core.pdf_document',
        'pdfviewer.core.annotations',
        'pdfviewer.core.pdf_annotations',
        'pdfviewer.core.page_renderer',
        'pdfviewer.ui.page_widget',
        'pdfviewer.ui.viewer_window',
        'pdfviewer.ui.thumbnail_panel',
        'pdfviewer.ui.annotation_panel',
        'pdfviewer.ui.comment_popup',
        'pdfviewer.ui.window_chrome',
        'pdfviewer.features.capture',
        'pdfviewer.features.document_actions',
        'PyQt6.QtCore',
        'PyQt6.QtGui',
        'PyQt6.QtWidgets',
        'PyQt6.QtPrintSupport',
    ],
}

setup(
    app=APP,
    name='Mac PDF Viewer',
    data_files=DATA_FILES,
    options={'py2app': OPTIONS},
    setup_requires=['py2app'],
)
