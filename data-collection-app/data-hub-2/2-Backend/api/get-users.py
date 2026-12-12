"""
利用者の一覧の取得 (GET /api/users):
登録された利用者を、利用者IDの順に返す(記録の件数つき)。
"""

from functions import database, user_service


def get_users() -> list:
    """利用者の一覧の取得"""
    with database.connect() as conn:
        return user_service.list_users(conn)
