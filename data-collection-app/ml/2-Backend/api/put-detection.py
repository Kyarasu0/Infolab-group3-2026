"""
検知のシナリオの切り替え (PUT /api/detection):
検知モードで使う1つのシナリオを選ぶ。知らないシナリオは404。
"""

from fastapi import HTTPException
from scenarios.scenario_loader import list_scenario_names

from functions.app_state import detection_state
from functions.schemas import DetectionRequest


def put_detection(request: DetectionRequest) -> dict:
    """検知のシナリオの切り替え"""
    if request.scenario not in list_scenario_names():
        raise HTTPException(404, f"未知のシナリオです: {request.scenario}")
    detection_state.change(request.scenario)
    return {"scenario": detection_state.scenario}
