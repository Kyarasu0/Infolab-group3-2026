"""
利用者の編集 (PUT /api/users/{user_id}):
表示名・メモ・参加中かを直す(送った項目だけ書き換える。参加を終えた人は、active を false にする)。
"""

from functions import database, user_service
from functions.schemas import UserEdit


def put_user(user_id: str, body: UserEdit) -> dict:
    """利用者の編集"""
    with database.connect() as conn:
        return user_service.update_user(conn, user_id, body.display_name, body.note, body.active)
