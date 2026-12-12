"""
計測の準備の取得 (GET /api/sessions/{session_id}/calibration):
ノイズ設定(静止・30秒のタイピング)の段階を返す。画面が1秒ごとに読む。
"""

from functions import database, session_service


def get_calibration(session_id: int) -> dict:
    """計測の準備の段階の取得"""
    with database.connect() as conn:
        return session_service.calibration(conn, session_id)
