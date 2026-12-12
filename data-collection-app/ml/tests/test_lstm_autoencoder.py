"""LSTM オートエンコーダー(時系列)"""
import numpy as np
import pytest

from models.common import load_json
from models.lstm_autoencoder.lstm_autoencoder import (
    DEFAULT_PARAMS_PATH, LstmAutoencoder, as_sequences, group_by_length,
)


def _params(**changes) -> dict:
    return {**load_json(DEFAULT_PARAMS_PATH), "epochs": 30, **changes}


def make_sequences(count: int, kind: str = "normal", feature_count: int = 3, seed: int = 0) -> list:
    """合成の時系列。通常は、ゆっくりした波。異常は、速い波と、大きなずれ(長さはばらばら)"""
    rng = np.random.default_rng(seed)
    sequences = []
    for _ in range(count):
        steps = int(rng.integers(6, 10))
        time = np.arange(steps)[:, None]
        phase = rng.uniform(0, 0.5, size=(1, feature_count))
        if kind == "normal":
            sequence = np.sin(0.5 * time + phase) + rng.normal(0, 0.1, (steps, feature_count))
        else:
            sequence = 2.0 * np.sin(2.5 * time + phase) + 1.5 + rng.normal(0, 0.1, (steps, feature_count))
        sequences.append(sequence)
    return sequences


def test_逆伝播の勾配は_数値微分と全パラメータで一致する():
    # 1. 小さいモデルを作る(epochs=0 で、重みは初期値のまま)。時刻数がばらばらのバッチで確かめる
    sequences = make_sequences(6, feature_count=3)
    model = LstmAutoencoder(_params(epochs=0, hidden_size=4, latent_dim=2))
    model.fit(sequences)
    batch = [model._scale(sequence) for sequence in sequences[:5]]
    assert len({len(sequence) for sequence in batch}) > 1

    # 2. 解析的な勾配(手で書いた逆伝播)
    _, grads = model._loss_and_gradients(batch)

    # 3. 数値微分(中央差分)と、全ての重み・偏りで比べる
    checked = 0
    for array, grad in zip(model._parameter_arrays(), grads):
        for index in np.ndindex(array.shape):
            original = array[index]
            array[index] = original + 1e-6
            upper = model._loss_and_gradients(batch)[0]
            array[index] = original - 1e-6
            lower = model._loss_and_gradients(batch)[0]
            array[index] = original
            assert abs((upper - lower) / 2e-6 - grad[index]) < 1e-6, (array.shape, index)
            checked += 1
    assert checked == sum(array.size for array in model._parameter_arrays())


def test_学習すると損失が下がり_通常より異常の誤差が大きい():
    normal, abnormal = make_sequences(80, "normal"), make_sequences(40, "abnormal", seed=1)
    model = LstmAutoencoder(_params(epochs=40))
    history = model.fit(normal)
    assert len(history) == 40 and np.isfinite(history).all()
    assert history[-1] < history[0]
    assert model.reconstruction_error(abnormal).mean() > model.reconstruction_error(normal).mean()
    assert model.is_anomalous(abnormal).mean() > 0.9           # 異常の大半を見つける
    assert model.is_anomalous(normal).mean() < 0.15            # 通常の誤検出は少ない(閾値は95パーセンタイル)


def test_時刻数がばらばらでも_形が合う():
    sequences = make_sequences(20)
    model = LstmAutoencoder(_params(epochs=2))
    model.fit(sequences)
    assert model.encode(sequences).shape == (20, model.params["latent_dim"])
    restored = model.reconstruct(sequences)
    assert [r.shape for r in restored] == [s.shape for s in sequences]
    assert [r.shape for r in model.residual(sequences)] == [s.shape for s in sequences]
    assert [e.shape for e in model.step_errors(sequences)] == [(len(s),) for s in sequences]
    assert model.reconstruction_error(sequences).shape == (20,)


@pytest.mark.parametrize("feature_count", [1, 3, 12])
def test_特徴量の数は自由(feature_count):
    sequences = make_sequences(10, feature_count=feature_count)
    model = LstmAutoencoder(_params(epochs=2))
    model.fit(sequences)
    assert model.reconstruct(sequences[:2])[0].shape == (len(sequences[0]), feature_count)


def test_入力の形は_3次元配列_リスト_2次元配列のどれでもよい():
    array = np.random.default_rng(0).normal(size=(5, 7, 3))
    assert len(as_sequences(array)) == 5
    assert len(as_sequences([array[0], array[1][:4]])) == 2          # 長さがちがっていてもよい
    assert as_sequences(array[0])[0].shape == (7, 3)                 # 2次元は、1本の系列
    assert group_by_length(as_sequences([array[0], array[1][:4], array[2]])) == {7: [0, 2], 4: [1]}


@pytest.mark.parametrize("bad", [[], np.zeros((0, 3)), [np.zeros((3, 2)), np.zeros((3, 4))],
                                 [np.array([[1.0, np.nan]])], [np.array([[1.0, np.inf]])], [np.zeros(3)], "abc"])
def test_おかしな入力は_日本語のエラーになる(bad):
    with pytest.raises(ValueError):
        as_sequences(bad)


def test_同じ種なら同じ結果になり_保存して読み込んでも同じになる(tmp_path):
    sequences = make_sequences(30)
    first, second = LstmAutoencoder(_params(epochs=3)), LstmAutoencoder(_params(epochs=3))
    first.fit(sequences)
    second.fit(sequences)
    assert np.allclose(first.encode(sequences), second.encode(sequences))
    first.save(tmp_path)
    loaded = LstmAutoencoder.load(tmp_path)
    assert np.allclose(first.encode(sequences), loaded.encode(sequences))
    assert np.allclose(first.reconstruction_error(sequences), loaded.reconstruction_error(sequences))
    assert loaded.anomaly_threshold == first.anomaly_threshold


def test_describeは層の構成とパラメータ数を返す():
    sequences = make_sequences(10)
    model = LstmAutoencoder(_params(epochs=1, hidden_size=5, latent_dim=2))
    model.fit(sequences)
    description = model.describe()
    assert [layer["type"] for layer in description["layers"]] == ["LSTM", "Linear", "LSTM", "Linear"]
    assert description["total_parameters"] == sum(array.size for array in model._parameter_arrays())
    assert "values" in model.describe(include_values=True)["layers"][0]["weight_x"]


def test_パラメータの説明は_JSONのキーと一致する():
    descriptions = load_json(DEFAULT_PARAMS_PATH.with_name("lstm_autoencoder.descriptions.json"))
    assert set(descriptions["parameters"]) == set(load_json(DEFAULT_PARAMS_PATH))
