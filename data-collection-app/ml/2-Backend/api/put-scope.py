"""
学習の対象の切り替え (PUT /api/scope):
全員(全体学習)か、ある1人(個人学習)かを選ぶ。実行中は切り替えられない(409)。知らない利用者は422。
"""

from fastapi import HTTPException

from functions import data_store
from functions.app_state import job_tracker, scope_state
from functions.schemas import ScopeRequest


def put_scope(request: ScopeRequest) -> dict:
    """学習の対象の切り替え"""
    # 1. 処理の最中は切り替えない
    if job_tracker.is_running():
        raise HTTPException(409, "学習などの実行中は、対象を変えられません")

    # 2. dataに入っていない利用者は断る
    users = [user["user_id"] for user in data_store.summary()["users"]]
    if request.user_id and request.user_id not in users:
        raise HTTPException(422, f"dataに無い利用者です: {request.user_id}")
    scope_state.change(request.user_id)
    return {"user_id": scope_state.user_id}
