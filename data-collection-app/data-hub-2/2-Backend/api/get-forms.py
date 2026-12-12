"""
フォームの一覧の取得 (GET /api/forms):
フォームを、作った順に返す(入れた特徴量を、順に含む)。
"""

from functions import database, form_service


def get_forms() -> list:
    """フォームの一覧の取得"""
    with database.connect() as conn:
        return form_service.list_forms(conn)
