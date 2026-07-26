# fastapi-study

![CI](https://github.com/s-hayashi1104/fastapi-study/actions/workflows/ci.yml/badge.svg)

FastAPI を学習するためのリポジトリ。

## セットアップ

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# DB を最新スキーマにする（items テーブルなどを作成）
alembic upgrade head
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
| GET | `/` | 動作確認（`{"message": "Hello FastAPI"}` を返す） |
| GET | `/items` | 全アイテムの一覧を返す |
| GET | `/items/{item_id}` | 1件取得。存在しなければ 404 |
| POST | `/items` | 新規作成（id は DB が自動採番）。成功時 201 |
| POST | `/items/batch` | 複数アイテムを一括作成（全部成功 or 0件の原子性デモ）。成功時 201 |
| PUT | `/items/{item_id}` | upsert（無ければ作成=201 / あれば更新=200） |
| DELETE | `/items/{item_id}` | 削除。存在しなければ 404、成功時 204（本文なし） |

## データベース / マイグレーション（Alembic）

スキーマ（テーブル定義）は **Alembic マイグレーション**で管理する。
`Base.metadata.create_all` は使わない（既存DBへの列追加などスキーマ変更を
反映できないため）。マイグレーションファイルは `alembic/versions/` にあり、
DBの現在位置は `alembic_version` テーブルで管理される。

### よく使うコマンド

```bash
# DB を最新スキーマまで進める（初回のテーブル作成もこれ）
alembic upgrade head

# 現在のリビジョンを確認
alembic current

# 1つ前に戻す / 最初まで戻す
alembic downgrade -1
alembic downgrade base
```

### スキーマを変更したとき（モデルを編集したら）

1. `app/models.py` を編集する（列の追加・変更など）
2. モデルとDBの差分から新しいマイグレーションを自動生成する

   ```bash
   alembic revision --autogenerate -m "変更内容の説明"
   ```

3. 生成された `alembic/versions/*.py` を**必ず目で確認**して調整する
   （autogenerate は万能ではない。特に SQLite は `ALTER TABLE` が限定的なため、
   `env.py` で batch mode を有効にしてテーブル再作成方式で適用している）
4. 反映する

   ```bash
   alembic upgrade head
   ```

接続先URLは `alembic/env.py` が `app.database.DATABASE_URL` から設定するため、
`alembic.ini` にはURLを書かない（アプリと二重管理しない）。

## 開発

### テスト

```bash
pytest -q
```

`pyproject.toml` の `[tool.pytest.ini_options]` で `pythonpath = ["."]` を
設定しているため、リポジトリルートで実行すれば `app` パッケージが解決される
（`PYTHONPATH` を手動で指定する必要はない）。

### 型チェック

```bash
mypy app
```

`pyproject.toml` の `[tool.mypy]` で厳しめの設定（`disallow_untyped_defs` など）
と Pydantic プラグインを有効化している。

### CI

`.github/workflows/ci.yml` で、push / Pull Request のたびに GitHub Actions 上で
`mypy app` と `pytest -q` が自動実行される。テストや型チェックが失敗すると
CI が赤くなり、問題のある変更に気づける。
