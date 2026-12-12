"""
動作確認 (GET /api/health):
バックエンドが動いているかを返す。
"""




def get_health() -> dict:
    """動作確認"""
    return {"status": "ok"}
