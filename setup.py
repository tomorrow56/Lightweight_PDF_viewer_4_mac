"""
py2app セットアップスクリプト
Mac用スタンドアロン .app バンドルを生成する

使用方法:
    python3 setup.py py2app
"""

from setuptools import setup

APP = ['main.py']
DATA_FILES = []
OPTIONS = {
    'argv_emulation': False,
    'iconfile': 'icon.icns',  # アイコンファイル（任意）
    'plist': {
        'CFBundleName': 'Mac PDF Viewer',
        'CFBundleDisplayName': 'Mac PDF Viewer',
        'CFBundleGetInfoString': "軽量PDFビュワー",
        'CFBundleIdentifier': "com.macpdfviewer.app",
        'CFBundleVersion': "1.0.0",
        'CFBundleShortVersionString': "1.0.0",
        'NSHumanReadableCopyright': u"Mac PDF Viewer",
        'CFBundleDocumentTypes': [
            {
                'CFBundleTypeName': 'PDF Document',
                'CFBundleTypeExtensions': ['pdf'],
                'CFBundleTypeRole': 'Viewer',
            }
        ],
        'NSHighResolutionCapable': True,
    },
    'packages': ['PyQt6', 'fitz'],
    'includes': [
        'pdf_document',
        'annotations',
        'page_widget',
        'thumbnail_panel',
        'annotation_panel',
        'capture',
        'viewer_window',
    ],
}

setup(
    app=APP,
    name='Mac PDF Viewer',
    data_files=DATA_FILES,
    options={'py2app': OPTIONS},
    setup_requires=['py2app'],
)
