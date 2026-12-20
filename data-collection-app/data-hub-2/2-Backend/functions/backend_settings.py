"""バックエンドの設定(場所と環境変数)。ほかのファイルは、ここだけから読む"""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]                 # data-hub-2/
# 共有するフォームの定義(JSON)の置き場。git で管理して、pull すれば、他の人も取り込める
SHARED_FORMS_DIR = Path(os.environ.get("DATA_HUB2_SHARED_FORMS", PROJECT_ROOT / "forms"))
DB_PATH = Path(os.environ.get("DATA_HUB2_DB", PROJECT_ROOT / "data" / "data-hub-2.db"))
ALLOWED_ORIGINS = os.environ.get("DATA_HUB2_ORIGINS", "http://localhost:5180,http://127.0.0.1:5180").split(",")

# 計測(collect-2: 窓を重ねて、つなぎ目なく測る版)。センサのない PC では、COLLECT_AUTOSTART を 1 にしない(計測を動かさず、フォームの動作だけ試せる)
COLLECT_DIR = Path(os.environ.get("COLLECT_DIR", PROJECT_ROOT.parent / "collect-2"))
# data-hub が使う collect(窓を重ねない版)。センサは同時に1つのプログラムしか読めないので、動いていたら、計測を始めない
COLLECT1_DIR = Path(os.environ.get("COLLECT1_DIR", PROJECT_ROOT.parent / "collect"))
# フォームごとの保存先の置き場(この中に、フォームごとのフォルダができる。計測のデータと、答えを置く)
ML_DATA_DIR = Path(os.environ.get("DATA_HUB2_ML_DATA", PROJECT_ROOT.parent / "ml" / "data"))
# センシングアプリの場所。センサは同時に1つのプログラムしか読めないので、計測の前に止める
SENSING_DIR = Path(os.environ.get("SENSING_DIR", PROJECT_ROOT.parents[1] / "sensing_application"))


def collect_enabled() -> bool:
    return os.getenv("COLLECT_AUTOSTART", "0") == "1"


# 使うセンサ(collect.py の --sensor)。センサはラズパイにつながっているので、ラズパイごとに起動時に決める(COLLECT_SENSOR=adxl355)
SENSORS = ("adxl345", "adxl355")


def collect_sensor() -> str:
    """COLLECT_SENSOR の値(小文字にそろえる)。省略すると adxl345(collect.py の既定と同じ)"""
    return os.getenv("COLLECT_SENSOR", "adxl345").strip().lower() or "adxl345"


# 計測のファイルを、全体用MLへ送る(個人用と同じ ML_GLOBAL_URL を使う。省略すると、送らない)
UPLOAD_URL = (os.environ.get("ML_GLOBAL_URL") or "").rstrip("/") or None
UPLOAD_INTERVAL_SEC = float(os.environ.get("DATA_HUB2_UPLOAD_INTERVAL_SEC", 60))
UPLOAD_SETTLE_SEC = float(os.environ.get("DATA_HUB2_UPLOAD_SETTLE_SEC", 30))     # 最後に書き換えてから、これだけ経ったファイルだけ送る(collect-2 が書いている途中のものを送らない)


def upload_state_path() -> Path:
    """どのファイルを、どの大きさ・時刻で送ったかの記録(データベースと同じフォルダ)"""
    return DB_PATH.with_name("upload-state.json")
