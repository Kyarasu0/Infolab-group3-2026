"""バックエンドの設定(環境変数で上書きできる)"""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# 学習済みモデルと結果の保存先
ARTIFACTS_DIR = Path(os.environ.get("ML_ARTIFACTS_DIR", PROJECT_ROOT / "artifacts"))

# 学習用データ(npz: normal_x, labeled_x, labels)
TRAINING_DATA_PATH = Path(
    os.environ.get("ML_TRAINING_DATA", PROJECT_ROOT / "data" / "training_data.npz")
)

# シナリオの「データセット」で指定できる、.db を置く場所(ml/data/)
DATA_DIR = Path(os.environ.get("ML_DATA_DIR", PROJECT_ROOT / "data"))

# 取り込んだデータ(窓・作業・答え)を入れる SQLite のファイル
DATA_DB_PATH = Path(os.environ.get("ML_DATA_DB", PROJECT_ROOT / "data" / "ml.db"))

# 個人用か全体用か(同じ ml を、個人用でも全体用でも使う)と、個人用で対象にする利用者(省略すると、入っている全員)
ROLE = os.environ.get("ML_ROLE", "personal")
USER_ID = os.environ.get("ML_USER_ID") or None

# 作業終了を見て学習を始める処理(オーケストレーター)を、サーバ起動時に動かすか。見に行く間隔(秒)
ORCHESTRATOR_ENABLED = os.environ.get("ML_ORCHESTRATOR", "1") == "1"
ORCHESTRATOR_INTERVAL_SEC = float(os.environ.get("ML_ORCHESTRATOR_INTERVAL_SEC", 10))

# 個人用が、作業終了のデータを送る先(全体用MLのURL。例: http://サーバーのIP:8002 や Tailscale の名前)。省略すると送らない
GLOBAL_URL = (os.environ.get("ML_GLOBAL_URL") or "").rstrip("/") or None
FORWARD_INTERVAL_SEC = float(os.environ.get("ML_FORWARD_INTERVAL_SEC", 30))

# 起動時のモード("train" か "predict")と、予測で使う既定のシナリオ
INITIAL_MODE = os.environ.get("ML_MODE", "train")
DEFAULT_SCENARIO = os.environ.get("ML_DEFAULT_SCENARIO", "01-decoded-to-svm")

# フロントエンドの開発サーバーなど、アクセスを許可する送信元
ALLOWED_ORIGINS = os.environ.get("ML_ALLOWED_ORIGINS", "http://localhost:5173").split(",")
