"""AE の閾値を、学習に使わなかった通常の誤差で決める(threshold_cv_folds)"""
import numpy as np

from models.autoencoder.autoencoder import Autoencoder
from models.common import load_json
from models.autoencoder.autoencoder import DEFAULT_PARAMS_PATH

PARAMS = {**load_json(DEFAULT_PARAMS_PATH), "latent_dim": 3, "epochs": 400, "learning_rate": 0.01, "batch_size": 16}


def _normal(n=24, seed=0):
    rng = np.random.default_rng(seed)
    base = rng.normal(0, 1, (n, 1))
    return np.hstack([base + rng.normal(0, 0.3, (n, 1)) for _ in range(6)])                # 6列が、よく似た動きをする通常


def test_既定は0_従来どおり_学習データの誤差で閾値を決める():
    assert load_json(DEFAULT_PARAMS_PATH)["threshold_cv_folds"] == 0
    x = _normal()
    model = Autoencoder(PARAMS)
    model.fit(x)
    assert np.isclose(model.anomaly_threshold, np.percentile(model.reconstruction_error(x), PARAMS["anomaly_percentile"]))


def test_分割数を指定すると_学習に使わなかった通常の誤差で決まり_閾値が高くなる():
    x = _normal()
    plain, cv = Autoencoder(PARAMS), Autoencoder({**PARAMS, "threshold_cv_folds": 4})
    plain.fit(x)
    cv.fit(x)
    assert cv.anomaly_threshold > plain.anomaly_threshold                                   # 学習データの誤差は、小さく出る
    unseen = _normal(200, seed=1)                                                          # 初めて見る通常
    assert cv.is_anomalous(unseen).mean() < plain.is_anomalous(unseen).mean()              # 誤検出が減る
    assert cv.is_anomalous(np.full((5, 6), 8.0)).all()                                     # 大きくずれた値は、見つける


def test_通常が少なすぎるときは_従来どおり():
    x = _normal(5)
    a, b = Autoencoder(PARAMS), Autoencoder({**PARAMS, "threshold_cv_folds": 4})            # 5個は、最小の6個より少ない
    a.fit(x)
    b.fit(x)
    assert np.isclose(a.anomaly_threshold, b.anomaly_threshold)


def test_保存して読み直しても_同じ閾値(tmp_path):
    model = Autoencoder({**PARAMS, "threshold_cv_folds": 3})
    model.fit(_normal())
    model.save(tmp_path / "ae")
    assert np.isclose(Autoencoder.load(tmp_path / "ae").anomaly_threshold, model.anomaly_threshold)


def test_通常が8個でも_分割数5で_閾値が学習データの誤差より高くなる():
    x = _normal(8)                                                                          # 画面の学習(7対3に分けた学習側)の大きさ
    plain, cv = Autoencoder(PARAMS), Autoencoder({**PARAMS, "threshold_cv_folds": 5})
    plain.fit(x)
    cv.fit(x)
    assert cv.anomaly_threshold > plain.anomaly_threshold
