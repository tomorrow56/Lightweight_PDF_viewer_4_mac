#!/bin/bash
# Mac PDF Viewer - .app バンドル作成スクリプト
# py2app を使用してスタンドアロンの .app を生成します

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "======================================"
echo "  Mac PDF Viewer ビルドスクリプト"
echo "======================================"

# py2app のインストール確認
python3 -c "import py2app" 2>/dev/null || {
    echo "py2app をインストール中..."
    pip3 install py2app
}

# setup.py が存在する場合はビルド実行
if [ -f "setup.py" ]; then
    echo "アプリをビルド中..."
    python3 setup.py py2app
    echo ""
    echo "ビルド完了！"
    echo "dist/Mac PDF Viewer.app を Applications フォルダにコピーしてください。"
else
    echo "setup.py が見つかりません。"
    echo "run.sh を使用して起動してください: ./run.sh"
fi
