from fastapi import Depends, FastAPI, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import Base, engine, get_db
from app.models import ItemORM

app = FastAPI(title="FastAPI Study", version="0.3.0")

# アプリ起動時にテーブルを作成する（存在しなければ CREATE TABLE を発行）。
# 学習用の簡易手順。実務ではマイグレーションツール(Alembic)で管理する。
Base.metadata.create_all(bind=engine)


# ---- スキーマ定義（API の入出力の形）-----------------------------

class ItemCreate(BaseModel):
    """新規作成・更新で受け取る入力データ。

    Field でフィールドごとの制約を宣言する。制約に反する入力は
    関数に入る前に FastAPI/Pydantic が弾き、422 を返す。
    """
    name: str = Field(min_length=1, max_length=100, description="商品名")
    price: float = Field(gt=0, description="価格（0より大きい）")
    is_offer: bool = Field(default=False, description="セール対象かどうか")


class Item(ItemCreate):
    """レスポンスで返すデータ。入力に id を足したもの。"""
    id: int

    # from_attributes=True で、ORM オブジェクト（ItemORM）の属性から
    # 直接 Pydantic モデルを組み立てられるようにする。
    model_config = ConfigDict(from_attributes=True)


# ---- エンドポイント -----------------------------------------------

@app.get("/")
def read_root():
    return {"message": "Hello FastAPI"}


@app.get("/items", response_model=list[Item])
def list_items(db: Session = Depends(get_db)):
    """登録されている全アイテムを一覧で返す。"""
    return db.scalars(select(ItemORM)).all()


@app.get("/items/{item_id}", response_model=Item)
def get_item(item_id: int, db: Session = Depends(get_db)):
    """1件取得。存在しなければ 404 を返す。"""
    item = db.get(ItemORM, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


@app.post("/items", response_model=Item, status_code=201)
def create_item(payload: ItemCreate, db: Session = Depends(get_db)):
    """新規作成。id は DB が自動採番する（アプリ側で採番しない）。"""
    item = ItemORM(**payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)  # DB が採番した id を item に反映させる
    return item


@app.post("/items/batch", response_model=list[Item], status_code=201)
def create_items_batch(payloads: list[ItemCreate], db: Session = Depends(get_db)):
    """複数アイテムをまとめて作成する（トランザクションの原子性デモ）。

    全件を add したあと、最後に「1回だけ」commit する。
    途中で問題（バッチ内の名前重複）を見つけたら commit せずに中断するので、
    既に add 済みのものも含めて 1件も確定しない = 全部成功 or 0件（all or nothing）。
    エラー時の巻き戻しは get_db の except（rollback）が担当する。
    """
    seen_names: set[str] = set()
    created: list[ItemORM] = []
    for payload in payloads:
        # バッチ内で名前が重複していたら、その時点で 400 で中断する。
        # commit 前なので、ここまでに add したものは確定していない。
        if payload.name in seen_names:
            raise HTTPException(
                status_code=400,
                detail=f"Duplicate name in batch: {payload.name}",
            )
        seen_names.add(payload.name)
        item = ItemORM(**payload.model_dump())
        db.add(item)
        created.append(item)

    db.commit()  # ここに到達したときだけ、全件まとめて確定する
    for item in created:
        db.refresh(item)  # DB が採番した id を反映
    return created


@app.put("/items/{item_id}", response_model=Item)
def upsert_item(item_id: int, payload: ItemCreate, response: Response,
                db: Session = Depends(get_db)):
    """upsert（無ければ作成、あれば更新）。

    - 既存を更新した場合 -> 200 OK
    - 新規に作成した場合 -> 201 Created
    """
    item = db.get(ItemORM, item_id)
    if item is None:
        # 指定された id で新規作成
        item = ItemORM(id=item_id, **payload.model_dump())
        db.add(item)
        response.status_code = 201
    else:
        # 既存レコードのフィールドを更新
        for key, value in payload.model_dump().items():
            setattr(item, key, value)
        response.status_code = 200
    db.commit()
    db.refresh(item)
    return item


@app.delete("/items/{item_id}", status_code=204)
def delete_item(item_id: int, db: Session = Depends(get_db)):
    """削除。存在しなければ 404 を返す。成功時は本文なし(204)。"""
    item = db.get(ItemORM, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    db.delete(item)
    db.commit()
    return None
