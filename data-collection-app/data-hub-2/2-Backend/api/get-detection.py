"""
記録の打鍵の検出数の取得 (GET /api/sessions/{session_id}/detection):
答え(寿司打などの打鍵数)と、計測が検出した打鍵数(残した数・弾いた数・弾いた理由ごとの数)を返す。
"""

from functions import database, detection_service


def get_detection(session_id: int) -> dict:
    """記録の打鍵の検出数の取得"""
    with database.connect() as conn:
        return detection_service.get_detection(conn, session_id)
