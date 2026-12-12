"""学習・シナリオ比較を行い、結果をartifactsフォルダに保存する"""
from models.common import load_json, save_json
from scenarios.scenario_compare import compare_scenarios
from scenarios.scenario_loader import list_scenario_names, load_scenario, merge_parameters
from scenarios.scenario_runner import ScenarioRunner
from scenarios.training_data import TrainingData

from functions.app_state import scope_state
from functions.backend_settings import ARTIFACTS_DIR, TRAINING_DATA_PATH

TEST_RATIO = 0.3
SPLIT_SEED = 0


def artifacts_dir():
    """成果物の置き場。全体学習は ARTIFACTS_DIR、個人学習(対象が1人)は、その下の users/<利用者>/"""
    folder = scope_state.folder_name()
    return ARTIFACTS_DIR if folder is None else ARTIFACTS_DIR / "users" / folder


def training_data_path():
    """学習データの置き場。個人学習(対象が1人)のときは、別のファイル"""
    folder = scope_state.folder_name()
    return TRAINING_DATA_PATH if folder is None else TRAINING_DATA_PATH.with_name(f"{TRAINING_DATA_PATH.stem}_user-{folder}.npz")


def load_training_data() -> TrainingData:
    # 1. データファイルが無ければ、分かるエラーにする
    path = training_data_path()
    if not path.exists():
        raise FileNotFoundError(f"学習データがありません: {path}")
    return TrainingData.from_npz(path)


def train_scenario(name: str, on_epoch=None, overrides: dict = None) -> dict:
    # 1. データを学習用と評価用に分ける
    everything = load_training_data()
    train, test = everything.split(TEST_RATIO, SPLIT_SEED)
    data_counts = {"total": count_windows(everything), "train": count_windows(train), "test": count_windows(test)}

    # 2. シナリオの順にモデルを学習し、評価データで指標を出す(overrides: {モデル名: {パラメータ名: 値}} の上書き)
    scenario = _apply_overrides(load_scenario(name), overrides)
    runner = ScenarioRunner(scenario)
    history = runner.fit(train, on_epoch)
    metrics = runner.evaluate(test)
    per_model = runner.evaluate_per_model(test)

    # 3. モデル・構成JSON・学習曲線・指標を保存する
    runner.save(artifacts_dir() / name)
    parameters = merge_parameters(scenario)
    save_json({"history": history, "metrics": metrics, "per_model": per_model, "data": data_counts, "parameters": parameters},
              artifacts_dir() / name / "result.json")
    return {"scenario": name, "metrics": metrics, "per_model": per_model, "data": data_counts}


def scenario_data_settings(scenario: dict) -> dict:
    """シナリオのmdと選定の設定から決まる「どのデータを、どう選ぶか」(レポートに残す)"""
    from experiments.recorder.experiment_recorder import data_settings_of
    from functions import process_loader
    selection_layer = process_loader.load_process("01_selection_layer")
    return data_settings_of(selection_layer.apply_scenario(selection_layer.load_settings(), scenario))


def count_windows(data) -> dict:
    """窓の数(通常・異常。異常は状態ごとの数も)"""
    return data.window_counts()


def _apply_overrides(scenario: dict, overrides: dict = None) -> dict:
    if not overrides:
        return scenario
    from experiments.recorder.experiment_recorder import apply_overrides
    return apply_overrides(scenario, overrides)


def compare_all(on_epoch=None) -> list:
    # 1. 全シナリオを同じデータで比べ、結果を保存する
    results = compare_scenarios(load_training_data(), TEST_RATIO, SPLIT_SEED, on_epoch)
    save_json({"results": results}, artifacts_dir() / "comparison.json")
    return results


def read_comparison() -> dict:
    path = artifacts_dir() / "comparison.json"
    return load_json(path) if path.exists() else {"results": []}


def list_scenarios() -> list:
    # 1. シナリオごとに、説明と学習済みかどうかを返す
    summaries = []
    for name in list_scenario_names():
        result_path = artifacts_dir() / name / "result.json"
        summaries.append({
            "name": name,
            "description": load_scenario(name).get("description", ""),
            "trained": result_path.exists(),
            "metrics": load_json(result_path)["metrics"] if result_path.exists() else None,
        })
    return summaries


def read_scenario_file(name: str, file_name: str) -> dict:
    # 1. 学習済みの結果(result.json / architecture.json)を返す
    path = artifacts_dir() / name / file_name
    if name not in list_scenario_names() or not path.exists():
        raise FileNotFoundError(f"学習済みの結果がありません: {name}")
    return load_json(path)
