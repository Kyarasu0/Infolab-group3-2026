"""
特徴量の編集 (PUT /api/features/{feature_id}):
特徴量の名前・説明・種類を直す。
"""

from functions import database, feature_service
from functions.schemas import FeatureIn


def put_feature(feature_id: int, body: FeatureIn) -> dict:
    """特徴量の編集"""
    with database.connect() as conn:
        return feature_service.update_feature(conn, feature_id, body.model_dump())
