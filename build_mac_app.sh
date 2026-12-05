#!/bin/bash
# Mac PDF Viewer - .app バンドル作成スクリプト
# py2app を使用してスタンドアロンの .app を生成します

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"
PYTHON="${PYTHON:-$SCRIPT_DIR/.venv/bin/python}"
export COPYFILE_DISABLE=1
clean_metadata() {
    dot_clean -m "$SCRIPT_DIR"
    local environment
    environment="$("$PYTHON" -c 'import sys; print(sys.prefix if sys.prefix != sys.base_prefix else "")')"
    if [ -n "$environment" ] && [ "$environment" != "$SCRIPT_DIR/.venv" ]; then
        dot_clean -m "$environment"
    fi
}
if [ ! -x "$PYTHON" ]; then
    echo '先に専用仮想環境 .venv を作成してください。'
    exit 1
fi
if [ "$("$PYTHON" -c 'import platform; print(platform.machine())')" != arm64 ]; then
    echo 'Apple Siliconのarm64 Pythonでビルドしてください。'
    exit 1
fi
if ! "$PYTHON" - <<'PY'
import sys
import sysconfig

target = sysconfig.get_config_var('MACOSX_DEPLOYMENT_TARGET')
supported = target and tuple(map(int, str(target).split('.')[:2])) <= (14, 0)
sys.exit(0 if supported else 1)
PY
then
    echo 'このPythonの最低対応OSはmacOS 14を超えるか不明です。'
    echo 'macOS 14以下を対象にしたarm64 Pythonの専用環境をPYTHONで指定してください。'
    exit 1
fi
clean_metadata
"$PYTHON" -m pip install -r requirements-build.txt

echo "======================================"
echo "  Mac PDF Viewer ビルドスクリプト"
echo "======================================"

# py2app のインストール確認
"$PYTHON" -c "import py2app" 2>/dev/null || {
    echo "py2app をインストール中..."
    "$PYTHON" -m pip install 'py2app==0.28.8'
}

# setup.py が存在する場合はビルド実行
if [ -f "setup.py" ]; then
    echo "アプリをビルド中..."
    clean_metadata
    BUILD_ROOT="${BUILD_ROOT:-$(mktemp -d "${TMPDIR:-/tmp}/mac-pdf-viewer.XXXXXX")}"
    mkdir -p "$BUILD_ROOT" "$SCRIPT_DIR/dist"
    dot_clean -m "$BUILD_ROOT"
    "$PYTHON" setup.py py2app \
        --bdist-base "$BUILD_ROOT/build" --dist-dir "$BUILD_ROOT/dist"
    APP_PATH="$BUILD_ROOT/dist/Mac PDF Viewer.app"
    dot_clean -m "$APP_PATH"
    codesign --verify --deep --strict "$APP_PATH"
    ARCHIVE_PATH="$SCRIPT_DIR/dist/Mac PDF Viewer-$(date +%Y%m%d-%H%M%S).zip"
    ditto -c -k --keepParent "$APP_PATH" "$ARCHIVE_PATH"
    echo ""
    echo "ビルド完了！"
    echo "アプリ: $APP_PATH"
    echo "ZIP: $ARCHIVE_PATH"
    echo 'ZIPをMac内部ディスク上で展開して使用してください。'
    echo 'このビルドは開発用ad-hoc署名です。一般配布には署名・公証が必要です。'
else
    echo "setup.py が見つかりません。"
    echo "run.sh を使用して起動してください: ./run.sh"
fi
