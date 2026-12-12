"""
答えの記録 (POST /api/sessions/{session_id}/answers):
作業終わりのあと、終了後アンケートの答えを記録する(種類ごとに検査し、開始前アンケートの答えと合わせて、1つの記録にする)。
"""

from functions import database, session_service
from functions.schemas import AnswerIn


def post_answer(session_id: int, body: AnswerIn) -> dict:
    """答えの記録"""
    with database.connect() as conn:
        return session_service.record_answer(conn, session_id, body.values)
