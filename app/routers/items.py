"""items 関連のエンドポイントをまとめたルーター。

APIRouter は「エンドポイントの部分集合」をまとめる仕組み。
main.py から app.include_router() で本体に取り込む。
将来 users や orders が増えても、ここと同じ要領でファイルを足すだけでよい。
"""

from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ItemORM
from app.schemas import Item, ItemCreate

# prefix="/items" で、この router 内の全パスの先頭に /items が付く。
# tags は Swagger UI 上でのグループ名。
router = APIRouter(prefix="/items", tags=["items"])


def _commit_or_conflict(db: Session) -> None:
    """commit を試み、一意制約違反なら 409 Conflict に変換する。

    sku の UNIQUE 制約に違反すると、DB は commit 時に IntegrityError を投げる。
    そのままだと 500 になってしまうので、ここで捕まえて「重複」を意味する
    409 に翻訳する。捕捉後はセッションが壊れた状態なので必ず rollback してから
    HTTPException を送出する（rollback しないと以降の DB 操作が失敗する）。
    """
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Item sku already exists")


@router.get("", response_model=list[Item])
def list_items(db: Session = Depends(get_db)) -> Sequence[ItemORM]:
    """登録されている全アイテムを一覧で返す。"""
    return db.scalars(select(ItemORM)).all()


@router.get("/{item_id}", response_model=Item)
def get_item(item_id: int, db: Session = Depends(get_db)) -> ItemORM:
    """1件取得。存在しなければ 404 を返す。"""
    item = db.get(ItemORM, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


@router.post("", response_model=Item, status_code=201)
def create_item(payload: ItemCreate, db: Session = Depends(get_db)) -> ItemORM:
    """新規作成。id は DB が自動採番する（アプリ側で採番しない）。"""
    item = ItemORM(**payload.model_dump())
    db.add(item)
    _commit_or_conflict(db)  # sku が既存と重複していれば 409
    db.refresh(item)  # DB が採番した id を item に反映させる
    return item


@router.post("/batch", response_model=list[Item], status_code=201)
def create_items_batch(
    payloads: Annotated[list[ItemCreate], Body(min_length=1)],
    db: Session = Depends(get_db),
) -> list[ItemORM]:
    """複数アイテムをまとめて作成する（トランザクションの原子性デモ）。

    Body(min_length=1) で「最低1件」を要求する。空配列 [] は「作るものが無い」
    ので 422 で弾く（何も作っていないのに 201 を返すのを防ぎ、201 は必ず
    「1件以上作成された」を意味するようにする）。

    全件を add したあと、最後に「1回だけ」commit する。
    途中で問題（バッチ内の sku 重複）を見つけたら commit せずに中断するので、
    既に add 済みのものも含めて 1件も確定しない = 全部成功 or 0件（all or nothing）。
    エラー時の巻き戻しは get_db の except（rollback）が担当する。
    """
    seen_skus: set[str] = set()
    created: list[ItemORM] = []
    for payload in payloads:
        # バッチ内で sku が重複していたら、その時点で 400 で中断する。
        # commit 前なので、ここまでに add したものは確定していない。
        if payload.sku in seen_skus:
            raise HTTPException(
                status_code=400,
                detail=f"Duplicate sku in batch: {payload.sku}",
            )
        seen_skus.add(payload.sku)
        item = ItemORM(**payload.model_dump())
        db.add(item)
        created.append(item)

    _commit_or_conflict(db)  # ここに到達したときだけ、全件まとめて確定する
                             # 既存データと sku が衝突していれば 409（全件ロールバック）
    for item in created:
        db.refresh(item)  # DB が採番した id を反映
    return created


@router.put("/{item_id}", response_model=Item)
def upsert_item(item_id: int, payload: ItemCreate, response: Response,
                db: Session = Depends(get_db)) -> ItemORM:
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
    _commit_or_conflict(db)  # 別レコードと sku が衝突していれば 409
    db.refresh(item)
    return item


@router.delete("/{item_id}", status_code=204)
def delete_item(item_id: int, db: Session = Depends(get_db)) -> None:
    """削除。存在しなければ 404 を返す。成功時は本文なし(204)。"""
    item = db.get(ItemORM, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    db.delete(item)
    db.commit()
    return None
