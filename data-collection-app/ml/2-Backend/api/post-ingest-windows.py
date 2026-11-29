"""
窓の取り込み (POST /api/ingest/windows):
アンケート側のサーバから送られた、5分の窓(特徴量)を、dataに保存する。
"""

from functions import data_store
from functions.schemas import IngestWindowsRequest


def post_ingest_windows(request: IngestWindowsRequest) -> dict:
    """窓を保存する"""
    return data_store.save_windows(request.user_id.strip().lower(), request.windows)
