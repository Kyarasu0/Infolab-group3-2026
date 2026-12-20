"""
動作確認 (GET /api/health):
バックエンドが動いているかを返す。計測を動かすか(collect_enabled)と、使うセンサ(sensor)も返す(ラズパイの設定の確認用)。
"""
from functions import backend_settings, sync_service




def get_health() -> dict:
    """動作確認"""
    return {"status": "ok", "collect_enabled": backend_settings.collect_enabled(), "sensor": backend_settings.collect_sensor(),
            "sync": sync_service.status()}
