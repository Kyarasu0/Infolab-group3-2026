"""シナリオのmdを読み込み、パラメータを合成して、内容を検証する"""
from pathlib import Path

from experiments.recorder.evaluation_plan import load_plan
from models.common import load_json
from scenarios.scenario_markdown_parser import LABEL_COLUMNS, parse_scenario_markdown
from scenarios.feature_sets import AUTOENCODER_FEATURE_NAMES, FEATURE_NAMES

SCENARIOS_DIR = Path(__file__).parent
MODELS_DIR = SCENARIOS_DIR.parent / "models"
PREPROCESSING_DIR = SCENARIOS_DIR.parent / "preprocessing"     # 前処理関数の置き場(models/ と並ぶ。まだ無い)
DEFAULT_PARAMS_PATHS = {
    "autoencoder": MODELS_DIR / "autoencoder" / "autoencoder.json",
    "dagmm": MODELS_DIR / "dagmm" / "dagmm.json",
    "svm": MODELS_DIR / "svm" / "svm.json",
    "clustering": MODELS_DIR / "clustering" / "clustering.json",
}


def available_preprocessors() -> list:
    """使える前処理関数の名前(preprocessing/ の .py のファイル名。フォルダが無ければ、空)"""
    if not PREPROCESSING_DIR.is_dir():
        return []
    return sorted(path.stem for path in PREPROCESSING_DIR.glob("*.py") if not path.name.startswith("_"))


def list_scenario_names() -> list:
    return sorted(path.stem for path in SCENARIOS_DIR.glob("*.md"))


def load_scenario(name: str) -> dict:
    # 1. mdを読んで辞書にし、内容を検証する
    markdown_text = (SCENARIOS_DIR / f"{name}.md").read_text(encoding="utf-8")
    scenario = parse_scenario_markdown(markdown_text)
    scenario["name"] = name
    validate_scenario(scenario)
    return scenario


def uses_answers(scenario: dict) -> bool:
    """features に答えの列(fatigue_point・stress_point)を書いているか。書いていれば、予測のときも答えが要る(検知では使えない)"""
    return any(column in stage.get("io", {}).get("features", []) for stage in scenario["pipeline"] for column in LABEL_COLUMNS)


def merge_parameters(scenario: dict) -> dict:
    """モデルごとの既定パラメータに、シナリオの上書き値を重ねる"""
    # 1. 既定のJSONを読み、シナリオの parameters で上書きする
    overrides = scenario.get("parameters", {})
    return {
        model: {**load_json(path), **overrides.get(model, {})}
        for model, path in DEFAULT_PARAMS_PATHS.items()
    }


def load_parameter_descriptions() -> dict:
    """モデルごとの、パラメータの日本語名と説明を返す(models/*/*.descriptions.json)"""
    # 1. 既定のパラメータJSONと同じ場所の、<名前>.descriptions.json を読む
    return {
        model: load_json(path.with_name(f"{path.stem}.descriptions.json"))
        for model, path in DEFAULT_PARAMS_PATHS.items()
    }


def validate_scenario(scenario: dict) -> None:
    # 1. 評価計画は、存在する、k分割交差検証のものだけ選べる
    plan_name = scenario.get("evaluation_plan")
    if plan_name is not None:
        try:
            plan = load_plan(plan_name)
        except KeyError:
            raise ValueError(f"「## 評価」の計画が、評価計画の一覧にありません: {plan_name}")
        if plan["method"] != "kfold":
            raise ValueError(f"「## 評価」の計画は、k分割交差検証(kfold)のものだけ選べます: {plan_name}")

    # 2. 前処理関数は、preprocessing/ にあるものだけ使える
    available = available_preprocessors()
    for function in scenario.get("preprocessing", []):
        if function not in available:
            raise ValueError(f"「## 前処理」の関数がありません: {function}(使える関数: {', '.join(available) or '無し。preprocessing/ にまだ関数がありません'})")

    # 3. パイプラインのモデルを順に検査する
    seen_models = []
    for stage in scenario["pipeline"]:
        model = stage["model"]
        feature = stage.get("input", "raw")

        # 1. 未知のモデル・特徴量を弾く
        if model not in DEFAULT_PARAMS_PATHS:
            raise ValueError(f"未知のモデルです: {model}")
        if model != "autoencoder" and feature not in FEATURE_NAMES:
            raise ValueError(f"未知の特徴量です: {feature}")

        # 2. 順序の前提を確認する(AEの特徴量はAEの後、サブタイプは状態判定の後)
        if feature in AUTOENCODER_FEATURE_NAMES and "autoencoder" not in seen_models:
            raise ValueError(f"{feature} を使うには、先に autoencoder が必要です")
        if model == "clustering" and "svm" not in seen_models:
            raise ValueError("clustering は、svm の後に置いてください")
        seen_models.append(model)
