"""
学習の自動実行を、今すぐ1回動かす (POST /api/process/run):
終了したのに、まだ学習していない作業があれば、選定 → 学習 → 予測の判定を動かす(force で、学習済みの作業も、もう一度)。
"""

from functions import process_loader
from functions.schemas import ProcessRunRequest


def post_process_run(request: ProcessRunRequest) -> dict:
    """1回だけ動かす"""
    result = process_loader.get_orchestrator().tick(force=request.force)
    return {"ran": result is not None, "result": result}
