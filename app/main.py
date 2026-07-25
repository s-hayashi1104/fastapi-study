from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

app = FastAPI(title="FastAPI Study", version="0.2.0")


# ---- スキーマ定義 -------------------------------------------------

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


# ---- 簡易データストア（メモリ上） ---------------------------------
# 本来は DB を使うが、学習用に辞書で代用する。
# キー: item_id, 値: Item
items: dict[int, Item] = {}


# ---- ストア操作ヘルパー -------------------------------------------

def _store_item(item_id: int, payload: ItemCreate) -> Item:
    """指定 id で Item を組み立ててストアに保存し、保存した Item を返す。

    create（POST）と upsert（PUT）で共通の「作って保存する」処理を集約する。
    """
    item = Item(id=item_id, **payload.model_dump())
    items[item_id] = item
    return item


def _next_id() -> int:
    """新しい id を採番する。既存の最大 id + 1 を返すので、
    POST でも PUT で作られた id と衝突せず、既存を上書きしない。"""
    # items（辞書）をそのまま条件に使うと、Python は「空かどうか」で真偽を判断する。つまり items が空でなければ +1 空なら 1 にする。ちなみにmax() は空のものに使うとエラーになる
    return max(items) + 1 if items else 1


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
    """新規作成。衝突しない id を採番して保存する。"""
    return _store_item(_next_id(), payload)


@app.put("/items/{item_id}", response_model=Item)
def upsert_item(item_id: int, payload: ItemCreate, response: Response):
    """upsert（無ければ作成、あれば更新）。

    - 既存を更新した場合 -> 200 OK
    - 新規に作成した場合 -> 201 Created
    """
    is_new = item_id not in items
    item = _store_item(item_id, payload)
    response.status_code = 201 if is_new else 200
    return item


@app.delete("/items/{item_id}", status_code=204)
def delete_item(item_id: int):
    """削除。存在しなければ 404 を返す。成功時は本文なし(204)。"""
    if item_id not in items:
        raise HTTPException(status_code=404, detail="Item not found")
    del items[item_id]
    return None
