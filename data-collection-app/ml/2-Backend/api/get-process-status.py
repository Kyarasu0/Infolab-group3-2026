"""
学習の自動実行の状態 (GET /api/process/status):
作業終了を見て動く処理(選定 → 学習 → 予測の判定)の、見張りの状態と、直近の実行を返す。
"""

from functions import process_loader


def get_process_status() -> dict:
    """見張りの状態と、直近の実行"""
    return process_loader.get_orchestrator().status()
