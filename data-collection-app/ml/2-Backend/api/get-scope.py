"""
学習の対象の取得 (GET /api/scope):
今の学習の対象(全員 / ある1人)と、選べる利用者(dataに入っている人)を返す。
"""

from functions import data_store
from functions.app_state import scope_state


def get_scope() -> dict:
    """学習の対象の取得"""
    return {"user_id": scope_state.user_id, "users": [user["user_id"] for user in data_store.summary()["users"]]}
