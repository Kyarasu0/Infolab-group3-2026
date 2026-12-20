"""
環境の閾値の状態 (GET /api/environments/{environment_id}/tuning):
閾値決めの寿司打の記録・使っている閾値・直近に探した結果を返す。
"""

from functions import database, tuning_service


def get_environment_tuning(environment_id: int) -> dict:
    """環境の閾値の状態"""
    with database.connect() as conn:
        return tuning_service.state(conn, environment_id)
