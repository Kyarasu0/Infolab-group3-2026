"""
環境の閾値を探す (POST /api/environments/{environment_id}/tuning/search):
直近の閾値決めの寿司打の生データを、閾値を変えて数え直し、答えの打鍵数に一番合う閾値を探して残す(使うかは、apply で決める)。
"""

from functions import database, tuning_service


def post_environment_tuning_search(environment_id: int) -> dict:
    """環境の閾値を探す"""
    with database.connect() as conn:
        return tuning_service.search(conn, environment_id)
