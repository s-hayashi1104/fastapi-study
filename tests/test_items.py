"""app/main.py の CRUD API をテストするファイル。

【このファイルの読み方】
- pytest は「test_ で始まる関数」を自動で見つけて実行する（自分で呼ばない）。
- 「@pytest.fixture」を付けた関数は、テストの準備・片付け・部品として pytest が管理する。
- つまり主導権は pytest 側にある（制御の反転 / IoC）。FastAPI の @app.get と同じ発想。
"""

import pytest
from fastapi.testclient import TestClient

# app 本体と、データストアである items 辞書を import する。
# items は main.py のモジュールレベルで定義されたグローバル変数（同じ辞書オブジェクトを共有する）。
from app.main import app, items


# ---- fixture（前処理・後処理・部品）------------------------------

@pytest.fixture(autouse=True)
def clear_store():
    """各テストの前後でデータストアを空にして、テスト間の独立性を保つ。

    - items はグローバル変数なので、放っておくとテストをまたいで中身が残り、
      前のテストの残骸で次のテストが失敗してしまう。それを防ぐのが目的。
    - autouse=True なので、全テストに自動適用される（各テストで呼ぶ必要なし）。

    【yield の意味】この関数はジェネレーター。pytest が次のように使う:
        1. yield の手前を実行  → items.clear()（テスト前の準備）
        2. yield で一時停止している間に、pytest が test_* 本体を実行
        3. yield の後ろを実行  → items.clear()（テスト後の片付け）
      これが「テストの数だけ」繰り返される。
    """
    # items = {} ではなく items.clear() を使う点が重要。
    # main.py と同じ辞書オブジェクトの「中身」を空にしたいから（変数の付け替えではない）。
    items.clear()   # ① テスト前：まっさらにする
    yield           # ② ここで pytest が test_* を実行する（中断点）
    items.clear()   # ③ テスト後：後片付け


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
    res = client.post("/items", json={"name": "本", "price": 1200})
    assert res.status_code == 201
    # is_offer は送っていないが、既定値 False が入る。price は float に変換され 1200.0 になる。
    assert res.json() == {"id": 1, "name": "本", "price": 1200.0, "is_offer": False}


def test_get_existing_item(client):
    # まず1件作ってから取得する。作成で id=1 が振られる前提。
    client.post("/items", json={"name": "本", "price": 1200})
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
    client.post("/items", json={"name": "本", "price": 1200})
    assert client.delete("/items/1").status_code == 204   # 204 = 成功したが本文なし
    assert client.get("/items/1").status_code == 404


def test_delete_missing_returns_404(client):
    # 無いものを削除しようとすると 404。
    assert client.delete("/items/999").status_code == 404


# ---- PUT の upsert 挙動 ------------------------------------------
# PUT /items/{id} は「あれば更新・なければ作成」= upsert として振る舞う。

def test_put_creates_new_returns_201(client):
    # 存在しない id=5 に PUT → 新規作成扱いで 201。
    res = client.put("/items/5", json={"name": "ペン", "price": 100})
    assert res.status_code == 201
    assert res.json() == {"id": 5, "name": "ペン", "price": 100.0, "is_offer": False}


def test_put_updates_existing_returns_200(client):
    # 1回目の PUT で作成、2回目の PUT で同じ id を上書き更新 → 200。
    client.put("/items/5", json={"name": "ペン", "price": 100})
    res = client.put("/items/5", json={"name": "高級ペン", "price": 500, "is_offer": True})
    assert res.status_code == 200
    assert res.json()["name"] == "高級ペン"
    assert res.json()["is_offer"] is True
    # 上書きなので件数は増えず 1 件のまま（重複作成されないことの確認）。
    assert len(client.get("/items").json()) == 1


# ---- リグレッション: POST が PUT 作成分と衝突しないこと -----------
# リグレッションテスト = 「一度直したバグが再発しないか」を守るためのテスト。

def test_post_does_not_collide_with_put_created_id(client):
    # PUT で id=1 を先に作っておく。
    client.put("/items/1", json={"name": "PUTで作った本", "price": 999})
    # その後 POST しても、既存の id=1 を上書きせず別の id が振られるべき。
    res = client.post("/items", json={"name": "POSTした鉛筆", "price": 50})
    assert res.status_code == 201
    assert res.json()["id"] == 2          # id=1 と衝突せず 2 が振られる
    items_list = client.get("/items").json()
    assert len(items_list) == 2           # 2 件とも残っている


def test_post_after_delete_does_not_reuse_conflicting_id(client):
    # 連続作成で id=1, 2 が振られることを確認。
    a = client.post("/items", json={"name": "A", "price": 1}).json()
    b = client.post("/items", json={"name": "B", "price": 2}).json()
    assert [a["id"], b["id"]] == [1, 2]
    client.delete(f"/items/{a['id']}")    # id=1 を削除（残るのは id=2）
    # 次の POST は「残っている最大 id + 1」= 3 になり、既存の 2 と衝突しない。
    d = client.post("/items", json={"name": "D", "price": 4}).json()
    assert d["id"] == 3


# ---- バリデーション ----------------------------------------------

def test_create_with_invalid_body_returns_422(client):
    # price に数値化できない文字列を送ると、Pydantic が入力を弾いて 422 を返す。
    # （関数の中に入る前に FastAPI が自動でチェックする自動バリデーション）
    res = client.post("/items", json={"name": "本", "price": "high"})
    assert res.status_code == 422


# ---- フィールド制約（Field によるバリデーション）-----------------

def test_create_with_zero_price_returns_422(client):
    # price は gt=0（0より大きい）制約。0 は許されない。
    res = client.post("/items", json={"name": "本", "price": 0})
    assert res.status_code == 422


def test_create_with_negative_price_returns_422(client):
    # マイナス価格も弾かれる。
    res = client.post("/items", json={"name": "本", "price": -100})
    assert res.status_code == 422


def test_create_with_empty_name_returns_422(client):
    # name は min_length=1。空文字は許されない。
    res = client.post("/items", json={"name": "", "price": 100})
    assert res.status_code == 422


def test_put_also_validates(client):
    # PUT の入力も同じ ItemCreate なので、同様に制約が効く。
    res = client.put("/items/1", json={"name": "本", "price": -5})
    assert res.status_code == 422
