"""ストレス/疲労などの状態を判定するSVM(NumPy だけで計算する。特徴量の次元数は自動で決まる)

- 境界(サポートベクターと重み)は、双対問題を SMO で解いて求める(`_solve_binary`)
- 3種類以上の状態は、「その状態 対 それ以外」を状態の数だけ学習する(一対他)
- 確率は、境界からの距離(決定値)を、プラットのシグモイドで確率に直して出す(`_fit_platt`)
"""
import json
from pathlib import Path

import numpy as np

from models.common import as_2d_array, load_json

DEFAULT_PARAMS_PATH = Path(__file__).with_name("svm.json")
TOLERANCE = 1e-3        # SMO を止める基準(最も違反しているペアの違反量が、これ未満なら止める)
TAU = 1e-12             # 分母が0以下になるときの代わりの値
POLY_DEGREE = 3         # poly カーネルの次数
COEF0 = 0.0             # poly / sigmoid カーネルの定数項
SUPPORT_EPSILON = 1e-8  # 重み α がこれより大きい点を、サポートベクターとする


# ---------------- カーネル ----------------
def resolve_gamma(gamma, scaled_x: np.ndarray) -> float:
    """gamma の指定("scale" / "auto" / 数値)を、数値にする"""
    # 1. scale: 1 / (特徴量数 × 全体の分散)、auto: 1 / 特徴量数
    feature_count = scaled_x.shape[1]
    if gamma == "scale":
        variance = scaled_x.var()
        return 1.0 / (feature_count * variance) if variance > 0 else 1.0
    if gamma == "auto":
        return 1.0 / feature_count
    return float(gamma)


def kernel_matrix(a: np.ndarray, b: np.ndarray, kernel: str, gamma: float) -> np.ndarray:
    """a の各行と b の各行の「近さ」(カーネル)を、(a の行数, b の行数) の行列で返す"""
    if kernel == "linear":
        # 1. 内積: a · b
        return a @ b.T
    if kernel == "rbf":
        # 1. 距離の二乗: |a - b|² = |a|² + |b|² - 2 a·b
        squared_distance = (a ** 2).sum(axis=1)[:, None] + (b ** 2).sum(axis=1)[None, :] - 2.0 * (a @ b.T)
        # 2. exp(-γ |a - b|²)(近いほど 1 に近く、遠いほど 0 に近い)。丸め誤差で負になった距離は 0 にする
        return np.exp(-gamma * np.maximum(squared_distance, 0.0))
    if kernel == "poly":
        return (gamma * (a @ b.T) + COEF0) ** POLY_DEGREE
    if kernel == "sigmoid":
        return np.tanh(gamma * (a @ b.T) + COEF0)
    raise ValueError(f"未対応のカーネルです: {kernel}")


# ---------------- 2値SVM(SMO) ----------------
def _solve_binary(kernel_values: np.ndarray, y: np.ndarray, upper: np.ndarray) -> tuple:
    """2値SVMの双対問題を SMO で解く。返す値は、重み α と、境界のずれ ρ

    解く問題: 次を最小にする α を探す(0 ≦ α_i ≦ C_i、Σ α_i y_i = 0)
        1/2 Σ_i Σ_j α_i α_j y_i y_j K(x_i, x_j) - Σ_i α_i
    判定: f(x) = Σ_i α_i y_i K(x_i, x) - ρ  (正なら +1 側、負なら -1 側)
    y は +1 / -1、upper は点ごとの C(class_weight 込み)
    """
    sample_count = len(y)
    diagonal = np.diag(kernel_values).copy()

    # 1. 初期値: 重みは全部 0。このとき勾配 G = Qα - 1 は、全部 -1(Q_ij = y_i y_j K_ij)
    alpha = np.zeros(sample_count)
    gradient = -np.ones(sample_count)

    for _ in range(max(10000, 100 * sample_count)):
        # 2. 動かせる点を分ける(α を増やせる点 / 減らせる点)
        can_increase = ((y == 1) & (alpha < upper)) | ((y == -1) & (alpha > 0))
        can_decrease = ((y == 1) & (alpha > 0)) | ((y == -1) & (alpha < upper))
        violation = -y * gradient    # 大きいほど「最適から遠い」ことを表す値

        # 3. ペアの片方 i: 増やせる点のうち、最も違反している点
        if not can_increase.any() or not can_decrease.any():
            break
        i = np.flatnonzero(can_increase)[np.argmax(violation[can_increase])]
        largest = violation[i]

        # 4. ペアのもう片方 j: 減らせる点のうち、目的関数を最も下げられる点(2次情報で選ぶ)
        gap = largest - violation                                  # i との違反量の差
        curvature = diagonal[i] + diagonal - 2.0 * kernel_values[i]    # K_ii + K_jj - 2 K_ij
        curvature = np.where(curvature <= 0, TAU, curvature)
        candidates = can_decrease & (gap > 0)
        # 4-1. 最も違反しているペアの違反量が小さければ、最適に着いたので止める
        if not candidates.any() or gap[candidates].max() < TOLERANCE:
            break
        decrease = np.where(candidates, -(gap ** 2) / curvature, np.inf)
        j = int(np.argmin(decrease))

        # 5. 2点だけを動かす(Σ α_i y_i = 0 を保つため、2点は連動して動く)
        old_i, old_j = alpha[i], alpha[j]
        if y[i] != y[j]:
            # 5-1. ラベルが違う: α_i - α_j が一定。最適な動かす量 delta を、1次元の2次関数の頂点として求める
            quad = max(diagonal[i] + diagonal[j] + 2.0 * kernel_values[i, j], TAU)
            delta = (-gradient[i] - gradient[j]) / quad
            diff = alpha[i] - alpha[j]
            alpha[i] += delta
            alpha[j] += delta
            # 5-2. 0 ≦ α ≦ C の範囲からはみ出したら、はみ出さない位置まで戻す
            if diff > 0:
                if alpha[j] < 0:
                    alpha[j], alpha[i] = 0.0, diff
            elif alpha[i] < 0:
                alpha[i], alpha[j] = 0.0, -diff
            if diff > upper[i] - upper[j]:
                if alpha[i] > upper[i]:
                    alpha[i], alpha[j] = upper[i], upper[i] - diff
            elif alpha[j] > upper[j]:
                alpha[j], alpha[i] = upper[j], upper[j] + diff
        else:
            # 5-1. ラベルが同じ: α_i + α_j が一定
            quad = max(diagonal[i] + diagonal[j] - 2.0 * kernel_values[i, j], TAU)
            delta = (gradient[i] - gradient[j]) / quad
            total = alpha[i] + alpha[j]
            alpha[i] -= delta
            alpha[j] += delta
            # 5-2. 範囲からはみ出したら戻す
            if total > upper[i]:
                if alpha[i] > upper[i]:
                    alpha[i], alpha[j] = upper[i], total - upper[i]
            elif alpha[j] < 0:
                alpha[j], alpha[i] = 0.0, total
            if total > upper[j]:
                if alpha[j] > upper[j]:
                    alpha[j], alpha[i] = upper[j], total - upper[j]
            elif alpha[i] < 0:
                alpha[i], alpha[j] = 0.0, total

        # 6. 勾配を、動かした2点の分だけ更新する: G += Q[:, i] Δα_i + Q[:, j] Δα_j
        gradient += y * (y[i] * kernel_values[:, i]) * (alpha[i] - old_i)
        gradient += y * (y[j] * kernel_values[:, j]) * (alpha[j] - old_j)

    # 7. 境界のずれ ρ を求める
    # 7-1. 0 < α < C(境界ちょうどの点)では y·G = ρ になるので、その平均を使う
    y_gradient = y * gradient
    at_upper = alpha >= upper
    at_lower = alpha <= 0
    free = ~at_upper & ~at_lower
    if free.any():
        rho = y_gradient[free].mean()
    else:
        # 7-2. 境界ちょうどの点が無いときは、ρ の取りうる範囲の真ん中にする
        upper_side = ((at_upper & (y == -1)) | (at_lower & (y == 1)))
        lower_side = ((at_upper & (y == 1)) | (at_lower & (y == -1)))
        high = y_gradient[upper_side].min() if upper_side.any() else 0.0
        low = y_gradient[lower_side].max() if lower_side.any() else 0.0
        rho = (high + low) / 2.0
    return alpha, float(rho)


def _balanced_upper(y: np.ndarray, c: float, balanced: bool) -> np.ndarray:
    """点ごとの C。balanced なら、少ない側の C を大きくする(重み = 件数 / (2 × 側の件数))"""
    upper = np.full(len(y), float(c))
    if balanced:
        for side in (1, -1):
            upper[y == side] *= len(y) / (2.0 * (y == side).sum())
    return upper


# ---------------- 確率への較正(プラット) ----------------
def _fit_platt(decision: np.ndarray, is_positive: np.ndarray) -> tuple:
    """決定値 f から確率 p = 1 / (1 + exp(A f + B)) を作る A, B を、ニュートン法で求める"""
    # 1. 目標の確率(0 / 1 そのままだと過学習するので、少しだけ内側にする)
    positive_count = int(is_positive.sum())
    negative_count = len(is_positive) - positive_count
    target = np.where(is_positive, (positive_count + 1.0) / (positive_count + 2.0), 1.0 / (negative_count + 2.0))

    def loss(a, b):
        z = a * decision + b
        return float((target * z + np.logaddexp(0.0, -z)).sum())

    # 2. A, B を初期化する
    a, b = 0.0, float(np.log((negative_count + 1.0) / (positive_count + 1.0)))
    current = loss(a, b)
    for _ in range(100):
        # 3. 勾配とヘッセ行列を求める(p = 1/(1+exp(z)) を、あふれないように logaddexp で計算する)
        z = a * decision + b
        p = np.exp(-np.logaddexp(0.0, z))
        d1 = target - p
        d2 = p * (1.0 - p)
        g1, g2 = (d1 * decision).sum(), d1.sum()
        h11 = (decision ** 2 * d2).sum() + 1e-12
        h22 = d2.sum() + 1e-12
        h21 = (decision * d2).sum()
        if abs(g1) < 1e-5 and abs(g2) < 1e-5:
            break

        # 4. ニュートン法の向き: H d = -g を解く
        det = h11 * h22 - h21 ** 2
        step_a = -(h22 * g1 - h21 * g2) / det
        step_b = -(-h21 * g1 + h11 * g2) / det
        slope = g1 * step_a + g2 * step_b

        # 5. 損失が十分に下がるまで、歩幅を半分にしていく
        step = 1.0
        while step >= 1e-10:
            new_loss = loss(a + step * step_a, b + step * step_b)
            if new_loss < current + 1e-4 * step * slope:
                a, b, current = a + step * step_a, b + step * step_b, new_loss
                break
            step /= 2.0
        else:
            break
    return float(a), float(b)


def _platt_probability(decision: np.ndarray, a: float, b: float) -> np.ndarray:
    return np.exp(-np.logaddexp(0.0, a * decision + b))


class SvmClassifier:
    def __init__(self, params: dict = None):
        # 1. 引数が無ければ、既定のJSONを使う
        self.params = params or load_json(DEFAULT_PARAMS_PATH)
        self.single_class = None   # 学習データに状態が1種類しかないときの、その状態(SVM は2種類以上が要るので、いつもその状態を返す)
        self.classes = None
        self.mean = self.std = None
        self.gamma = None
        self.support_vectors = None    # (サポートベクター数, 特徴量数)。標準化した値
        self.support_labels = None     # サポートベクターが、どの状態の点か
        self.dual_coef = None          # (モデル数, サポートベクター数)。α × y
        self.intercepts = None         # モデルごとの ρ
        self.platt = None              # モデルごとの (A, B)。較正できなかったときは None

    # ---------------- 学習 ----------------
    def fit(self, features, labels) -> None:
        # 0. 状態が1種類だけだと、SVM は学習できない(境界を引く相手がいない)。そのときは、その状態をいつも返す
        labels = np.array([str(label) for label in labels])
        self.classes = sorted(set(labels.tolist()))
        if len(self.classes) == 1:
            self.single_class = self.classes[0]
            self.support_vectors = self.dual_coef = self.intercepts = self.platt = None
            return
        self.single_class = None

        # 1. 標準化する(特徴量ごとに、平均0・標準偏差1。判定のときにも同じ値を使うので保存する)
        x = as_2d_array(features)
        self.mean = x.mean(axis=0)
        self.std = np.where(x.std(axis=0) < 1e-8, 1.0, x.std(axis=0))
        scaled_x = (x - self.mean) / self.std

        # 2. カーネル行列(全点どうしの近さ)を、一度だけ計算する
        self.gamma = resolve_gamma(self.params["gamma"], scaled_x)
        kernel_values = kernel_matrix(scaled_x, scaled_x, self.params["kernel"], self.gamma)

        # 3. 状態の数だけ、「その状態 対 それ以外」の2値SVMを学習する(2種類のときは、1つで足りる)
        model_classes = self.classes[1:] if len(self.classes) == 2 else self.classes
        models = [self._train_one_vs_rest(kernel_values, labels, state, np.arange(len(labels)))
                  for state in model_classes]

        # 4. 重みが0でない点だけを、サポートベクターとして残す(どれか1つのモデルでも使われた点)
        alphas_y = np.vstack([alpha * self._signs(labels, state) for (alpha, _), state in zip(models, model_classes)])
        is_support = (np.abs(alphas_y) > SUPPORT_EPSILON).any(axis=0)
        self.support_vectors = scaled_x[is_support]
        self.support_labels = labels[is_support]
        self.dual_coef = alphas_y[:, is_support]
        self.intercepts = np.array([rho for _, rho in models])

        # 5. 確率に直す変換(プラット)を学習する。どれかの状態が1個しかないと較正できないので、そのときは行わない
        counts = [(labels == state).sum() for state in self.classes]
        if min(counts) < 2:
            self.platt = None
            return
        self.platt = self._calibrate(kernel_values, labels, model_classes, min(5, min(counts)))

    def _signs(self, labels: np.ndarray, state: str) -> np.ndarray:
        """「その状態」なら +1、それ以外なら -1"""
        return np.where(labels == state, 1.0, -1.0)

    def _train_one_vs_rest(self, kernel_values: np.ndarray, labels: np.ndarray, state: str, rows: np.ndarray) -> tuple:
        """rows の点だけで、「state 対 それ以外」を学習し、(α, ρ) を返す"""
        y = self._signs(labels[rows], state)
        upper = _balanced_upper(y, self.params["C"], self.params["class_weight"] == "balanced")
        return _solve_binary(kernel_values[np.ix_(rows, rows)], y, upper)

    def _calibrate(self, kernel_values: np.ndarray, labels: np.ndarray, model_classes: list, fold_count: int) -> list:
        # 1. 状態ごとに、点を分割数 fold_count 個の組に振り分ける(どの組にも、各状態がほぼ同じ割合で入る)
        rng = np.random.default_rng(self.params["seed"])
        fold_of = np.zeros(len(labels), dtype=int)
        for state in self.classes:
            rows = rng.permutation(np.flatnonzero(labels == state))
            fold_of[rows] = np.arange(len(rows)) % fold_count

        # 2. 組ごとに、その組を除いて学習し、除いた組の決定値を求める(学習に使っていない点の決定値が要るため)
        out_of_fold = np.zeros((len(labels), len(model_classes)))
        for fold in range(fold_count):
            train_rows = np.flatnonzero(fold_of != fold)
            test_rows = np.flatnonzero(fold_of == fold)
            for column, state in enumerate(model_classes):
                alpha, rho = self._train_one_vs_rest(kernel_values, labels, state, train_rows)
                y = self._signs(labels[train_rows], state)
                out_of_fold[test_rows, column] = kernel_values[np.ix_(test_rows, train_rows)] @ (alpha * y) - rho

        # 3. モデルごとに、決定値 → 確率の変換 (A, B) を求める
        return [_fit_platt(out_of_fold[:, column], labels == state) for column, state in enumerate(model_classes)]

    # ---------------- 予測 ----------------
    def _decision_values(self, features) -> np.ndarray:
        """モデルごとの決定値 f(x) = Σ α y K(x_sv, x) - ρ を返す(サンプル数, モデル数)"""
        # 1. 学習時の平均・標準偏差で標準化する
        scaled_x = (as_2d_array(features) - self.mean) / self.std
        # 2. サポートベクターとの近さ(カーネル)を求め、重み α y を掛けて足し、ρ を引く
        kernel_values = kernel_matrix(scaled_x, self.support_vectors, self.params["kernel"], self.gamma)
        return kernel_values @ self.dual_coef.T - self.intercepts

    def _probabilities(self, decision: np.ndarray) -> np.ndarray:
        """決定値から、状態ごとの確率(サンプル数, 状態数)を求める。較正していないときは None"""
        if self.platt is None:
            return None
        # 1. モデルごとに、決定値を確率に直す
        per_model = np.column_stack([_platt_probability(decision[:, column], a, b)
                                     for column, (a, b) in enumerate(self.platt)])
        # 2. 2種類なら、もう片方は 1 - p。3種類以上なら、合計が 1 になるよう割る
        if len(self.classes) == 2:
            return np.column_stack([1.0 - per_model[:, 0], per_model[:, 0]])
        total = per_model.sum(axis=1, keepdims=True)
        return np.where(total > 0, per_model / np.maximum(total, TAU), 1.0 / len(self.classes))

    def _class_scores(self, decision: np.ndarray) -> np.ndarray:
        """状態ごとの決定値(サンプル数, 状態数)。2種類のときは、片方が符号反転になる"""
        return np.column_stack([-decision[:, 0], decision[:, 0]]) if len(self.classes) == 2 else decision

    def predict(self, features) -> list:
        if self.single_class is not None:
            return [self.single_class] * len(as_2d_array(features))
        # 1. 確率があるときは確率が最大の状態、無いときは決定値が最大の状態を返す
        decision = self._decision_values(features)
        probabilities = self._probabilities(decision)
        scores = probabilities if probabilities is not None else self._class_scores(decision)
        return [self.classes[index] for index in scores.argmax(axis=1)]

    def predict_proba(self, features) -> list:
        # 1. クラスごとの確率を、サンプルごとの辞書にして返す(較正なしのときは、判定した状態が 1、ほかが 0)
        x = as_2d_array(features)
        if self.single_class is not None:
            return [{self.single_class: 1.0} for _ in range(len(x))]
        probabilities = self._probabilities(self._decision_values(x))
        if probabilities is None:
            return [{label: 1.0 if label == predicted else 0.0 for label in self.classes} for predicted in self.predict(x)]
        return [{label: float(value) for label, value in zip(self.classes, row)} for row in probabilities]

    # ---------------- 説明・保存 ----------------
    def describe(self) -> dict:
        """サポートベクターの数など、学習結果の構成を返す"""
        if self.single_class is not None:
            return {"model": "svm", "input_dim": None, "classes": [self.single_class], "support_vectors_per_class": {self.single_class: 0},
                    "total_support_vectors": 0, "support_vectors_shape": [0, 0], "dual_coef_shape": [0, 0], "hyperparameters": self.params,
                    "note": f"状態が {self.single_class} の1種類だけなので、SVM は学習せず、いつも {self.single_class} を返します"}
        return {
            "model": "svm",
            "input_dim": int(self.support_vectors.shape[1]),
            "classes": list(self.classes),
            "support_vectors_per_class": {state: int((self.support_labels == state).sum()) for state in self.classes},
            "total_support_vectors": int(self.support_vectors.shape[0]),
            "support_vectors_shape": list(self.support_vectors.shape),
            "dual_coef_shape": list(self.dual_coef.shape),
            "hyperparameters": self.params,
        }

    def save(self, file_path) -> None:
        # 1. 配列と、JSON文字列にした設定を、1つの .npz に書く(pickle は使わない)
        Path(file_path).parent.mkdir(parents=True, exist_ok=True)
        saved = {"params": np.array(json.dumps(self.params, ensure_ascii=False)),
                 "classes": np.array(self.classes),
                 "single_class": np.array(self.single_class or "")}
        if self.single_class is None:
            saved.update(mean=self.mean, std=self.std, gamma=np.array(self.gamma),
                         support_vectors=self.support_vectors, support_labels=self.support_labels,
                         dual_coef=self.dual_coef, intercepts=self.intercepts,
                         platt=np.array(self.platt) if self.platt is not None else np.zeros((0, 2)))
        with open(file_path, "wb") as file:     # ファイル名に .npz を勝手に足されないよう、開いたファイルに書く
            np.savez(file, **saved)

    @classmethod
    def load(cls, file_path) -> "SvmClassifier":
        with np.load(file_path, allow_pickle=False) as saved:
            model = cls(json.loads(str(saved["params"])))
            model.classes = [str(state) for state in saved["classes"]]
            single_class = str(saved["single_class"])
            if single_class:
                model.single_class = single_class
                return model
            model.mean, model.std, model.gamma = saved["mean"], saved["std"], float(saved["gamma"])
            model.support_vectors, model.dual_coef, model.intercepts = saved["support_vectors"], saved["dual_coef"], saved["intercepts"]
            model.support_labels = np.array([str(state) for state in saved["support_labels"]])
            model.platt = [tuple(row) for row in saved["platt"]] if len(saved["platt"]) else None
        return model
