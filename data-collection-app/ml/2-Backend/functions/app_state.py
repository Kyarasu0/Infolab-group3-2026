"""アプリ全体で1つだけ持つ状態(モード・実行中の処理)と、処理を始める関数"""
from fastapi import HTTPException

from functions.backend_settings import DEFAULT_SCENARIO, INITIAL_MODE
from functions.job_tracker import JobAlreadyRunningError, JobTracker
from functions.mode_state import ModeState
from functions.scope_state import DetectionState, ScopeState

mode_state = ModeState(INITIAL_MODE)
job_tracker = JobTracker()
scope_state = ScopeState()                          # 学習の対象(全員 / ある1人)
detection_state = DetectionState(DEFAULT_SCENARIO)  # 検知モードで使う1つのシナリオ


def start_job(kind: str, scenario: str, work) -> dict:
    # 1. 別スレッドで始める。実行中なら409で断る
    try:
        job_tracker.start(kind, scenario, work)
    except JobAlreadyRunningError as error:
        raise HTTPException(409, str(error))
    return {"status": "started", "kind": kind, "scenario": scenario}
