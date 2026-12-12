"""
作業終わり (POST /api/sessions/{session_id}/end):
計測を止める。終了後アンケートがあれば入力待ち(answering)に、なければ、記録して終わり(done)にする。
"""

from functions import database, session_service


def post_session_end(session_id: int) -> dict:
    """作業終わり"""
    with database.connect() as conn:
        return session_service.end_session(conn, session_id)
