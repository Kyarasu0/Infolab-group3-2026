"""
窓での検知 (POST /api/predict/windows):
data-hub から届いた窓で、状態(fatigue / stress / both / normal)を判定する(検知モードのみ)。
異常なら、全体用MLでサブタイプ(クラスタ番号)を付け、notify_url に通知する。仕様: data-hub/PREDICT_MODE_API.md
"""

from fastapi import HTTPException

from functions import window_detection_service
from functions.schemas import PredictWindowsRequest


def post_predict_windows(request: PredictWindowsRequest) -> dict:
    """窓での検知"""
    # 1. 失敗の種類を、HTTPのエラーに変える
    try:
        return window_detection_service.detect(request.user_id.strip().lower(), request.session_id, request.windows, request.notify_url)
    except KeyError as error:
        raise HTTPException(404, str(error.args[0]))
    except FileNotFoundError as error:
        raise HTTPException(409, str(error))
    except ValueError as error:
        raise HTTPException(400, str(error))
