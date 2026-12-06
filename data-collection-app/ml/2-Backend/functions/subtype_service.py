"""全体用ML: 個人用MLが判定した状態の中で、何番のクラスタ(サブタイプ)かを返す

全員のデータで学習したクラスタリングを使う。まず、全体学習(自動)の artifacts/global/clustering/<状態>.joblib、
なければ、検知用に選んだシナリオの学習済みモデル(dataからの学習)のクラスタリング。
"""
from models.clustering.clustering_model import ClusteringModel
from models.common import as_2d_array
from scenarios.scenario_runner import ScenarioRunner

from functions import prediction_service
from functions.app_state import detection_state
from functions.backend_settings import ARTIFACTS_DIR


def feature_keys() -> list:
    from functions import process_loader
    return process_loader.load_process("01_selection_layer").load_settings()["feature_keys"]


def _model_for(state: str):
    path = ARTIFACTS_DIR / "global" / "clustering" / f"{state}.joblib"
    if path.exists():
        return ClusteringModel.load(path)
    name = detection_state.scenario
    if prediction_service.is_trained(name):
        runner = prediction_service.get_runner(name)
        if state in runner.clusterings:
            return runner.clusterings[state]
    raise FileNotFoundError(f"{state} のクラスタリングが、まだありません(先に全体学習が必要です)")


def subtypes(state: str, samples, keys=None) -> list:
    # 1. 列の名前が、全体用の学習と違うときは、断る(列の順番が違うと、意味の違う値で判定してしまう)
    if keys is not None and list(keys) != feature_keys():
        raise LookupError(f"特徴量の列が、全体用の学習と違います(全体用: {feature_keys()})")

    # 2. その状態のクラスタリングで、番号を返す
    return _model_for(state).predict(as_2d_array(samples))
