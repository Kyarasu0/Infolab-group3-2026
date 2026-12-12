"""3-Shared/ のJSON(API一覧・特徴量の種類)を読み込む"""
import json

from functions.backend_settings import PROJECT_ROOT

SHARED_DIR = PROJECT_ROOT / "3-Shared"


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_api_list() -> list:
    # 1. API一覧を、ファイルに書いた順に返す
    return _load(SHARED_DIR / "api-list.json")["apis"]


def load_feature_kinds() -> list:
    return _load(SHARED_DIR / "concept" / "feature-kinds.json")


def feature_kind_names() -> list:
    return [kind["name"] for kind in load_feature_kinds()]
