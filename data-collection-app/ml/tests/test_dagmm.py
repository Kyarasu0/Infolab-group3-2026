"""DAGMM(教師なし異常検知)"""
import numpy as np
import pytest

from models.dagmm.dagmm import Dagmm
from scenarios.scenario_loader import load_scenario
from scenarios.scenario_markdown_parser import parse_scenario_markdown
from scenarios.scenario_runner import ScenarioRunner
from tests.synthetic_data import make_training_data

FAST = {"epochs": 40, "batch_size": 32}


def _params(**changes):
    from models.common import load_json
    from models.dagmm.dagmm import DEFAULT_PARAMS_PATH
    return {**load_json(DEFAULT_PARAMS_PATH), **FAST, **changes}


def test_通常だけで学習し_異常のエネルギーは通常より大きい():
    data = make_training_data()
    model = Dagmm(_params())
    history = model.fit(data.normal_x)
    assert len(history) == FAST["epochs"] and np.isfinite(history).all()
    normal, abnormal = model.anomaly_scores(data.normal_x), model.anomaly_scores(data.labeled_x)
    assert np.isfinite(abnormal).all()
    assert np.median(abnormal) > np.median(normal)
    assert model.is_anomalous(data.labeled_x).mean() > 0.9          # 異常の大半を見つける(ストレス側・疲労側とも)
    assert model.is_anomalous(data.normal_x).mean() < 0.15          # 通常の誤検出は少ない(閾値は95パーセンタイル)


@pytest.mark.parametrize("dimension", [1, 3, 12])
def test_入力の次元は自由(dimension):
    data = make_training_data(dimension)
    model = Dagmm(_params(latent_dim=2))
    model.fit(data.normal_x)
    assert model.anomaly_scores(data.labeled_x).shape == (len(data.labeled_x),)


def test_保存して読み込んでも_同じ値になる(tmp_path):
    data = make_training_data()
    model = Dagmm(_params())
    model.fit(data.normal_x)
    model.save(tmp_path / "dagmm")
    loaded = Dagmm.load(tmp_path / "dagmm")
    assert np.allclose(model.anomaly_scores(data.labeled_x), loaded.anomaly_scores(data.labeled_x), atol=1e-5)
    assert loaded.anomaly_threshold == model.anomaly_threshold


def test_シナリオ05は_DAGMMで乖離を測りSVMで状態を分ける(tmp_path):
    scenario = load_scenario("05-dagmm-to-svm")
    assert scenario["pipeline"][0]["io"]["labels"] is None           # 教師なし
    scenario = {**scenario, "parameters": {"dagmm": FAST}}
    train, test = make_training_data().split(0.3, 0)
    runner = ScenarioRunner(scenario)
    assert len(runner.fit(train)["autoencoder_loss"]) == FAST["epochs"]
    results = runner.predict(test.labeled_x)
    assert all(result["anomaly_score"] is not None for result in results)
    assert {r["state"] for r in results} <= {"normal", "stress", "fatigue"}
    assert "f1_macro" in runner.evaluate(test) or runner.evaluate(test)

    # 保存と読み込みで、同じ予測になり、構成にDAGMMが出る
    runner.save(tmp_path / "s")
    loaded = ScenarioRunner.load(tmp_path / "s")
    assert [r["state"] for r in loaded.predict(test.labeled_x)] == [r["state"] for r in results]
    assert loaded.describe_architecture()["dagmm"]["n_components"] == 3


def test_DAGMMにlabelsを渡す書き方は断る():
    text = "# t\n\n## パイプライン\n1. DAGMM[input | features: normal_features, labels: fatigue_point]\n"
    with pytest.raises(ValueError, match="教師なし"):
        parse_scenario_markdown(text)
