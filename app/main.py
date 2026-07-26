"""アプリ本体（起動と組み立てだけを担う薄いファイル）。

- FastAPI インスタンスの生成
- 各ルーターの取り込み（include_router）
個々のエンドポイントの実装は app/routers/ 以下に置く。

スキーマ（テーブル定義）は Alembic マイグレーションで管理する。
アプリ起動前に `alembic upgrade head` を実行してDBを最新スキーマにする。
（以前は Base.metadata.create_all で起動時に作っていたが、それだと
既存DBへの列追加などスキーマ変更を反映できないため移行した。）
"""

from fastapi import FastAPI

from app.routers import items

app = FastAPI(title="FastAPI Study", version="0.5.0")

# items 関連のエンドポイントを取り込む。
app.include_router(items.router)


@app.get("/")
def read_root() -> dict[str, str]:
    return {"message": "Hello FastAPI"}
