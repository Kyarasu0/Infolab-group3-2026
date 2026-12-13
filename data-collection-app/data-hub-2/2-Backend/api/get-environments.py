"""
環境の一覧の取得 (GET /api/environments):
登録された環境を、登録した順に返す。
"""

from functions import database, environment_service


def get_environments() -> list:
    """環境の一覧の取得"""
    with database.connect() as conn:
        return environment_service.list_environments(conn)
