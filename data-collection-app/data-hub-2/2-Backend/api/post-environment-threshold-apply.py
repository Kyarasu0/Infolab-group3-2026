"""
探した閾値を使う (POST /api/environments/{environment_id}/thresholds/{threshold_id}/apply):
その環境を選んだ計測は、以降、静止5秒だけで始まり、この閾値で数える。
"""

from functions import database, environment_service


def post_environment_threshold_apply(environment_id: int, threshold_id: int) -> dict:
    """探した閾値を使う"""
    with database.connect() as conn:
        return environment_service.apply_threshold(conn, environment_id, threshold_id)
