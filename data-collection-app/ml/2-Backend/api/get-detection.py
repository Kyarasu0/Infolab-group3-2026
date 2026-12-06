"""
検知のシナリオの取得 (GET /api/detection):
検知モードで使う1つのシナリオと、そのモデルが学習済みかを返す。
"""

from functions import prediction_service
from functions.app_state import detection_state


def get_detection() -> dict:
    """検知のシナリオの取得"""
    name = detection_state.scenario
    return {"scenario": name, "trained": prediction_service.is_trained(name)}
