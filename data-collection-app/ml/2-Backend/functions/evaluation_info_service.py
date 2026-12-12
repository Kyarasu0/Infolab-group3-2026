"""シナリオの「使うデータ・評価方法・学習と評価の件数」をまとめる(画面に見せる情報)

使うデータと評価方法は、シナリオのmd(と、選定の設定の既定値)から。
件数は、いまの学習データを、評価計画の分け方で分けて、数える(学習はしない)。
"""
from experiments.recorder.data_splitter import split_data
from experiments.recorder.evaluation_plan import load_plan
from scenarios.scenario_loader import load_scenario, uses_answers

from functions import process_loader, training_service


def scenario_evaluation_info(name: str) -> dict:
    # 1. シナリオのmdの書き方を、選定の設定に重ねる(未知のシナリオなら FileNotFoundError)
    scenario = load_scenario(name)
    selection_layer = process_loader.load_process("01_selection_layer")
    settings = selection_layer.apply_scenario(selection_layer.load_settings(), scenario)
    plan = load_plan(settings["evaluation_plan"])

    # 2. 使うデータと、評価方法(件数は、まだ無い)
    info = {
        "scenario": name,
        "data": {
            "dataset": settings.get("dataset"),             # None は、いつものDB
            "high_score": settings["high_score"],
            "feature_names": settings["feature_keys"],
            "uses_answers": uses_answers(scenario),         # 答え(疲労・ストレスのスコア)も、SVMの入力にするか
            "total": None,
        },
        "evaluation": {
            "plan": plan["name"], "description": plan.get("description", ""), "method": plan["method"],
            "k": plan["k"], "effective_k": plan["k"], "stratified": plan.get("stratified", True), "seed": plan["seed"],
        },
        "folds": [],
        "summary": None,
        "message": None,
    }

    # 3. 学習データがあれば、分割ごとの件数を数える
    try:
        data = training_service.load_training_data()
    except FileNotFoundError:
        info["message"] = "学習データがまだありません。学習(または作業の終了)でデータができると、件数が出ます"
        return info
    info["data"]["total"] = training_service.count_windows(data)
    k = _usable_k(data, plan["k"])
    info["evaluation"]["effective_k"] = k
    if k < 2:
        info["message"] = "作業(連続作業)の数が足りないので、交差検証できません(2つ以上必要)"
        return info
    try:
        for fold, (train, test) in enumerate(split_data(data, {**plan, "k": k}), start=1):
            info["folds"].append({"fold": fold, "train": training_service.count_windows(train),
                                  "test": training_service.count_windows(test)})
    except ValueError as error:
        info["message"] = f"評価できません: {error}"
        return info
    info["summary"] = _summarize(info["folds"])
    return info


def _usable_k(data, k: int) -> int:
    """作業(グループ)の数が k に足りなければ、k を小さくする(学習のときと同じ決め方)"""
    if data.normal_groups is None or data.labeled_groups is None:
        return k
    groups = min(len(set(data.normal_groups.tolist())), len(set(data.labeled_groups.tolist())))
    return min(k, groups)


def _summarize(folds: list) -> dict:
    """分割ごとの件数の平均(学習:評価、評価の中の通常:異常 の目安)"""
    mean = lambda side, key: sum(fold[side][key] for fold in folds) / len(folds)
    states = sorted({state for fold in folds for state in fold["test"]["by_state"]})
    return {
        "train_windows": mean("train", "windows"), "test_windows": mean("test", "windows"),
        "test_normal": mean("test", "normal"), "test_abnormal": mean("test", "abnormal"),
        "test_by_state": {state: sum(fold["test"]["by_state"].get(state, 0) for fold in folds) / len(folds) for state in states},
    }
