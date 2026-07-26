"""SQLAlchemy の ORM モデル（DB テーブルの定義）。

Pydantic の Item（API の入出力の形）とは別物であることに注意。
- ItemORM: DB の items テーブルの1行を表す（永続化の形）
- Item / ItemCreate (main.py): API でやり取りする JSON の形
役割が違うので分けて定義する。
"""

from sqlalchemy import Boolean, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ItemORM(Base):
    __tablename__ = "items"

    # primary_key=True かつ Integer の主キーは、SQLite では自動採番される。
    # これまでアプリ側で max(items)+1 していた採番を DB に任せられる。
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # sku（商品コード）を業務上の一意キーとする。UNIQUE を付けて
    # 「同じ sku は1件まで」を DB レベルで保証する。
    # name は表示名なので重複を許す（別メーカーの同名商品などがあり得る）。
    # 一意性の最終保証は、同時実行でもすり抜けない DB 制約に持たせる（TOCTOU 対策）。
    sku: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    is_offer: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
