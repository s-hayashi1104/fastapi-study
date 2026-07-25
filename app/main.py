"""アプリ本体（起動と組み立てだけを担う薄いファイル）。

- FastAPI インスタンスの生成
- テーブル作成
- 各ルーターの取り込み（include_router）
個々のエンドポイントの実装は app/routers/ 以下に置く。
"""

from fastapi import FastAPI

from app.database import Base, engine
from app.routers import items

app = FastAPI(title="FastAPI Study", version="0.4.0")

# アプリ起動時にテーブルを作成する（存在しなければ CREATE TABLE を発行）。
# 学習用の簡易手順。実務ではマイグレーションツール(Alembic)で管理する。
Base.metadata.create_all(bind=engine)

# items 関連のエンドポイントを取り込む。
app.include_router(items.router)


@app.get("/")
def read_root() -> dict[str, str]:
    return {"message": "Hello FastAPI"}
