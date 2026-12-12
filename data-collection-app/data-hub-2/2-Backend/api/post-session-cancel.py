"""
作業の中止 (POST /api/sessions/{session_id}/cancel):
計測を止めて、記録しない。
"""

from functions import database, session_service


def post_session_cancel(session_id: int) -> dict:
    """作業の中止"""
    with database.connect() as conn:
        return session_service.cancel_session(conn, session_id)
