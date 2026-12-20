"""
閾値決めの寿司打のスタート (POST /api/environments/{environment_id}/tuning-sessions):
環境の閾値を決めるための寿司打を始める(静止5秒だけ測り、タイピングの準備はしない)。研究用のデータとは別に保存する。
"""

from functions import database, tuning_service


def post_environment_tuning_session(environment_id: int) -> dict:
    """閾値決めの寿司打のスタート"""
    with database.connect() as conn:
        return tuning_service.start_tuning_session(conn, environment_id)
