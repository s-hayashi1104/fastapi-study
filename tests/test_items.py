"""app/main.py の CRUD API をテストするファイル。

【このファイルの読み方】
- pytest は「test_ で始まる関数」を自動で見つけて実行する（自分で呼ばない）。
- 「@pytest.fixture」を付けた関数は、テストの準備・片付け・部品として pytest が管理する。
- つまり主導権は pytest 側にある（制御の反転 / IoC）。FastAPI の @app.get と同じ発想。

【sku について】
- 各アイテムは sku（商品コード）を持ち、これが業務上の一意キー（DB で UNIQUE）。
- name は表示名で、重複を許す（別メーカーの同名商品などがあり得るため）。
"""

import pytest
from datetime import datetime
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app

# ---- テスト専用データベース --------------------------------------
# 本番用の app.db（ファイル）ではなく、テスト用にインメモリ SQLite を使う。
# StaticPool を指定すると、全セッションが「同じ1つのインメモリ接続」を共有する。
# （インメモリ DB は接続ごとに別物になってしまうため、共有させる必要がある）
test_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)


def _override_get_db():
    """本番の get_db の代わりに、テスト用 DB のセッションを払い出す。

    本番の get_db と同じく、エラー時は rollback してから close する。
    （挙動をそろえておかないと、テストで通っても本番で違う結果になりうる）
    """
    db = TestingSessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# FastAPI の依存性オーバーライド機能で、get_db をテスト用に差し替える。
# これで本番 DB に触れずにテストできる。
app.dependency_overrides[get_db] = _override_get_db


# ---- fixture（前処理・後処理・部品）------------------------------

@pytest.fixture(autouse=True)
def clear_store():
    """各テストの前後で DB を初期化して、テスト間の独立性を保つ。

    - テストをまたいでデータが残ると、前のテストの残骸で次が失敗する。それを防ぐ。
    - autouse=True なので、全テストに自動適用される（各テストで呼ぶ必要なし）。

    【yield の意味】この関数はジェネレーター。pytest が次のように使う:
        1. yield の手前を実行  → create_all（空のテーブルを用意）
        2. yield で一時停止している間に、pytest が test_* 本体を実行
        3. yield の後ろを実行  → drop_all（テーブルごと破棄して後片付け）
      これが「テストの数だけ」繰り返される。
    """
    Base.metadata.create_all(bind=test_engine)   # ① テスト前：テーブルを作る
    yield                                        # ② ここで pytest が test_* を実行する
    Base.metadata.drop_all(bind=test_engine)     # ③ テスト後：テーブルを破棄


@pytest.fixture
def client():
    """HTTP リクエストを送るためのテスト用クライアント。

    テスト関数が引数に「client」と書くと、pytest が名前で見つけて
    この戻り値（TestClient）を自動で渡してくれる（依存性注入）。
    実サーバーを起動しなくても app に直接リクエストを送れる。
    """
    return TestClient(app)


# ---- 基本の CRUD -------------------------------------------------

def test_list_is_empty_initially(client):
    # clear_store で毎回空にしているので、一覧は必ず空の配列で始まる。
    res = client.get("/items")
    assert res.status_code == 200
    assert res.json() == []


def test_create_returns_201_with_id(client):
    # POST /items は新規作成。成功すると 201 と、サーバーが採番した id 付きの Item が返る。
    res = client.post("/items", json={"sku": "BOOK-001", "name": "本", "price": 1200})
    assert res.status_code == 201
    body = res.json()
    # created_at/updated_at は動的値なので、存在を確認してから比較対象から外す。
    assert "created_at" in body and "updated_at" in body
    del body["created_at"], body["updated_at"]
    # is_offer は送っていないが、既定値 False が入る。price は float に変換され 1200.0 になる。
    assert body == {
        "id": 1, "sku": "BOOK-001", "name": "本", "price": 1200.0, "is_offer": False,
    }


def test_get_existing_item(client):
    # まず1件作ってから取得する。作成で id=1 が振られる前提。
    client.post("/items", json={"sku": "BOOK-001", "name": "本", "price": 1200})
    res = client.get("/items/1")
    assert res.status_code == 200
    assert res.json()["name"] == "本"


def test_get_missing_item_returns_404(client):
    # 存在しない id を取得。main.py が HTTPException(404) を投げるパターン。
    # （ルート自体は存在するが「データが無い」ケース。自分で書いた 404）
    res = client.get("/items/999")
    assert res.status_code == 404
    assert res.json()["detail"] == "Item not found"


def test_delete_then_missing(client):
    # 作成 → 削除(204) → もう取れない(404) という一連の流れを確認。
    client.post("/items", json={"sku": "BOOK-001", "name": "本", "price": 1200})
    assert client.delete("/items/1").status_code == 204   # 204 = 成功したが本文なし
    assert client.get("/items/1").status_code == 404


def test_delete_missing_returns_404(client):
    # 無いものを削除しようとすると 404。
    assert client.delete("/items/999").status_code == 404


# ---- PUT の upsert 挙動 ------------------------------------------
# PUT /items/{id} は「あれば更新・なければ作成」= upsert として振る舞う。

def test_put_creates_new_returns_201(client):
    # 存在しない id=5 に PUT → 新規作成扱いで 201。
    res = client.put("/items/5", json={"sku": "PEN-001", "name": "ペン", "price": 100})
    assert res.status_code == 201
    body = res.json()
    assert "created_at" in body and "updated_at" in body
    del body["created_at"], body["updated_at"]
    assert body == {
        "id": 5, "sku": "PEN-001", "name": "ペン", "price": 100.0, "is_offer": False,
    }


def test_put_updates_existing_returns_200(client):
    # 1回目の PUT で作成、2回目の PUT で同じ id を上書き更新 → 200。
    client.put("/items/5", json={"sku": "PEN-001", "name": "ペン", "price": 100})
    res = client.put(
        "/items/5",
        json={"sku": "PEN-001", "name": "高級ペン", "price": 500, "is_offer": True},
    )
    assert res.status_code == 200
    assert res.json()["name"] == "高級ペン"
    assert res.json()["is_offer"] is True
    # 上書きなので件数は増えず 1 件のまま（重複作成されないことの確認）。
    assert len(client.get("/items").json()) == 1


# ---- リグレッション: POST が PUT 作成分と衝突しないこと -----------
# リグレッションテスト = 「一度直したバグが再発しないか」を守るためのテスト。

def test_post_does_not_collide_with_put_created_id(client):
    # PUT で id=1 を先に作っておく。
    client.put("/items/1", json={"sku": "SKU-PUT", "name": "PUTで作った本", "price": 999})
    # その後 POST しても、既存の id=1 を上書きせず別の id が振られるべき。
    res = client.post("/items", json={"sku": "SKU-POST", "name": "POSTした鉛筆", "price": 50})
    assert res.status_code == 201
    assert res.json()["id"] == 2          # id=1 と衝突せず 2 が振られる
    items_list = client.get("/items").json()
    assert len(items_list) == 2           # 2 件とも残っている


def test_post_after_delete_does_not_reuse_conflicting_id(client):
    # 連続作成で id=1, 2 が振られることを確認。
    a = client.post("/items", json={"sku": "A", "name": "A", "price": 1}).json()
    b = client.post("/items", json={"sku": "B", "name": "B", "price": 2}).json()
    assert [a["id"], b["id"]] == [1, 2]
    client.delete(f"/items/{a['id']}")    # id=1 を削除（残るのは id=2）
    # 次の POST は「残っている最大 id + 1」= 3 になり、既存の 2 と衝突しない。
    d = client.post("/items", json={"sku": "D", "name": "D", "price": 4}).json()
    assert d["id"] == 3


# ---- バリデーション ----------------------------------------------

def test_create_with_invalid_body_returns_422(client):
    # price に数値化できない文字列を送ると、Pydantic が入力を弾いて 422 を返す。
    # （関数の中に入る前に FastAPI が自動でチェックする自動バリデーション）
    res = client.post("/items", json={"sku": "X", "name": "本", "price": "high"})
    assert res.status_code == 422


def test_create_missing_sku_returns_422(client):
    # sku は必須。省略すると Pydantic が弾いて 422。
    res = client.post("/items", json={"name": "本", "price": 100})
    assert res.status_code == 422


def test_create_with_unknown_field_returns_422(client):
    # extra="forbid" により、スキーマに無いフィールドは 422 で弾かれる。
    # 例: is_offer のタイプミス（is_ofer）。既定挙動だと黙殺されて気づけない。
    res = client.post(
        "/items",
        json={"sku": "X", "name": "本", "price": 100, "is_ofer": True},
    )
    assert res.status_code == 422


def test_batch_with_unknown_field_returns_422(client):
    # バッチの各要素も同じ ItemCreate なので、未知フィールドは 422 で弾かれる。
    res = client.post("/items/batch", json=[
        {"sku": "A", "name": "A", "price": 1, "color": "red"},  # color は未定義
    ])
    assert res.status_code == 422


# ---- フィールド制約（Field によるバリデーション）-----------------

def test_create_with_zero_price_returns_422(client):
    # price は gt=0（0より大きい）制約。0 は許されない。
    res = client.post("/items", json={"sku": "X", "name": "本", "price": 0})
    assert res.status_code == 422


def test_create_with_negative_price_returns_422(client):
    # マイナス価格も弾かれる。
    res = client.post("/items", json={"sku": "X", "name": "本", "price": -100})
    assert res.status_code == 422


def test_create_with_empty_name_returns_422(client):
    # name は min_length=1。空文字は許されない。
    res = client.post("/items", json={"sku": "X", "name": "", "price": 100})
    assert res.status_code == 422


def test_put_also_validates(client):
    # PUT の入力も同じ ItemCreate なので、同様に制約が効く。
    res = client.put("/items/1", json={"sku": "X", "name": "本", "price": -5})
    assert res.status_code == 422


# ---- トランザクション（バッチ作成の原子性）-----------------------
# POST /items/batch は複数件を「1トランザクション」で作成する。
# 全部成功して確定するか、1件も残らないか（all or nothing）を確認する。

def test_batch_empty_returns_422(client):
    # 空バッチ [] は「作るものが無い」ので 422 で弾く（Body(min_length=1)）。
    # 何も作っていないのに 201 を返さないための制約。
    res = client.post("/items/batch", json=[])
    assert res.status_code == 422


def test_batch_creates_all_items(client):
    # 正常系: sku が重複しなければ全件まとめて作成され、201 が返る。
    res = client.post("/items/batch", json=[
        {"sku": "A", "name": "A", "price": 1},
        {"sku": "B", "name": "B", "price": 2},
        {"sku": "C", "name": "C", "price": 3},
    ])
    assert res.status_code == 201
    assert len(res.json()) == 3
    # DB にも 3 件そろって保存されている。
    assert len(client.get("/items").json()) == 3


def test_batch_with_duplicate_sku_rolls_back_everything(client):
    # 異常系: バッチ内に sku 重複があると 400 で中断する。
    # 重複は 3件目。1・2件目は add 済みだが commit していないので確定しない。
    res = client.post("/items/batch", json=[
        {"sku": "A", "name": "A", "price": 1},
        {"sku": "B", "name": "B", "price": 2},
        {"sku": "A", "name": "別のA", "price": 3},   # ← sku=A が重複 → 400 で中断
    ])
    assert res.status_code == 400
    assert "Duplicate sku" in res.json()["detail"]
    # ★原子性の確認: 途中まで add したはずの A・B も含めて、1件も残っていない。
    assert client.get("/items").json() == []


def test_batch_failure_does_not_affect_existing_data(client):
    # 事前に1件だけ正規ルートで作っておく（これは確定済み）。
    client.post("/items", json={"sku": "KEEP", "name": "既存", "price": 100})
    assert len(client.get("/items").json()) == 1

    # 失敗するバッチを投げても、既存の確定済みデータには影響しない。
    res = client.post("/items/batch", json=[
        {"sku": "X", "name": "X1", "price": 1},
        {"sku": "X", "name": "X2", "price": 2},   # sku 重複 → 400
    ])
    assert res.status_code == 400
    # 既存の1件はそのまま、バッチ分（X）は1件も入っていない。
    remaining = client.get("/items").json()
    assert len(remaining) == 1
    assert remaining[0]["name"] == "既存"


# ---- 一意制約（sku の重複）-------------------------------------
# sku には DB レベルの UNIQUE 制約がある。name にはない。
# - 同一バッチ内の sku 重複 → コミット前にアプリが検知して 400
# - 既存データとの sku 重複 → コミット時に DB が弾き、409 Conflict に変換される

def test_create_duplicate_sku_returns_409(client):
    # 1件目は成功。
    assert client.post(
        "/items", json={"sku": "DUP", "name": "本", "price": 1200},
    ).status_code == 201
    # 同じ sku を再度作成 → DB の UNIQUE 制約に違反 → 409（name が違っても sku が同じなら弾く）。
    res = client.post("/items", json={"sku": "DUP", "name": "別の本", "price": 300})
    assert res.status_code == 409
    assert res.json()["detail"] == "Item sku already exists"
    # 重複作成は失敗しているので、件数は 1 件のまま。
    assert len(client.get("/items").json()) == 1


def test_create_allows_duplicate_name(client):
    # name は一意ではないので、同じ name でも sku が違えば両方作成できる。
    assert client.post(
        "/items", json={"sku": "PEN-A", "name": "ペン", "price": 100},
    ).status_code == 201
    res = client.post("/items", json={"sku": "PEN-B", "name": "ペン", "price": 120})
    assert res.status_code == 201
    # 同名だが別 sku の 2 件が共存する。
    assert len(client.get("/items").json()) == 2


def test_batch_conflict_with_existing_sku_returns_409(client):
    # 事前に sku="KEEP" を1件作っておく（確定済み）。
    client.post("/items", json={"sku": "KEEP", "name": "既存", "price": 100})
    # バッチ内に重複は無いが、"KEEP" が既にDBにあるためコミット時に衝突 → 409。
    res = client.post("/items/batch", json=[
        {"sku": "NEW", "name": "新規", "price": 1},
        {"sku": "KEEP", "name": "重複", "price": 2},   # ← DB の既存レコードと衝突
    ])
    assert res.status_code == 409
    assert res.json()["detail"] == "Item sku already exists"
    # 原子性: バッチは全件ロールバックされ、事前の "KEEP" 1件だけが残る。
    remaining = client.get("/items").json()
    assert len(remaining) == 1
    assert remaining[0]["sku"] == "KEEP"


def test_put_rename_to_existing_sku_returns_409(client):
    # sku=A(id=1), sku=B(id=2) を作成。
    client.post("/items", json={"sku": "A", "name": "A", "price": 1})
    client.post("/items", json={"sku": "B", "name": "B", "price": 2})
    # id=2 の sku を A に変更しようとすると、id=1 と sku が衝突 → 409。
    res = client.put("/items/2", json={"sku": "A", "name": "B", "price": 2})
    assert res.status_code == 409
    assert res.json()["detail"] == "Item sku already exists"
    # id=2 の sku は変わっていない（更新はロールバックされた）。
    assert client.get("/items/2").json()["sku"] == "B"


# ---- 追加: 未カバーだったエンドポイント / 分岐 / 境界 --------------

def test_root_returns_greeting(client):
    # ルートエンドポイント（/）の疎通確認。ここまで未テストだった。
    res = client.get("/")
    assert res.status_code == 200
    assert res.json() == {"message": "Hello FastAPI"}


def test_create_with_is_offer_true_is_stored(client):
    # is_offer=True を明示的に送ると保存・返却される（既定 False を上書きできる確認）。
    res = client.post(
        "/items",
        json={"sku": "OFF-1", "name": "セール品", "price": 500, "is_offer": True},
    )
    assert res.status_code == 201
    assert res.json()["is_offer"] is True
    assert client.get("/items/1").json()["is_offer"] is True


def test_put_create_branch_conflicting_sku_returns_409(client):
    # upsert の「新規作成側」(item is None) で sku が既存と衝突するケース。
    # test_put_rename_to_existing_sku は「更新側(else)」なので、こちらは別分岐の検証。
    client.post("/items", json={"sku": "A", "name": "A", "price": 1})  # id=1
    # 存在しない id=99 に PUT → 新規作成を試みるが sku=A が既存と衝突 → 409。
    res = client.put("/items/99", json={"sku": "A", "name": "別物", "price": 2})
    assert res.status_code == 409
    assert res.json()["detail"] == "Item sku already exists"
    # 衝突したので id=99 は作られていない（ロールバック）。
    assert client.get("/items/99").status_code == 404
    assert len(client.get("/items").json()) == 1


def test_put_update_change_sku_to_new_value_returns_200(client):
    # 一意フィールドである sku を、衝突しない新しい値へ正当に変更できること。
    # （409 を出しすぎて正当な更新まで塞いでいないことを守る正常系テスト）
    client.post("/items", json={"sku": "OLD", "name": "n", "price": 1})  # id=1
    res = client.put("/items/1", json={"sku": "NEW", "name": "n", "price": 1})
    assert res.status_code == 200
    assert res.json()["sku"] == "NEW"
    assert client.get("/items/1").json()["sku"] == "NEW"


def test_create_with_empty_sku_returns_422(client):
    # sku は min_length=1。空文字は許されない。
    res = client.post("/items", json={"sku": "", "name": "本", "price": 100})
    assert res.status_code == 422


def test_create_with_too_long_sku_returns_422(client):
    # sku は max_length=50。51 文字は許されない。
    res = client.post("/items", json={"sku": "x" * 51, "name": "本", "price": 100})
    assert res.status_code == 422


def test_create_with_too_long_name_returns_422(client):
    # name は max_length=100。101 文字は許されない。
    res = client.post(
        "/items", json={"sku": "LONGNAME", "name": "n" * 101, "price": 100},
    )
    assert res.status_code == 422


# ---- タイムスタンプ（created_at / updated_at）---------------------
# サーバ側で自動設定される。created_at は作成時のみ、updated_at は更新のたびに変わる。

def test_create_sets_timestamps(client):
    # 作成時に created_at / updated_at が自動設定され、レスポンスに含まれる。
    body = client.post("/items", json={"sku": "T1", "name": "n", "price": 1}).json()
    assert "created_at" in body and "updated_at" in body
    # ISO 形式の文字列としてパースできる（不正な形式なら例外になる）。
    datetime.fromisoformat(body["created_at"])
    datetime.fromisoformat(body["updated_at"])


def test_update_advances_updated_at_but_not_created_at(client):
    # 作成 → 更新で、updated_at は進み、created_at は変わらない。
    created = client.post("/items", json={"sku": "T2", "name": "n", "price": 1}).json()
    updated = client.put(
        "/items/1", json={"sku": "T2", "name": "n2", "price": 2},
    ).json()
    c0 = datetime.fromisoformat(created["created_at"])
    u0 = datetime.fromisoformat(created["updated_at"])
    c1 = datetime.fromisoformat(updated["created_at"])
    u1 = datetime.fromisoformat(updated["updated_at"])
    assert c1 == c0            # created_at は不変
    assert u1 > u0             # updated_at は前進（_utcnow のマイクロ秒精度で確実に変わる）


def test_timestamps_not_accepted_from_client(client):
    # created_at/updated_at はサーバ管理。ItemCreate は extra="forbid" なので、
    # クライアントが送ると「未知フィールド」として 422 で弾かれる。
    res = client.post("/items", json={
        "sku": "T3", "name": "n", "price": 1,
        "created_at": "2000-01-01T00:00:00",
    })
    assert res.status_code == 422