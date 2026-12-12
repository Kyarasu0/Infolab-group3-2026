"""
計測の準備のやり直し (POST /api/sessions/{session_id}/recalibrate):
計測を止めて、始め直す(打鍵が少なかったときなど)。
"""

from functions import database, session_service


def post_recalibration(session_id: int) -> dict:
    """計測の準備のやり直し"""
    with database.connect() as conn:
        return session_service.recalibrate(conn, session_id)
