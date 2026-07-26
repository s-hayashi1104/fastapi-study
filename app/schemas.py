"""API の入出力に使う Pydantic スキーマ。

DB テーブルの定義（models.py の ItemORM）とは役割が違う。
- schemas: API がやり取りする JSON の形 + バリデーション
- models:  DB に保存する行の形
"""

from pydantic import BaseModel, ConfigDict, Field


class ItemCreate(BaseModel):
    """新規作成・更新で受け取る入力データ。

    Field でフィールドごとの制約を宣言する。制約に反する入力は
    関数に入る前に FastAPI/Pydantic が弾き、422 を返す。
    """
    sku: str = Field(min_length=1, max_length=50, description="商品コード（業務上の一意キー）")
    name: str = Field(min_length=1, max_length=100, description="商品名")
    price: float = Field(gt=0, description="価格（0より大きい）")
    is_offer: bool = Field(default=False, description="セール対象かどうか")


class Item(ItemCreate):
    """レスポンスで返すデータ。入力に id を足したもの。"""
    id: int

    # from_attributes=True で、ORM オブジェクト（ItemORM）の属性から
    # 直接 Pydantic モデルを組み立てられるようにする。
    model_config = ConfigDict(from_attributes=True)
