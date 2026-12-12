"""
シナリオの、データと評価の情報の取得 (GET /api/scenarios/{name}/evaluation):
使うデータ(データセット・高いとみなす点・特徴量)、評価方法(k分割交差検証・k・乱数の種)、
分割ごとの学習と評価の件数(評価の中の通常と異常の件数も)を返す。学習はしない。
"""

from fastapi import HTTPException

from functions import evaluation_info_service


def get_scenario_evaluation(name: str) -> dict:
    """シナリオの、データと評価の情報の取得"""
    try:
        return evaluation_info_service.scenario_evaluation_info(name)
    except FileNotFoundError:
        raise HTTPException(404, f"未知のシナリオです: {name}")
