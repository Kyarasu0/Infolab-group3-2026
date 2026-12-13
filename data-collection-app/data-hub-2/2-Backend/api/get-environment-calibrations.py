"""
環境の準備の記録の取得 (GET /api/environments/{environment_id}/calibrations):
その環境で測った、計測の準備(静止+タイピング)の結果を、新しい順に返す(基準に使えたかつき)。
"""

from functions import database, environment_service


def get_environment_calibrations(environment_id: int, limit: int = 20) -> list:
    """環境の準備の記録の取得"""
    with database.connect() as conn:
        return environment_service.list_calibrations(conn, environment_id, limit)
