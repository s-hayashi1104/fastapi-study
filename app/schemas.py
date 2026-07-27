"""API の入出力に使う Pydantic スキーマ。

DB テーブルの定義（models.py の ItemORM）とは役割が違う。
- schemas: API がやり取りする JSON の形 + バリデーション
- models:  DB に保存する行の形
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ItemCreate(BaseModel):
    """新規作成・更新で受け取る入力データ。

    Field でフィールドごとの制約を宣言する。制約に反する入力は
    関数に入る前に FastAPI/Pydantic が弾き、422 を返す。

    extra="forbid" で「スキーマに無いフィールド」も 422 で弾く。
    既定（extra="ignore"）だと未知キーは黙って捨てられ、is_offer の
    タイプミスのようなクライアント側の誤りに気づけない。入力を厳格化して
    早期にエラーを表面化させる（多層防御 / ハードニング）。
    """
    model_config = ConfigDict(extra="forbid")

    sku: str = Field(min_length=1, max_length=50, description="商品コード（業務上の一意キー）")
    name: str = Field(min_length=1, max_length=100, description="商品名")
    price: float = Field(gt=0, description="価格（0より大きい）")
    is_offer: bool = Field(default=False, description="セール対象かどうか")


class Item(ItemCreate):
    """レスポンスで返すデータ。入力に id とタイムスタンプを足したもの。

    created_at / updated_at はサーバ側で自動設定される読み取り専用の値。
    入力用の ItemCreate には含めない（クライアントに指定させない）。
    """
    id: int
    created_at: datetime
    updated_at: datetime

    # from_attributes=True で、ORM オブジェクト（ItemORM）の属性から
    # 直接 Pydantic モデルを組み立てられるようにする。
    model_config = ConfigDict(from_attributes=True)
