"""
作業と答えの取り込み (POST /api/ingest/session):
アンケート側のサーバから送られた、作業と、開始・休憩・終了の答えを、dataに保存する。
"""

from functions import data_store
from functions.schemas import IngestSessionRequest


def post_ingest_session(request: IngestSessionRequest) -> dict:
    """作業と答えを保存する(同じ作業を何度送っても、答えは重ならない)"""
    session = request.model_dump()
    session["user_id"] = request.user_id.strip().lower()
    return data_store.save_session(session)
