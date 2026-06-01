# Mac PDF Viewer

**Mac用軽量PDFビュワー** — PDF-XChange Viewer風のコメント追加・ページキャプチャ機能付き

---

## 機能一覧

### PDF表示
- PDFファイルの高品質レンダリング（PyMuPDF使用）
- ページサムネイル一覧（左パネル）
- ズーム: 25%〜400%、幅に合わせる、全体表示
- Ctrl+ホイールでスムーズズーム
- キーボードでページ移動

### 注釈・コメント機能
| ツール | ショートカット | 説明 |
|--------|--------------|------|
| 選択ツール | Esc | 注釈の選択・移動 |
| テキスト注釈 | N | 付箋スタイルのテキストメモ |
| ハイライト | H | テキストのハイライト |
| 下線 | U | テキストへの下線 |
| 手書き | F | フリーハンド描画 |
| 矩形 | R | 矩形の描画 |
| 楕円 | E | 楕円の描画 |
| 矢印 | A | 矢印の描画 |
| テキストボックス | T | テキスト入力ボックス |
| スタンプ | S | 承認・却下などのスタンプ |

- **注釈の編集**: ダブルクリックでテキスト編集
- **注釈の削除**: 選択後 Delete/Backspace キー、または右クリックメニュー
- **色変更**: ツールバーのカラーボタン、または右クリックメニュー
- **自動保存**: PDFと同じフォルダに `.pdfannot` ファイルとして自動保存
- **コメント一覧**: 右パネルで全注釈を一覧表示・ジャンプ

### ページキャプチャ機能
- 現在のページ / すべてのページ / ページ範囲を指定してキャプチャ
- 出力フォーマット: PNG / JPEG / BMP
- 解像度: 72〜300 DPI
- アノテーションの合成オプション
- ショートカット: `Ctrl+Shift+S`

---

## インストール・起動方法

### 必要環境
- macOS 10.14 以降
- Python 3.9 以降

### 方法1: シェルスクリプトで起動（推奨）

```bash
# 初回のみ: 実行権限を付与
chmod +x run.sh

# 起動
./run.sh

# PDFファイルを直接開く場合
./run.sh /path/to/document.pdf
```

### 方法2: 手動インストール

```bash
# 依存パッケージのインストール
pip3 install -r requirements.txt

# 起動
python3 main.py

# PDFファイルを直接開く場合
python3 main.py /path/to/document.pdf
```

### 方法3: .app バンドルとして使用（上級者向け）

```bash
# py2app でスタンドアロンアプリを生成
pip3 install py2app
python3 setup.py py2app

# 生成されたアプリを Applications フォルダへ
cp -r "dist/Mac PDF Viewer.app" /Applications/
```

---

## キーボードショートカット

| ショートカット | 機能 |
|--------------|------|
| ⌘O | PDFを開く |
| ⌘S | 注釈を保存 |
| Ctrl+Shift+S | ページキャプチャ |
| ← / → | 前/次のページ |
| ↑ / ↓ | 前/次のページ |
| ⌘+ | 拡大 |
| ⌘- | 縮小 |
| Ctrl+ホイール | ズーム |
| Ctrl+W | 幅に合わせる |
| Ctrl+Shift+W | 全体表示 |
| Esc | 選択ツール |
| N | テキスト注釈 |
| H | ハイライト |
| F | 手書き |
| R | 矩形 |
| E | 楕円 |
| A | 矢印 |
| T | テキストボックス |
| S | スタンプ |
| Delete / Backspace | 選択注釈を削除 |

---

## ファイル構成

```
pdf_viewer/
├── main.py              # エントリーポイント
├── viewer_window.py     # メインウィンドウ
├── pdf_document.py      # PDFドキュメント管理
├── annotations.py       # 注釈データモデル
├── page_widget.py       # PDFページ描画キャンバス
├── thumbnail_panel.py   # サムネイルパネル
├── annotation_panel.py  # コメント一覧パネル
├── capture.py           # ページキャプチャ機能
├── setup.py             # py2app ビルド設定
├── requirements.txt     # 依存パッケージ
├── run.sh               # 起動スクリプト
└── README.md            # このファイル
```

---

## 注釈データの保存形式

注釈は PDF と同じディレクトリに `.pdfannot` 拡張子の JSON ファイルとして保存されます。

例: `document.pdf` → `document.pdfannot`

```json
{
  "version": "1.0",
  "pdf_path": "/path/to/document.pdf",
  "annotations": [
    {
      "id": "uuid",
      "type": "text_note",
      "page": 0,
      "x": 100.0,
      "y": 200.0,
      "width": 24.0,
      "height": 24.0,
      "color": "#FFD700",
      "opacity": 0.9,
      "text": "注釈テキスト",
      "created_at": "2024-01-01T00:00:00",
      "modified_at": "2024-01-01T00:00:00"
    }
  ]
}
```

---

## ライセンス

MIT License

使用ライブラリ:
- [PyQt6](https://www.riverbankcomputing.com/software/pyqt/) — GUI フレームワーク
- [PyMuPDF](https://pymupdf.readthedocs.io/) — PDF レンダリング
