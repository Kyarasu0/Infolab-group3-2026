"""06-ae-only: SVM が無い(AE だけ)シナリオが、画面の学習と同じ流れで動く。寿司打のフォルダを、ml の .db にする"""
import importlib
import sqlite3

import numpy as np

from functions import backend_settings, training_service
from scenarios.scenario_loader import load_scenario
from scenarios.scenario_runner import ScenarioRunner
from scenarios.sushida_db import build_db
from scenarios.sushida_sort import sort_records
from scenarios.training_data import TrainingData
from tests.test_detection import _make_data
from tests.test_sushida_sort import _add_events


def _data(shift=6.0):
    rng = np.random.default_rng(0)
    normal = rng.normal(0, 1, (40, 5))
    abnormal = rng.normal(shift, 1, (12, 5))
    return TrainingData(normal_x=normal, labeled_x=abnormal, labels=np.array(["fatigue"] * 12))


def test_SVMが無いシナリオは_乖離を見つけたら_異常と判定する():
    runner = ScenarioRunner(load_scenario("06-ae-only"))
    data = _data()
    runner.fit(data)
    assert runner.svm is None and runner.clusterings == {}
    states = [p["state"] for p in runner.predict(data.labeled_x)]
    assert set(states) <= {"abnormal", "normal"} and states.count("abnormal") >= 10                 # ずれた異常は、ほぼ見つける
    assert [p["state"] for p in runner.predict(data.normal_x)].count("abnormal") <= 6               # 通常の誤検出は、閾値(95%点)なので少ない
    metrics = runner.evaluate(data)
    assert metrics["accuracy"] == metrics["anomaly_detection_rate"]                                   # 正解率 = 異常を見つけた割合
    assert runner.evaluate_per_model(data)["detector"]["roc_auc"] > 0.95


def test_画面の学習と同じ流れで_学習でき_一覧に出る(tmp_path, monkeypatch):
    monkeypatch.setattr(training_service, "ARTIFACTS_DIR", tmp_path / "artifacts")
    monkeypatch.setattr(training_service, "TRAINING_DATA_PATH", tmp_path / "training.npz")
    _data().to_npz(tmp_path / "training.npz")
    result = training_service.train_scenario("06-ae-only")
    assert result["per_model"]["detector"]["roc_auc"] > 0.9
    listed = {s["name"]: s for s in training_service.list_scenarios()}
    assert listed["06-ae-only"]["trained"] is True and listed["01-decoded-to-svm"]["trained"] is False
    runner = ScenarioRunner.load(tmp_path / "artifacts" / "06-ae-only")                                  # 保存したモデルを、読み直せる
    assert runner.svm is None and len(runner.predict(_data().labeled_x)) == 12


def test_寿司打の仕分けたフォルダから_mlのdbを作り_高いとみなす点3で_通常と異常に分かれる(tmp_path, monkeypatch):
    hub, windows = _make_data(tmp_path, [14], shifted={11, 12, 13})
    _add_events(windows)
    sort_records(hub, windows, normal_max=2, abnormal_min=3)
    out = windows / "ml_sushida.db"
    assert build_db(windows, out) == {"normal": 11, "abnormal": 3, "no_window": 0}
    connection = sqlite3.connect(out)
    assert connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 14
    assert connection.execute("SELECT fatigue, stress FROM answers WHERE session_id=12 AND phase='end'").fetchone() == (5, 1)
    assert connection.execute("SELECT fatigue, stress FROM answers WHERE session_id=12 AND phase='start'").fetchone() == (1, 1)

    monkeypatch.setattr(backend_settings, "DATA_DIR", tmp_path)
    layer = importlib.import_module("processes.01_selection_layer")
    scenario = load_scenario("06-ae-only")
    settings = layer.apply_scenario(layer.load_settings(), scenario)
    assert settings["high_score"] == 3 and settings["feature_keys"][0] == "speed"
    settings = {**settings, "dataset": "windows/ml_sushida.db", "feature_keys": ["n_events", "speed", "speed_cv"], "max_missing_features": 3}
    selection = layer.select(None, settings)
    assert selection.ready and selection.report["windows"]["normal"] == 11
    assert selection.report["windows"]["abnormal"] == {"fatigue": 3}
