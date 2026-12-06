"""
dataからの学習 (POST /api/learn):
今の学習の対象(全員 / ある1人)のdataから、学習データを作り、シナリオを学習する(別スレッドで実行。進捗は get_current_job)。
全体学習は検知用のモデルを置き換え、個人学習は別の場所に保存する。
"""

from scenarios.scenario_loader import load_scenario

from functions import prediction_service, process_loader, training_service
from functions.app_state import scope_state, start_job
from functions.schemas import TrainRequest


def post_learn(request: TrainRequest) -> dict:
    """dataからの学習"""
    user_id = scope_state.user_id
    path = training_service.training_data_path()   # 実行中に対象が変わっても、始めたときの場所に保存する
    folder = training_service.artifacts_dir()

    # 1. 対象のdataから学習データを選んで保存し、学習する(材料が足りなければ、理由つきで失敗にする)
    def work(on_epoch):
        layer = process_loader.load_process("01_selection_layer")
        selection = layer.select(user_id, layer.apply_scenario(layer.load_settings(), load_scenario(request.scenario)))
        if not selection.ready:
            raise ValueError(selection.reason)
        path.parent.mkdir(parents=True, exist_ok=True)
        selection.data.to_npz(path)
        result = training_service.train_scenario(request.scenario, on_epoch, request.parameters)
        if user_id is None:
            prediction_service.forget_runner(request.scenario)
        return {**result, "user_id": user_id, "saved_to": str(folder)}

    return start_job("learn", request.scenario, work)
