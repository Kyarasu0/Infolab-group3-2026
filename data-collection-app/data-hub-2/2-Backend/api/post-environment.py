"""
環境の登録 (POST /api/environments):
名前・センサ・メモで、計測の環境を登録する(名前は重ならない)。
"""

from functions import database, environment_service
from functions.schemas import EnvironmentIn


def post_environment(body: EnvironmentIn) -> dict:
    """環境の登録"""
    with database.connect() as conn:
        return environment_service.create_environment(conn, body.name, body.sensor, body.note, body.active)
