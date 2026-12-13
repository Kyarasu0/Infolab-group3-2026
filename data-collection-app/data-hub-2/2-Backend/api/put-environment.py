"""
環境の編集 (PUT /api/environments/{environment_id}):
名前・センサ・メモ・使っているかを直す(送った項目だけ書き換える。使わなくなった環境は、active を false にする)。
"""

from functions import database, environment_service
from functions.schemas import EnvironmentEdit


def put_environment(environment_id: int, body: EnvironmentEdit) -> dict:
    """環境の編集"""
    with database.connect() as conn:
        return environment_service.update_environment(conn, environment_id, body.name, body.sensor, body.note, body.active)
