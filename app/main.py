from typing import Optional

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel

app = FastAPI(title="FastAPI Study", version="0.2.0")


# ---- スキーマ定義 -------------------------------------------------

class ItemCreate(BaseModel):
    """新規作成・更新で受け取る入力データ。"""
    name: str
    price: float
    is_offer: bool = False


class Item(ItemCreate):
    """レスポンスで返すデータ。入力に id を足したもの。"""
    id: int


# ---- 簡易データストア（メモリ上） ---------------------------------
# 本来は DB を使うが、学習用に辞書で代用する。
# キー: item_id, 値: Item
items: dict[int, Item] = {}


# ---- エンドポイント -----------------------------------------------

@app.get("/")
def read_root():
    return {"message": "Hello FastAPI"}


@app.get("/items", response_model=list[Item])
def list_items():
    """登録されている全アイテムを一覧で返す。"""
    return list(items.values())


@app.get("/items/{item_id}", response_model=Item)
def get_item(item_id: int):
    """1件取得。存在しなければ 404 を返す。"""
    item = items.get(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


@app.post("/items", response_model=Item, status_code=201)
def create_item(payload: ItemCreate):
    """新規作成。既存の最大 id + 1 を採番するので、
    PUT で作られた id とも衝突せず、既存を上書きしない。"""
    new_id = max(items) + 1 if items else 1
    item = Item(id=new_id, **payload.model_dump())
    items[new_id] = item
    return item


@app.put("/items/{item_id}", response_model=Item)
def upsert_item(item_id: int, payload: ItemCreate, response: Response):
    """upsert（無ければ作成、あれば更新）。

    - 既存を更新した場合 -> 200 OK
    - 新規に作成した場合 -> 201 Created
    """
    is_new = item_id not in items
    item = Item(id=item_id, **payload.model_dump())
    items[item_id] = item
    response.status_code = 201 if is_new else 200
    return item


@app.delete("/items/{item_id}", status_code=204)
def delete_item(item_id: int):
    """削除。存在しなければ 404 を返す。成功時は本文なし(204)。"""
    if item_id not in items:
        raise HTTPException(status_code=404, detail="Item not found")
    del items[item_id]
    return None
