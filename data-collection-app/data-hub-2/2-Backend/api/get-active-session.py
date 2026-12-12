"""
いまの作業の取得 (GET /api/sessions/active):
計測中・入力待ちの作業を返す(なければ null)。画面を開き直したときに、続きから始めるため。
"""

from typing import Optional

from functions import database, session_service


def get_active_session() -> Optional[dict]:
    """いまの作業の取得"""
    with database.connect() as conn:
        return session_service.active_session(conn)
