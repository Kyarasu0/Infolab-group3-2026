"""サブタイプ(ストレス・疲労の種類)を分けるクラスタリング(ウォード法 / KMeans / GMM)

scikit-learn は使わず、NumPy だけで計算する(NumPy は、書いた計算を速くするためだけに使う)。
どの手法も、標準化した空間で学習し、「各クラスタの中心」を持つ。
  - ウォード法 / KMeans: 新しいデータは、いちばん近い中心に割り当てる
  - GMM: 新しいデータは、いちばん所属確率が高いガウス分布に割り当てる
"""
import json
from pathlib import Path

import numpy as np

from models.common import as_2d_array, load_json

DEFAULT_PARAMS_PATH = Path(__file__).with_name("clustering.json")

KMEANS_RUNS = 10          # KMeans を、初期値を変えて何回やり直すか(いちばん良い結果を採用する)
KMEANS_MAX_ITER = 300     # Lloyd 法の繰り返しの上限
KMEANS_TOLERANCE = 1e-6   # 中心の動きがこれより小さくなったら、収束とみなす
GMM_MAX_ITER = 100        # EM 法の繰り返しの上限
GMM_TOLERANCE = 1e-3      # 対数尤度の平均の増え方がこれより小さくなったら、収束とみなす
GMM_REG_COVAR = 1e-6      # 共分散の対角に足す、数値を安定させるための小さな値
GMM_RUNS = 5              # EM 法を、k-means の初期値を変えて何回やり直すか(対数尤度が最大の結果を採用する)


# ---------------- ウォード法 ----------------
def ward_labels(x: np.ndarray, n_clusters: int) -> np.ndarray:
    """ウォード法(凝集型階層クラスタリング)で、n_clusters 個に分けたラベルを返す

    最初は1点が1クラスタ。「くっつけたときの、クラスタ内の二乗和の増え方」が最小の2つを、n_clusters 個になるまで併合する。
      増え方 Δ(A,B) = n_A n_B / (n_A + n_B) × |中心A − 中心B|²
    併合のたびに距離を計算し直さず、ランス・ウィリアムズの更新式で、併合後の Δ を求める。
      Δ(K, A∪B) = ((n_K+n_A) Δ(K,A) + (n_K+n_B) Δ(K,B) − n_K Δ(A,B)) / (n_K+n_A+n_B)
    """
    n_samples = len(x)

    # 1. 準備: 1点ずつを1クラスタとして、Δ の表を作る(点どうしの Δ は 0.5 × 距離の二乗)
    sizes = np.ones(n_samples)
    squared_distance = ((x[:, None, :] - x[None, :, :]) ** 2).sum(axis=2)
    delta = 0.5 * squared_distance
    np.fill_diagonal(delta, np.inf)               # 自分自身とは併合しない
    members = [[index] for index in range(n_samples)]   # 各クラスタに入っている点の番号
    alive = np.ones(n_samples, dtype=bool)        # まだ併合されずに残っているクラスタ

    # 2. n_clusters 個になるまで、いちばん Δ が小さい2つを併合する
    for _ in range(n_samples - n_clusters):
        # 2-1. Δ が最小の組 (a, b) を探す
        flat_index = np.argmin(delta)
        a, b = divmod(flat_index, n_samples)

        # 2-2. 更新式で、併合後のクラスタ(a に入れる)と、ほかのクラスタとの Δ を求める
        n_a, n_b, n_k = sizes[a], sizes[b], sizes
        merged = ((n_k + n_a) * delta[a] + (n_k + n_b) * delta[b] - n_k * delta[a, b]) / (n_k + n_a + n_b)
        delta[a, :] = merged
        delta[:, a] = merged
        delta[a, a] = np.inf

        # 2-3. b を消して、a に点とサイズをまとめる
        delta[b, :] = np.inf
        delta[:, b] = np.inf
        members[a] = members[a] + members[b]
        sizes[a] = n_a + n_b
        alive[b] = False

    # 3. 残ったクラスタに、0 から順に番号を振る
    labels = np.zeros(n_samples, dtype=int)
    for cluster_number, cluster_index in enumerate(np.flatnonzero(alive)):
        labels[members[cluster_index]] = cluster_number
    return labels


def centers_from_labels(x: np.ndarray, labels: np.ndarray, n_clusters: int) -> np.ndarray:
    """ラベルごとの平均(= クラスタの中心)を求める"""
    return np.vstack([x[labels == cluster].mean(axis=0) for cluster in range(n_clusters)])


# ---------------- KMeans ----------------
def squared_distances_to_centers(x: np.ndarray, centers: np.ndarray) -> np.ndarray:
    """(サンプル数, クラスタ数) の、中心までの距離の二乗"""
    return ((x[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)


def kmeans_plus_plus_init(x: np.ndarray, n_clusters: int, rng: np.random.Generator) -> np.ndarray:
    """k-means++: 最初の中心はランダム、次からは「既存の中心から遠い点ほど選ばれやすい」ように選ぶ"""
    # 1. 最初の中心を、ランダムに1点選ぶ
    centers = [x[rng.integers(len(x))]]

    # 2. 残りの中心を、既存の中心までの距離の二乗に比例した確率で選ぶ
    for _ in range(n_clusters - 1):
        # 2-1. 各点から、いちばん近い既存の中心までの距離の二乗
        nearest = squared_distances_to_centers(x, np.array(centers)).min(axis=1)
        # 2-2. 全部の点が中心と重なっているときは、一様な確率にする
        total = nearest.sum()
        probabilities = nearest / total if total > 0 else np.full(len(x), 1.0 / len(x))
        centers.append(x[rng.choice(len(x), p=probabilities)])
    return np.array(centers)


def kmeans_once(x: np.ndarray, n_clusters: int, rng: np.random.Generator) -> tuple:
    """Lloyd 法を1回やる。(中心, ラベル, 慣性)を返す。慣性 = 各点から自分の中心までの距離の二乗の合計"""
    # 1. k-means++ で、中心の初期値を決める
    centers = kmeans_plus_plus_init(x, n_clusters, rng)

    for _ in range(KMEANS_MAX_ITER):
        # 2. 割り当て: 各点を、いちばん近い中心に割り当てる
        distances = squared_distances_to_centers(x, centers)
        labels = distances.argmin(axis=1)

        # 3. 更新: 各中心を、割り当てられた点の平均に動かす
        new_centers = centers.copy()
        for cluster in range(n_clusters):
            assigned = x[labels == cluster]
            if len(assigned) > 0:
                new_centers[cluster] = assigned.mean(axis=0)
            else:
                # 3-1. 1点も割り当てられなかった中心は、自分の中心からいちばん遠い点に移す
                own_distance = distances[np.arange(len(x)), labels]
                new_centers[cluster] = x[own_distance.argmax()]

        # 4. 中心がほとんど動かなくなったら、終わる
        shift = ((new_centers - centers) ** 2).sum()
        centers = new_centers
        if shift < KMEANS_TOLERANCE:
            break

    # 5. 最終の中心で、もう一度割り当てて、慣性を求める
    distances = squared_distances_to_centers(x, centers)
    labels = distances.argmin(axis=1)
    inertia = float(distances[np.arange(len(x)), labels].sum())
    return centers, labels, inertia


def kmeans(x: np.ndarray, n_clusters: int, rng: np.random.Generator, n_runs: int = KMEANS_RUNS) -> tuple:
    """初期値を変えて n_runs 回やり、慣性がいちばん小さい結果を返す。(中心, ラベル)"""
    best = None
    for _ in range(n_runs):
        centers, labels, inertia = kmeans_once(x, n_clusters, rng)
        if best is None or inertia < best[2]:
            best = (centers, labels, inertia)
    return best[0], best[1]


# ---------------- GMM(混合ガウス分布) ----------------
def gmm_log_weighted_probability(x: np.ndarray, weights: np.ndarray, centers: np.ndarray,
                                 covariances: np.ndarray) -> np.ndarray:
    """(サンプル数, 成分数) の log( 重み_k × N(x | 中心_k, 共分散_k) )

    log N(x | μ, Σ) = −0.5 × ( D log(2π) + log|Σ| + (x−μ)ᵀ Σ⁻¹ (x−μ) )
    Σ = L Lᵀ(コレスキー分解)にして、log|Σ| = 2 Σ log(Lの対角)、(x−μ)ᵀΣ⁻¹(x−μ) = |L⁻¹(x−μ)|² で求める。
    """
    n_samples, n_features = x.shape
    result = np.zeros((n_samples, len(weights)))
    for component in range(len(weights)):
        # 1. 共分散をコレスキー分解する
        lower = np.linalg.cholesky(covariances[component])
        # 2. log|Σ|
        log_det = 2.0 * np.log(np.diag(lower)).sum()
        # 3. マハラノビス距離の二乗(L⁻¹ (x−μ) の二乗和)
        solved = np.linalg.solve(lower, (x - centers[component]).T)
        mahalanobis = (solved ** 2).sum(axis=0)
        # 4. 対数密度 + log(重み)
        log_density = -0.5 * (n_features * np.log(2 * np.pi) + log_det + mahalanobis)
        result[:, component] = np.log(weights[component]) + log_density
    return result


def log_sum_exp(values: np.ndarray) -> np.ndarray:
    """行ごとの log( Σ exp(値) )。最大値を引いてから exp して、あふれを防ぐ"""
    maximum = values.max(axis=1, keepdims=True)
    return (maximum + np.log(np.exp(values - maximum).sum(axis=1, keepdims=True)))[:, 0]


def gmm_m_step(x: np.ndarray, responsibilities: np.ndarray) -> tuple:
    """M ステップ: 所属確率(責任度)から、重み・中心・共分散を求め直す"""
    n_samples, n_features = x.shape
    # 1. 各成分が受け持つ点の数(の合計)
    counts = responsibilities.sum(axis=0) + 10 * np.finfo(float).eps
    # 2. 重み = 受け持つ割合
    weights = counts / n_samples
    # 3. 中心 = 責任度で重み付けした平均
    centers = (responsibilities.T @ x) / counts[:, None]
    # 4. 共分散 = 責任度で重み付けした (x−μ)(x−μ)ᵀ の平均 + 対角に小さな値
    covariances = np.zeros((len(counts), n_features, n_features))
    for component in range(len(counts)):
        diff = x - centers[component]
        covariances[component] = (responsibilities[:, component, None] * diff).T @ diff / counts[component]
        covariances[component] += GMM_REG_COVAR * np.eye(n_features)
    return weights, centers, covariances


def gmm_once(x: np.ndarray, n_clusters: int, rng: np.random.Generator) -> tuple:
    """EM 法を1回やる。(重み, 中心, 共分散, 対数尤度の平均)を返す"""
    # 1. k-means(1回)の結果を、最初の所属にする
    _, labels = kmeans(x, n_clusters, rng, n_runs=1)
    responsibilities = np.zeros((len(x), n_clusters))
    responsibilities[np.arange(len(x)), labels] = 1.0
    weights, centers, covariances = gmm_m_step(x, responsibilities)

    previous_likelihood = -np.inf
    mean_likelihood = -np.inf
    for _ in range(GMM_MAX_ITER):
        # 2. E ステップ: 各点が各成分に所属する確率(責任度)を求める
        log_weighted = gmm_log_weighted_probability(x, weights, centers, covariances)
        log_likelihood_per_sample = log_sum_exp(log_weighted)
        responsibilities = np.exp(log_weighted - log_likelihood_per_sample[:, None])

        # 3. M ステップ: 責任度から、重み・中心・共分散を求め直す
        weights, centers, covariances = gmm_m_step(x, responsibilities)

        # 4. 対数尤度の平均がほとんど増えなくなったら、終わる
        mean_likelihood = log_likelihood_per_sample.mean()
        if abs(mean_likelihood - previous_likelihood) < GMM_TOLERANCE:
            break
        previous_likelihood = mean_likelihood

    # 5. 最終の重み・中心・共分散での、対数尤度の平均を求める(やり直しの結果を比べるため)
    final_likelihood = log_sum_exp(gmm_log_weighted_probability(x, weights, centers, covariances)).mean()
    return weights, centers, covariances, final_likelihood


def gmm(x: np.ndarray, n_clusters: int, rng: np.random.Generator) -> tuple:
    """初期値を変えて GMM_RUNS 回やり、対数尤度がいちばん大きい結果を返す。(重み, 中心, 共分散)"""
    best = None
    for _ in range(GMM_RUNS):
        result = gmm_once(x, n_clusters, rng)
        if best is None or result[3] > best[3]:
            best = result
    return best[0], best[1], best[2]


# ---------------- モデル ----------------
class ClusteringModel:
    def __init__(self, params: dict = None):
        # 1. 引数が無ければ、既定のJSONを使う
        self.params = params or load_json(DEFAULT_PARAMS_PATH)
        self.mean = None          # 標準化の平均(判定のときにも使う)
        self.std = None           # 標準化の標準偏差
        self.centers = None       # 標準化した空間での、各クラスタの中心 (クラスタ数, 特徴量数)
        self.weights = None       # GMM のときだけ: 各成分の重み
        self.covariances = None   # GMM のときだけ: 各成分の共分散

    def fit(self, features) -> None:
        # 1. 入力を2次元にそろえ、サンプル数より多いクラスタは作れないので、数を収める
        x = as_2d_array(features)
        n_clusters = max(1, min(self.params["n_clusters"], len(x)))

        # 2. 標準化する(特徴量ごとに平均0・標準偏差1。標準偏差がほぼ0なら1にして、0割りを防ぐ)
        self.mean = x.mean(axis=0)
        self.std = np.where(x.std(axis=0) < 1e-8, 1.0, x.std(axis=0))
        scaled = (x - self.mean) / self.std
        rng = np.random.default_rng(self.params["seed"])
        self.weights = self.covariances = None

        # 3. 選ばれた手法で、各クラスタの中心を求める
        method = self.params["method"]
        if method == "ward":
            # 3-1. ウォード法で分け、各クラスタの平均を中心にする(1クラスタなら、全部同じクラスタ)
            labels = np.zeros(len(scaled), dtype=int) if n_clusters == 1 else ward_labels(scaled, n_clusters)
            self.centers = centers_from_labels(scaled, labels, n_clusters)
        elif method == "kmeans":
            self.centers, _ = kmeans(scaled, n_clusters, rng)
        elif method == "gmm":
            self.weights, self.centers, self.covariances = gmm(scaled, n_clusters, rng)
        else:
            raise ValueError(f"未対応の手法です: {method}")

    def predict(self, features) -> list:
        # 1. 学習時の平均・標準偏差で標準化する
        scaled = (as_2d_array(features) - self.mean) / self.std

        # 2. GMM は、重み付きの密度がいちばん高い成分へ。それ以外は、いちばん近い中心へ割り当てる
        if self.covariances is not None:
            scores = gmm_log_weighted_probability(scaled, self.weights, self.centers, self.covariances)
            labels = scores.argmax(axis=1)
        else:
            labels = squared_distances_to_centers(scaled, self.centers).argmin(axis=1)
        return [int(label) for label in labels]

    def describe(self) -> dict:
        """クラスタ数と、各クラスタの中心の形を返す"""
        return {
            "model": "clustering",
            "method": self.params["method"],
            "input_dim": int(self.centers.shape[1]),
            "cluster_count": int(self.centers.shape[0]),
            "centers_shape": list(self.centers.shape),
            "hyperparameters": self.params,
        }

    def save(self, file_path) -> None:
        # 1. 保存先フォルダが無ければ作る
        Path(file_path).parent.mkdir(parents=True, exist_ok=True)

        # 2. 配列とパラメータ(JSONの文字列)を1つのファイルに書く(GMMでないときの重み・共分散は、空の配列)
        # (ファイルを開いて渡すのは、拡張子が .npz でなくても、渡した名前のまま保存するため)
        with open(file_path, "wb") as saved_file:
            np.savez(
                saved_file,
                params=np.array(json.dumps(self.params)),
                mean=self.mean,
                std=self.std,
                centers=self.centers,
                weights=np.array([]) if self.weights is None else self.weights,
                covariances=np.array([]) if self.covariances is None else self.covariances,
            )

    @classmethod
    def load(cls, file_path) -> "ClusteringModel":
        # 1. 配列とパラメータを読み、同じ状態のモデルを作る(pickle は使わない)
        with np.load(file_path, allow_pickle=False) as saved:
            model = cls(json.loads(str(saved["params"])))
            model.mean = saved["mean"]
            model.std = saved["std"]
            model.centers = saved["centers"]
            if saved["covariances"].size > 0:
                model.weights = saved["weights"]
                model.covariances = saved["covariances"]
        return model
