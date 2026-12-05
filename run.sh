#!/bin/bash
# Mac PDF Viewer 起動スクリプト

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"
PYTHON="${PYTHON:-$SCRIPT_DIR/.venv/bin/python}"
if [ ! -x "$PYTHON" ]; then
    echo '専用仮想環境 .venv を作成し、requirements.txtをインストールしてください。'
    exit 1
fi

# Python3 の存在確認
if ! command -v python3 &>/dev/null; then
    echo "エラー: Python3 が見つかりません。"
    echo "https://www.python.org/ からインストールしてください。"
    exit 1
fi

# 必要なパッケージの確認・インストール
echo "依存パッケージを確認中..."
"$PYTHON" -c "import PyQt6" 2>/dev/null || {
    echo "PyQt6 をインストール中..."
    "$PYTHON" -m pip install -r requirements.txt
}
"$PYTHON" -c "import fitz" 2>/dev/null || {
    echo "PyMuPDF をインストール中..."
    "$PYTHON" -m pip install -r requirements.txt
}

echo "Mac PDF Viewer を起動中..."
exec "$PYTHON" main.py "$@"
