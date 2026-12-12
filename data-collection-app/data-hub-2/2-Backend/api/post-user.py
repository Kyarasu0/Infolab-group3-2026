"""
利用者の登録 (POST /api/users):
利用者ID(計測データのフォルダ名になる)と表示名で、利用者を登録する。
"""

from functions import database, user_service
from functions.schemas import UserIn


def post_user(body: UserIn) -> dict:
    """利用者の登録"""
    with database.connect() as conn:
        return user_service.create_user(conn, body.user_id, body.display_name, body.note, body.active)
