"""
検知のシナリオの切り替え (PUT /api/detection):
検知モードで使う1つのシナリオを選ぶ。知らないシナリオは404。答え(疲労・ストレスの点)を入力に使うシナリオは、予測のときに答えが無いので422。
"""

from fastapi import HTTPException
from scenarios.scenario_loader import list_scenario_names, load_scenario, uses_answers

from functions.app_state import detection_state
from functions.schemas import DetectionRequest


def put_detection(request: DetectionRequest) -> dict:
    """検知のシナリオの切り替え"""
    if request.scenario not in list_scenario_names():
        raise HTTPException(404, f"未知のシナリオです: {request.scenario}")
    if uses_answers(load_scenario(request.scenario)):
        raise HTTPException(422, f"{request.scenario} は、答え(疲労・ストレスの点)を入力に使うので、検知モードでは使えません")
    detection_state.change(request.scenario)
    return {"scenario": detection_state.scenario}
