"""
特徴量の削除 (DELETE /api/features/{feature_id}):
フォームで使われていない特徴量を消す(使われていれば409)。
"""

from functions import database, feature_service


def delete_feature(feature_id: int) -> dict:
    """特徴量の削除"""
    with database.connect() as conn:
        return feature_service.delete_feature(conn, feature_id)
