"""
作業のスタート (POST /api/sessions):
利用者とフォームを選んで(開始前アンケートの答えと一緒に)スタートし、collect-2 の計測を始める(作業は、同時に1つだけ)。
"""

from functions import database, session_service
from functions.schemas import SessionIn


def post_session(body: SessionIn) -> dict:
    """作業のスタート"""
    with database.connect() as conn:
        return session_service.start_session(conn, body.form_id, body.user_id, body.before_values, body.environment_id)
