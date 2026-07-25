"""データベース接続まわりの設定。

- engine: DB への接続そのもの（どの DB にどう繋ぐか）
- SessionLocal: DB とやり取りする「セッション」を作る工場
- Base: ORM モデル（テーブル定義クラス）の基底クラス
- get_db: リクエストごとにセッションを1つ用意し、終わったら閉じる依存関数
"""

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

# sqlite:///./app.db → カレントディレクトリに app.db というファイルを作る。
DATABASE_URL = "sqlite:///./app.db"

# check_same_thread=False は SQLite 特有の設定。
# デフォルトの SQLite は「作成したスレッド以外からの接続」を禁止するが、
# FastAPI は複数スレッドで動くため、これを無効化して同じ接続を使えるようにする。
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)

# セッション工場。autocommit/autoflush は明示的に False にして、
# コミットのタイミングを自分で制御する（意図しない書き込みを防ぐ）。
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# 全 ORM モデルはこの Base を継承する。
Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """リクエスト1件につき DB セッションを1つ払い出す依存関数。

    FastAPI の Depends から呼ばれる。yield でセッションを渡し、
    リクエスト処理でエラーが起きたら rollback で変更を巻き戻し、
    成否に関わらず finally で必ず閉じる（接続リーク防止）。

    【トランザクションの考え方】
    - エンドポイントが最後まで成功して commit すれば、その内容が確定する。
    - 途中で例外が起きて commit に到達しなかった場合、except で rollback して
      「中途半端に add/update したもの」をセッションから破棄する。
      これにより「1リクエスト＝全部成功 or 何も残さない（原子性）」を担保する。
    """
    db = SessionLocal()
    try:
        yield db
    except Exception:
        # 処理中に例外が発生 -> まだ commit していない変更を全て巻き戻す。
        db.rollback()
        raise  # 例外は握りつぶさず呼び出し元（FastAPI）に伝える
    finally:
        db.close()
