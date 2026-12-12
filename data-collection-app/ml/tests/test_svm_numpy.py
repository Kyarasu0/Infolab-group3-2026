"""NumPy だけで書いた SVM の検証(sklearn は、正解率を比べるテストの中だけで使う)"""
import numpy as np
import pytest

from models.svm.svm_classifier import SvmClassifier, kernel_matrix
from tests.synthetic_data import make_training_data


def make_blobs(centers, per_class=40, dim=4, seed=0, spread=1.0):
    rng = np.random.default_rng(seed)
    x = np.vstack([rng.normal(center, spread, (per_class, dim)) for center in centers])
    labels = np.array([name for name in "abcdefg"[:len(centers)] for _ in range(per_class)])
    return x, labels


def test_2クラスを分けられ_確率の合計は1():
    x, labels = make_blobs([0, 4])
    svm = SvmClassifier()
    svm.fit(x, labels)
    assert np.mean(np.array(svm.predict(x)) == labels) > 0.95
    for probability in svm.predict_proba(x[:5]):
        assert sum(probability.values()) == pytest.approx(1.0)
    description = svm.describe()
    assert description["classes"] == ["a", "b"]
    assert description["total_support_vectors"] > 0
    assert description["dual_coef_shape"][0] == 1


def test_3クラスを分けられ_確率の合計は1():
    x, labels = make_blobs([0, 5, -5])
    svm = SvmClassifier()
    svm.fit(x, labels)
    assert np.mean(np.array(svm.predict(x)) == labels) > 0.95
    probabilities = svm.predict_proba(x)
    assert all(sum(p.values()) == pytest.approx(1.0) for p in probabilities)
    # 確率が最大の状態が、判定と一致する
    assert [max(p, key=p.get) for p in probabilities] == svm.predict(x)
    assert sum(svm.describe()["support_vectors_per_class"].values()) == svm.describe()["total_support_vectors"]


def test_状態が1種類だけでも学習でき_その状態を返す():
    x = np.random.default_rng(0).normal(0, 1, (20, 4))
    svm = SvmClassifier()
    svm.fit(x, np.array(["fatigue"] * 20))
    assert svm.predict(x[:3]) == ["fatigue"] * 3
    assert svm.predict_proba(x[:2]) == [{"fatigue": 1.0}, {"fatigue": 1.0}]
    assert svm.describe()["classes"] == ["fatigue"] and "1種類" in svm.describe()["note"]


def test_1個しかないクラスがあっても学習でき_確率は判定した状態だけが1になる():
    rng = np.random.default_rng(0)
    x = np.vstack([rng.normal(0, 1, (5, 4)), rng.normal(6, 1, (1, 4)), rng.normal(-6, 1, (4, 4))])
    labels = np.array(["a"] * 5 + ["b"] + ["c"] * 4)
    svm = SvmClassifier()
    svm.fit(x, labels)
    assert svm.predict(x[:1]) == ["a"]
    assert svm.predict_proba(x[:1])[0] == {"a": 1.0, "b": 0.0, "c": 0.0}
    assert svm.describe()["total_support_vectors"] > 0


@pytest.mark.parametrize("labels_kind", ["single", "multi"])
def test_保存して読み込んでも同じ結果になる(tmp_path, labels_kind):
    x, labels = make_blobs([0, 5, -5])
    if labels_kind == "single":
        labels = np.array(["fatigue"] * len(labels))
    svm = SvmClassifier()
    svm.fit(x, labels)
    svm.save(tmp_path / "sub" / "svm.joblib")      # 拡張子は、呼び出し側が決めた名前のまま保存される
    assert (tmp_path / "sub" / "svm.joblib").exists()
    loaded = SvmClassifier.load(tmp_path / "sub" / "svm.joblib")
    assert loaded.predict(x) == svm.predict(x)
    assert loaded.predict_proba(x[:3]) == svm.predict_proba(x[:3])
    assert loaded.describe() == svm.describe()


@pytest.mark.parametrize("dim", [1, 3, 30])
def test_任意の次元数で動く(dim):
    x, labels = make_blobs([0, 4], dim=dim, spread=0.5)
    svm = SvmClassifier()
    svm.fit(x, labels)
    assert len(svm.predict(x)) == len(x)
    assert svm.describe()["input_dim"] == dim


@pytest.mark.parametrize("kernel", ["linear", "rbf", "poly", "sigmoid"])
def test_どのカーネルでも学習できる(kernel):
    x, labels = make_blobs([0, 4])
    svm = SvmClassifier({"kernel": kernel, "C": 1.0, "gamma": "scale", "class_weight": "balanced", "seed": 0})
    svm.fit(x, labels)
    assert len(svm.predict(x)) == len(x)
    assert kernel_matrix(x[:3], x[:5], kernel, 0.1).shape == (3, 5)


def test_sklearnのSVCと正解率がほぼ同じ():
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC

    data = make_training_data(8)
    # 通常・ストレス・疲労の3状態で、重なりのあるデータにする(分けやすすぎると差が出ない)
    rng = np.random.default_rng(1)
    x = np.vstack([data.normal_x[:100], data.labeled_x])
    labels = np.array(["normal"] * 100 + data.labels.tolist())
    x = x + rng.normal(0, 1.5, x.shape)
    x_train, x_test, y_train, y_test = train_test_split(x, labels, test_size=0.3, random_state=0, stratify=labels)

    params = {"kernel": "rbf", "C": 1.0, "gamma": "scale", "class_weight": "balanced", "seed": 0}
    mine = SvmClassifier(params)
    mine.fit(x_train, y_train)
    mine_accuracy = np.mean(np.array(mine.predict(x_test)) == y_test)

    reference = make_pipeline(StandardScaler(), SVC(kernel="rbf", C=1.0, gamma="scale", class_weight="balanced"))
    reference.fit(x_train, y_train)
    reference_accuracy = np.mean(reference.predict(x_test) == y_test)
    print(f"自作: {mine_accuracy:.3f} / sklearn SVC: {reference_accuracy:.3f}")
    assert abs(mine_accuracy - reference_accuracy) <= 0.05


def test_2クラスで_sklearnのSVCと同じサポートベクターの数になる():
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC

    x, labels = make_blobs([0, 2], per_class=60, spread=1.5)
    mine = SvmClassifier({"kernel": "rbf", "C": 1.0, "gamma": "scale", "class_weight": None, "seed": 0})
    mine.fit(x, labels)
    reference = make_pipeline(StandardScaler(), SVC(kernel="rbf", C=1.0, gamma="scale"))
    reference.fit(x, labels)
    print("サポートベクター数 自作:", mine.describe()["total_support_vectors"], "/ sklearn:", reference[-1].support_vectors_.shape[0])
    assert abs(mine.describe()["total_support_vectors"] - reference[-1].support_vectors_.shape[0]) <= 3
