"""シナリオの「使うデータ・評価方法・件数」(mdの「## 評価」と、画面に見せる情報)"""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from functions import backend_settings, evaluation_info_service, prediction_service, training_service
from experiments.recorder.evaluation_plan import load_plan
from scenarios.scenario_loader import list_scenario_names, load_scenario, validate_scenario
from scenarios.scenario_markdown_parser import parse_scenario_markdown
from tests.synthetic_data import make_training_data

MARKDOWN = """# サンプル
説明

## データ
- 高いとみなす点: 4

## 評価
- 計画: kfold-10

## パイプライン
1. SVM
"""


def _save_data(path, data, **extra) -> None:
    np.savez(path, normal_x=data.normal_x, labeled_x=data.labeled_x, labels=data.labels, **extra)


@pytest.fixture
def data_path(tmp_path, monkeypatch):
    path = tmp_path / "training_data.npz"
    monkeypatch.setattr(training_service, "TRAINING_DATA_PATH", path)
    return path


# ---------------- md の「## 評価」 ----------------
def test_評価の計画名を読める_書かなければ入らない():
    assert parse_scenario_markdown(MARKDOWN)["evaluation_plan"] == "kfold-10"
    assert "evaluation_plan" not in parse_scenario_markdown(MARKDOWN.replace("## 評価\n- 計画: kfold-10\n", ""))


@pytest.mark.parametrize("bad_line", ["- 方法: kfold", "- 計画: ../x", "- 計画: ", "計画: kfold-5"])
def test_評価の書き方がおかしいと_日本語のエラーになる(bad_line):
    with pytest.raises(ValueError):
        parse_scenario_markdown(MARKDOWN.replace("- 計画: kfold-10", bad_line))


def test_全シナリオが_k分割交差検証の計画を明記している():
    for name in list_scenario_names():
        plan = load_scenario(name)["evaluation_plan"]
        assert plan.startswith("kfold-") and load_plan(plan)["method"] == "kfold"           # 06-ae-only は、データが少ないので kfold-3


def test_計画は_存在する_k分割交差検証のものだけ選べる():
    scenario = parse_scenario_markdown(MARKDOWN)
    validate_scenario(scenario)                                     # kfold-10 は選べる
    with pytest.raises(ValueError, match="holdout-30"):
        validate_scenario({**scenario, "evaluation_plan": "holdout-30"})
    with pytest.raises(ValueError, match="一覧にありません"):
        validate_scenario({**scenario, "evaluation_plan": "nope"})


def test_mdの評価計画が_選定の設定に重なる(tmp_path):
    from functions import process_loader
    selection_layer = process_loader.load_process("01_selection_layer")
    settings = selection_layer.load_settings()
    assert selection_layer.apply_scenario(settings, parse_scenario_markdown(MARKDOWN))["evaluation_plan"] == "kfold-10"
    assert selection_layer.apply_scenario(settings, {**parse_scenario_markdown(MARKDOWN), "evaluation_plan": None})["evaluation_plan"] == settings["evaluation_plan"]


# ---------------- 画面に見せる情報 ----------------
def test_データが無いときは_方法だけ返し_理由を添える(data_path):
    info = evaluation_info_service.scenario_evaluation_info("01-decoded-to-svm")
    assert info["evaluation"]["plan"] == "kfold-5" and info["evaluation"]["method"] == "kfold"
    assert info["data"]["high_score"] == 4 and info["data"]["total"] is None and len(info["data"]["feature_names"]) > 0
    assert info["folds"] == [] and info["summary"] is None and "学習データがまだありません" in info["message"]


def test_分割ごとの学習と評価の件数_評価の中の通常と異常の件数が出る(data_path):
    data = make_training_data(6)                                      # 通常200・異常160(stress 80 / fatigue 80)
    _save_data(data_path, data)
    info = evaluation_info_service.scenario_evaluation_info("01-decoded-to-svm")
    assert info["message"] is None and info["data"]["total"]["normal"] == 200 and info["data"]["total"]["abnormal"] == 160
    folds = info["folds"]
    assert len(folds) == 5 and info["evaluation"]["effective_k"] == 5
    for fold in folds:                                                # 学習+評価=全体(どの窓も、どちらかに入る)
        assert fold["train"]["windows"] + fold["test"]["windows"] == 360
        assert fold["test"]["normal"] + fold["test"]["abnormal"] == fold["test"]["windows"]
        assert sum(fold["test"]["by_state"].values()) == fold["test"]["abnormal"]
    assert sum(fold["test"]["normal"] for fold in folds) == 200       # 評価に使うのは、各窓1回ずつ
    summary = info["summary"]
    assert summary["train_windows"] == pytest.approx(288) and summary["test_windows"] == pytest.approx(72)
    assert summary["test_normal"] == pytest.approx(40) and summary["test_abnormal"] == pytest.approx(32)
    assert summary["test_by_state"] == {"fatigue": pytest.approx(16), "stress": pytest.approx(16)}


def test_作業の数がkより少ないと_kを小さくして数える(data_path):
    data = make_training_data(6)
    _save_data(data_path, data, normal_groups=np.arange(200) % 3, labeled_groups=np.arange(160) % 3)   # 作業が3つ
    info = evaluation_info_service.scenario_evaluation_info("01-decoded-to-svm")
    assert info["evaluation"]["k"] == 5 and info["evaluation"]["effective_k"] == 3 and len(info["folds"]) == 3


def test_作業が1つしかないと_数えず理由を返す(data_path):
    data = make_training_data(6)
    _save_data(data_path, data, normal_groups=np.zeros(200, int), labeled_groups=np.zeros(160, int))
    info = evaluation_info_service.scenario_evaluation_info("01-decoded-to-svm")
    assert info["folds"] == [] and "作業" in info["message"]


def test_APIが返し_未知のシナリオは404(data_path, tmp_path, monkeypatch):
    _save_data(data_path, make_training_data(6))
    for module in (backend_settings, training_service, prediction_service):
        monkeypatch.setattr(module, "ARTIFACTS_DIR", tmp_path / "artifacts", raising=False)
    import server
    client = TestClient(server.app)
    body = client.get("/api/scenarios/04-raw-svm-baseline/evaluation").json()
    assert body["evaluation"]["plan"] == "kfold-5" and len(body["folds"]) == 5
    assert client.get("/api/scenarios/nope/evaluation").status_code == 404
