"""
特徴量の一覧の取得 (GET /api/features):
特徴量を、作った順に返す(使われているフォームの数つき)。
"""

from functions import database, feature_service


def get_features() -> list:
    """特徴量の一覧の取得"""
    with database.connect() as conn:
        return feature_service.list_features(conn)
