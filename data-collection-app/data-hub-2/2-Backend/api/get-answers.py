"""
フォームの記録の取得 (GET /api/forms/{form_id}/answers):
作業の時刻と、各項目の答えを、新しい順に返す(limit で件数を指定。既定20、最大10000)。
"""

from functions import database, session_service


def get_answers(form_id: int, limit: int = 20) -> list:
    """フォームの記録の取得"""
    with database.connect() as conn:
        return session_service.list_records(conn, form_id, limit)
