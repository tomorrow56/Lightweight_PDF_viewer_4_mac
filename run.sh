#!/bin/bash
# Mac PDF Viewer 起動スクリプト

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Python3 の存在確認
if ! command -v python3 &>/dev/null; then
    echo "エラー: Python3 が見つかりません。"
    echo "https://www.python.org/ からインストールしてください。"
    exit 1
fi

# 必要なパッケージの確認・インストール
echo "依存パッケージを確認中..."
python3 -c "import PyQt6" 2>/dev/null || {
    echo "PyQt6 をインストール中..."
    pip3 install PyQt6
}
python3 -c "import fitz" 2>/dev/null || {
    echo "PyMuPDF をインストール中..."
    pip3 install PyMuPDF
}

echo "Mac PDF Viewer を起動中..."
python3 main.py "$@"
