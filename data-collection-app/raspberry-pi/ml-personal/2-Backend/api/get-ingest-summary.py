"""
取り込み状況 (GET /api/ingest/summary):
dataに入っている、人ごとの窓・作業・答えの件数を返す。
"""

from functions import data_store


def get_ingest_summary() -> dict:
    """人ごとの件数"""
    return data_store.summary()
