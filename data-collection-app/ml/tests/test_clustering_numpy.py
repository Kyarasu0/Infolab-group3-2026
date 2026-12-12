"""NumPy だけで書いたクラスタリングの検証(sklearn は、結果の比較にだけ使う)"""
import numpy as np
import pytest
from sklearn.cluster import AgglomerativeClustering, KMeans
from sklearn.metrics import adjusted_rand_score
from sklearn.mixture import GaussianMixture
from sklearn.preprocessing import StandardScaler

from models.clustering.clustering_model import ClusteringModel, ward_labels

METHODS = ["ward", "kmeans", "gmm"]


def make_blobs(n_features=4, per_cluster=40, n_clusters=3, seed=0):
    rng = np.random.default_rng(seed)
    centers = rng.normal(0, 12, (n_clusters, n_features))
    x = np.vstack([rng.normal(center, 1.0, (per_cluster, n_features)) for center in centers])
    truth = np.repeat(np.arange(n_clusters), per_cluster)
    return x, truth


def make_model(method, n_clusters=3, seed=0):
    return ClusteringModel({"method": method, "n_clusters": n_clusters, "seed": seed})


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("n_features", [1, 3, 8, 20])
def test_任意の次元で学習と予測ができる(method, n_features):
    x, _ = make_blobs(n_features)
    model = make_model(method)
    model.fit(x)
    assert len(model.predict(x)) == len(x)
    assert model.describe()["input_dim"] == n_features
    assert model.describe()["centers_shape"] == [3, n_features]


@pytest.mark.parametrize("method", METHODS)
def test_明確に分かれたデータは正しく分かれる(method):
    x, truth = make_blobs()
    model = make_model(method)
    model.fit(x)
    assert adjusted_rand_score(truth, model.predict(x)) == pytest.approx(1.0)


@pytest.mark.parametrize("method", METHODS)
def test_サンプル数がクラスタ数より少ないと_クラスタ数を収める(method):
    x = np.random.default_rng(0).normal(0, 1, (2, 3))
    model = make_model(method, n_clusters=5)
    model.fit(x)
    assert model.describe()["cluster_count"] == 2
    assert len(model.predict(x)) == 2


@pytest.mark.parametrize("method", METHODS)
def test_1クラスタなら全部同じクラスタになる(method):
    x = np.random.default_rng(0).normal(0, 1, (10, 3))
    model = make_model(method, n_clusters=1)
    model.fit(x)
    assert set(model.predict(x)) == {0}


@pytest.mark.parametrize("method", METHODS)
def test_保存して読み込んでも同じ結果になる(method, tmp_path):
    x, _ = make_blobs()
    model = make_model(method)
    model.fit(x)
    for name in ("model.npz", "model.joblib"):       # 呼び出し側は .joblib の名前で渡すこともある
        model.save(tmp_path / name)
        loaded = ClusteringModel.load(tmp_path / name)
        assert loaded.predict(x) == model.predict(x)
        assert loaded.describe() == model.describe()


def test_未対応の手法は日本語のエラーにする():
    with pytest.raises(ValueError, match="未対応の手法"):
        make_model("unknown").fit(np.zeros((5, 2)))


def test_特徴量が全部同じ値でも落ちない():
    x = np.ones((10, 3))
    model = make_model("kmeans", n_clusters=2)
    model.fit(x)
    assert len(model.predict(x)) == 10


# ---- sklearn との比較(ラベルの順序入れ替えを許す ARI で測る。1.0 = 完全に一致) ----
def noisy_blobs(seed):
    """少し重なったデータ(完全に分かれていると、どの手法でも一致して比較にならない)"""
    rng = np.random.default_rng(seed)
    centers = rng.normal(0, 4, (3, 5))
    x = np.vstack([rng.normal(center, 1.3, (60, 5)) for center in centers])
    return x


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_ウォード法の分け方は_sklearnと完全に一致する(seed):
    scaled = StandardScaler().fit_transform(noisy_blobs(seed))
    reference = AgglomerativeClustering(n_clusters=3, linkage="ward").fit_predict(scaled)
    assert adjusted_rand_score(reference, ward_labels(scaled, 3)) == pytest.approx(1.0)


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_ウォード法の予測は_sklearnの分け方から作った最近傍の中心と一致する(seed):
    x = noisy_blobs(seed)
    mine = make_model("ward")
    mine.fit(x)
    scaled = StandardScaler().fit_transform(x)
    labels = AgglomerativeClustering(n_clusters=3, linkage="ward").fit_predict(scaled)
    centers = np.vstack([scaled[labels == k].mean(axis=0) for k in range(3)])
    nearest = ((scaled[:, None] - centers[None]) ** 2).sum(axis=2).argmin(axis=1)
    assert adjusted_rand_score(nearest, mine.predict(x)) == pytest.approx(1.0)


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_kmeansは_sklearnと一致する(seed):
    x = noisy_blobs(seed)
    mine = make_model("kmeans")
    mine.fit(x)
    scaled = StandardScaler().fit_transform(x)
    reference = KMeans(n_clusters=3, n_init=10, random_state=0).fit_predict(scaled)
    assert adjusted_rand_score(reference, mine.predict(x)) > 0.95


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_gmmは_sklearnと一致する(seed):
    x = noisy_blobs(seed)
    mine = make_model("gmm")
    mine.fit(x)
    scaled = StandardScaler().fit_transform(x)
    reference = GaussianMixture(n_components=3, random_state=0).fit(scaled).predict(scaled)
    assert adjusted_rand_score(reference, mine.predict(x)) > 0.95
