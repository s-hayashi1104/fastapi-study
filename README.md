# fastapi-study

FastAPI を学習するためのリポジトリ。

## セットアップ

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 依存関係ファイルについて

- `requirements.txt` — 直接使うライブラリのみ（人間が管理する用）
- `requirements.lock.txt` — 間接依存も含めた全ライブラリをバージョン固定（`pip freeze` で生成）。環境を完全に再現したいときは `pip install -r requirements.lock.txt` を使う。

## 起動

```bash
uvicorn app.main:app --reload
```

- API: http://127.0.0.1:8000
- Swagger UI (自動生成ドキュメント): http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc

## エンドポイント

| メソッド | パス | 説明 |
|---|---|---|
| GET | `/` | 動作確認 |
| GET | `/items/{item_id}` | パス/クエリパラメータの例 |
| POST | `/items` | リクエストボディ (Pydantic) の例 |
