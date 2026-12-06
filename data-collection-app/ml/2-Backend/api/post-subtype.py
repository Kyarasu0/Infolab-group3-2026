"""
サブタイプの判定 (POST /api/subtype):
全体用ML。個人用MLが判定した状態(fatigue / stress / both)と、窓の特徴量から、その状態の中で何番のクラスタかを返す。
"""

from fastapi import HTTPException

from functions import subtype_service
from functions.schemas import SubtypeRequest


def post_subtype(request: SubtypeRequest) -> dict:
    """サブタイプの判定"""
    # 1. 失敗の種類を、HTTPのエラーに変える
    try:
        return {"state": request.state, "subtypes": subtype_service.subtypes(request.state, request.samples, request.feature_keys)}
    except (FileNotFoundError, LookupError) as error:
        raise HTTPException(409, str(error))
    except ValueError as error:
        raise HTTPException(400, str(error))
