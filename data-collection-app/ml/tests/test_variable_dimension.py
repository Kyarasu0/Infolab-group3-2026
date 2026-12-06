import json

import numpy as np
import pytest

from models.common import as_2d_array
from scenarios.scenario_loader import list_scenario_names, load_scenario
from scenarios.scenario_runner import ScenarioRunner
from tests.synthetic_data import make_training_data

FEATURE_COUNTS = [1, 2, 3, 5, 12, 30]


def _fast_runner(name: str, feature_count: int):
    scenario = load_scenario(name)
    scenario["parameters"] = {**scenario.get("parameters", {}), "autoencoder": {"epochs": 5}}
    train, test = make_training_data(feature_count).split(0.3, 0)
    runner = ScenarioRunner(scenario)
    runner.fit(train)
    return runner, test


@pytest.mark.parametrize("feature_count", FEATURE_COUNTS)
@pytest.mark.parametrize("name", list_scenario_names())
def test_全シナリオが任意の特徴量数で学習と予測と評価ができる(name, feature_count):
    runner, test = _fast_runner(name, feature_count)
    predictions = runner.predict(test.labeled_x.tolist())
    assert len(predictions) == len(test.labeled_x)
    assert runner.evaluate(test)["accuracy"] >= 0
    assert runner.input_dim == feature_count


@pytest.mark.parametrize("values, expected_message", [
    ([], "入力が空"),
    ([[]], "入力が空"),
    ([[1, 2, 3], [1, 2]], "形がそろっていません"),
    ([["a", "b"]], "数でない値"),
    ([[1.0, float("inf")]], "無限大"),
    ([[1.0, None]], "欠損"),
    (5, "スカラー"),
])
def test_壊れた入力は日本語のエラーになる(values, expected_message):
    with pytest.raises(ValueError, match=expected_message):
        as_2d_array(values)


def test_欠損を許す指定なら_NaNのまま返す():
    array = as_2d_array([[1.0, None, 3.0]], allow_missing=True)
    assert array.shape == (1, 3) and np.isnan(array[0, 1])


def test_予測の欠損は学習時の中央値で埋まる():
    runner, test = _fast_runner("02-latent-to-svm", 5)
    row = test.labeled_x[0].tolist()
    filled_row = list(row)
    filled_row[0] = runner.column_medians[0]
    row[0] = None
    assert runner.predict([row]) == runner.predict([filled_row])


def test_欠損が多いサンプルは断る():
    runner, test = _fast_runner("02-latent-to-svm", 5)
    row = test.labeled_x[0].tolist()
    for column in range(runner.max_missing_features + 1):
        row[column] = None
    with pytest.raises(ValueError, match="欠損"):
        runner.predict([row])


def test_特徴量数が違う入力は_欠損があっても次元のエラーになる():
    runner, test = _fast_runner("02-latent-to-svm", 5)
    with pytest.raises(ValueError, match="特徴量数が学習時と違います"):
        runner.predict([[None, 1.0, 2.0]])


def test_保存して読み込んでも_中央値が使える(tmp_path):
    runner, test = _fast_runner("02-latent-to-svm", 5)
    runner.save(tmp_path)
    loaded = ScenarioRunner.load(tmp_path)
    row = test.labeled_x[0].tolist()
    row[1] = None
    assert loaded.predict([row]) == runner.predict([row])


def test_中央値が無い古いモデルは_欠損を埋めずに断る(tmp_path):
    runner, test = _fast_runner("02-latent-to-svm", 5)
    runner.save(tmp_path)
    meta_path = tmp_path / "runner_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    del meta["column_medians"], meta["max_missing_features"]
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    old_model = ScenarioRunner.load(tmp_path)
    row = test.labeled_x[0].tolist()
    row[0] = None
    with pytest.raises(ValueError, match="中央値が保存されていません"):
        old_model.predict([row])
