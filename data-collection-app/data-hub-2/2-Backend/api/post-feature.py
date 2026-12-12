"""
特徴量の作成 (POST /api/features):
名前・説明・答え方の種類を決めて、特徴量を新しく作る。
"""

from functions import database, feature_service
from functions.schemas import FeatureIn


def post_feature(body: FeatureIn) -> dict:
    """特徴量の作成"""
    with database.connect() as conn:
        return feature_service.create_feature(conn, body.model_dump())
