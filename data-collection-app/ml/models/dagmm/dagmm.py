"""DAGMM(Deep Autoencoding Gaussian Mixture Model): 教師なしの異常検知

通常時のデータだけを学習する(答えの疲労・ストレスは使わない)。
  1. 圧縮ネットワーク(オートエンコーダー): 入力 x を z_c に圧縮し、x' に復元する
  2. 再構成の特徴 z_r: 相対ユークリッド距離と、コサイン類似度(元論文)に、誤差の大きさ log(1+MSE) を足したもの(この実装での拡張。
     足さないと、通常と同じ向きに大きくずれたデータを、見逃しやすかった)。z = [z_c, z_r]
  3. 推定ネットワーク: z から、各ガウス分布への所属の確率 γ を出す
  4. 混合ガウス分布(GMM): γ から φ・μ・Σ を求め、z のエネルギー E(z) = -log Σ_k φ_k N(z | μ_k, Σ_k) を測る
損失 = 再構成誤差 + λ1 × エネルギーの平均 + λ2 × 共分散の対角の逆数の和。エネルギーが大きいほど異常。

NumPy だけで書いてある。順伝播も、連鎖律による逆伝播(勾配)も、Adam による更新も、このファイルの中で計算する。
(圧縮ネットワークの層・Adam は models/autoencoder/autoencoder.py の部品を使う。
 np.linalg.inv / slogdet は行列の逆行列と行列式を速く求めるだけで、式は自分で書いている)
勾配が正しいことは、tests/test_dagmm_gradients.py で数値微分と比べて確かめている。
"""
from pathlib import Path

import numpy as np

from models.autoencoder.autoencoder import (
    Adam, backward, build_layer_sizes, forward, gradient_arrays, init_network, parameter_arrays,
)
from models.common import as_2d_array, load_json, save_json

DEFAULT_PARAMS_PATH = Path(__file__).with_name("dagmm.json")
JITTER = 1e-3        # 共分散の対角に足す、数値を安定させるための小さな値
EPSILON = 1e-8
CLIP_NORM = 5.0      # 勾配全体の大きさ(ノルム)の上限。これを超えたら、向きを保ったまま縮める


# ---------------- 推定ネットワーク(全結合 → tanh → 全結合 → softmax) ----------------
def _init_estimator(z_dim: int, hidden: int, n_components: int, rng: np.random.Generator) -> list:
    """重みは平均0・標準偏差 sqrt(1 / 入力の次元) の正規乱数、偏りは 0 から始める(tanh 向き)"""
    estimator = []
    for input_dim, output_dim in ((z_dim, hidden), (hidden, n_components)):
        estimator.append({"weight": rng.normal(0.0, np.sqrt(1.0 / input_dim), size=(output_dim, input_dim)),
                          "bias": np.zeros(output_dim)})
    return estimator


def _estimate(estimator: list, z: np.ndarray) -> tuple:
    """z から、各ガウス分布への所属確率 γ(行ごとに足して 1)を出す。tanh の出力も返す(逆伝播で使う)"""
    first, second = estimator
    # 1. 1層目: a = tanh(z W1^T + b1)
    activation = np.tanh(z @ first["weight"].T + first["bias"])
    # 2. 2層目: o = a W2^T + b2
    logits = activation @ second["weight"].T + second["bias"]
    # 3. softmax: γ_k = exp(o_k) / Σ_j exp(o_j)(最大値を引いておくと、exp が大きくなりすぎない)
    exponent = np.exp(logits - logits.max(axis=1, keepdims=True))
    return exponent / exponent.sum(axis=1, keepdims=True), activation


def _estimate_backward(estimator: list, z: np.ndarray, activation: np.ndarray, gamma: np.ndarray,
                       grad_gamma: np.ndarray) -> tuple:
    """推定ネットワークの逆伝播。γ の勾配から、重み・偏りの勾配と、z の勾配を求める"""
    first, second = estimator
    # 1. softmax の微分: dL/do_k = γ_k (dL/dγ_k - Σ_j γ_j dL/dγ_j)
    grad_logits = gamma * (grad_gamma - (gamma * grad_gamma).sum(axis=1, keepdims=True))
    # 2. 2層目 o = a W2^T + b2 の微分
    second_grads = {"weight": grad_logits.T @ activation, "bias": grad_logits.sum(axis=0)}
    grad_activation = grad_logits @ second["weight"]
    # 3. tanh の微分: d tanh(h)/dh = 1 - tanh(h)²
    grad_hidden = grad_activation * (1.0 - activation ** 2)
    # 4. 1層目 h = z W1^T + b1 の微分
    first_grads = {"weight": grad_hidden.T @ z, "bias": grad_hidden.sum(axis=0)}
    return [first_grads, second_grads], grad_hidden @ first["weight"]


# ---------------- z = [圧縮, 相対距離, コサイン類似度, 誤差の大きさ] ----------------
def _embed(encoder: list, decoder: list, x: np.ndarray) -> tuple:
    """z を作る。復元した値と、逆伝播で使う途中の値も返す"""
    # 1. 圧縮して復元する
    compressed, encoder_cache = forward(encoder, x)
    restored, decoder_cache = forward(decoder, compressed)
    # 2. 再構成の特徴3つを、サンプルごとに求める(u = x - 復元)
    #    相対距離  = ||u|| / ||x||
    #    コサイン  = x・復元 / (||x|| ||復元||)
    #    誤差の大きさ = log(1 + mean(u²))
    residual = x - restored
    x_norm, restored_norm = np.linalg.norm(x, axis=1), np.linalg.norm(restored, axis=1)
    relative = np.linalg.norm(residual, axis=1) / (x_norm + EPSILON)
    cosine = (x * restored).sum(axis=1) / (np.maximum(x_norm, EPSILON) * np.maximum(restored_norm, EPSILON))
    absolute = np.log1p((residual ** 2).mean(axis=1))
    z = np.column_stack([compressed, relative, cosine, absolute])
    return z, restored, (encoder_cache, decoder_cache)


def _restored_gradient_from_features(x: np.ndarray, restored: np.ndarray, grad_features: np.ndarray) -> np.ndarray:
    """再構成の特徴3つ(z の末尾)の勾配から、復元した値 x' への勾配を求める(連鎖律)"""
    grad_relative, grad_cosine, grad_absolute = grad_features.T
    residual = x - restored
    residual_norm = np.linalg.norm(residual, axis=1)
    x_norm, restored_norm = np.linalg.norm(x, axis=1), np.linalg.norm(restored, axis=1)
    feature_count = x.shape[1]

    # 1. 相対距離 ||x - x'|| / (||x|| + ε) の微分:  d/dx' = -(x - x') / (||x - x'|| (||x|| + ε))(||x - x'|| = 0 のときは 0)
    safe_norm = np.where(residual_norm > 0, residual_norm, 1.0)
    d_relative = -residual / (safe_norm * (x_norm + EPSILON))[:, None]
    d_relative = np.where(residual_norm[:, None] > 0, d_relative, 0.0)

    # 2. コサイン cos = x・x' / (||x|| ||x'||) の微分:  d/dx' = (x / ||x|| - cos x' / ||x'||) / ||x'||
    safe_x, safe_restored = np.maximum(x_norm, EPSILON), np.maximum(restored_norm, EPSILON)
    cosine = (x * restored).sum(axis=1) / (safe_x * safe_restored)
    d_cosine = (x / safe_x[:, None] - cosine[:, None] * restored / safe_restored[:, None]) / safe_restored[:, None]

    # 3. 誤差の大きさ log(1 + m)、m = mean((x - x')²) の微分:  d/dx' = -2 (x - x') / (D (1 + m))
    mean_square = (residual ** 2).mean(axis=1)
    d_absolute = -2.0 * residual / (feature_count * (1.0 + mean_square))[:, None]

    return grad_relative[:, None] * d_relative + grad_cosine[:, None] * d_cosine + grad_absolute[:, None] * d_absolute


# ---------------- 混合ガウス分布 ----------------
def _gmm_parameters(z: np.ndarray, gamma: np.ndarray) -> tuple:
    """所属確率 γ から、混合ガウス分布の φ(重み)・μ(中心)・Σ(共分散)を求める"""
    # 1. 各ガウス分布に属するサンプル数(の合計): w_k = Σ_n γ_nk + ε
    weight = gamma.sum(axis=0) + EPSILON
    # 2. φ_k = w_k / N、 μ_k = Σ_n γ_nk z_n / w_k
    phi = weight / z.shape[0]
    mu = (gamma.T @ z) / weight[:, None]
    # 3. Σ_k = Σ_n γ_nk (z_n - μ_k)(z_n - μ_k)^T / w_k + jitter × 単位行列
    diff = z[:, None, :] - mu[None]
    cov = np.einsum("nk,nkd,nke->kde", gamma, diff, diff) / weight[:, None, None]
    return phi, mu, cov + JITTER * np.eye(z.shape[1])


def _energy(z: np.ndarray, phi: np.ndarray, mu: np.ndarray, cov: np.ndarray) -> tuple:
    """サンプルごとのエネルギー(= -log 尤度。大きいほど、通常の分布から遠い)

    E(z) = -log Σ_k exp(s_k)、 s_k = log φ_k - 0.5 (d^T Σ_k^-1 d + log|Σ_k| + D log 2π)、 d = z - μ_k
    逆伝播で使う値(d・Σ^-1・各分布の事後確率 p_k = softmax(s))も返す
    """
    feature_count = z.shape[1]
    diff = z[:, None, :] - mu[None]
    precision = np.linalg.inv(cov)
    mahalanobis = np.einsum("nkd,kde,nke->nk", diff, precision, diff)
    log_determinant = np.linalg.slogdet(cov)[1]
    score = np.log(phi)[None] + (-0.5) * (mahalanobis + log_determinant[None] + feature_count * np.log(2 * np.pi))
    # logsumexp: 最大値を引いてから exp を足すと、桁あふれしない
    peak = score.max(axis=1, keepdims=True)
    log_sum = peak[:, 0] + np.log(np.exp(score - peak).sum(axis=1))
    responsibility = np.exp(score - log_sum[:, None])
    return -log_sum, (diff, precision, responsibility)


class Dagmm:
    def __init__(self, params: dict = None):
        self.params = params or load_json(DEFAULT_PARAMS_PATH)
        self.layer_sizes = None
        self.encoder = self.decoder = self.estimator = None     # 層(重み W・偏り b)のリスト
        self.mean = self.std = None
        self.phi = self.mu = self.cov = None       # 学習データ全体で求めた、混合ガウス分布
        self.anomaly_threshold = None
        self.loss_history = []

    # ---------------- 学習 ----------------
    def fit(self, normal_x, on_epoch=None) -> list:
        # 1. 標準化して、ネットワークを組み立てる(GMM に渡す z は、圧縮 + 再構成の特徴3つ)
        x = as_2d_array(normal_x)
        self.mean = x.mean(axis=0)
        self.std = np.where(x.std(axis=0) < 1e-8, 1.0, x.std(axis=0))
        scaled = (x - self.mean) / self.std
        rng = np.random.default_rng(self.params["seed"])
        self.layer_sizes = build_layer_sizes(x.shape[1], self.params["latent_dim"], self.params["hidden_layers"])
        self.encoder = init_network(self.layer_sizes, rng)
        self.decoder = init_network(self.layer_sizes[::-1], rng)
        self.estimator = _init_estimator(self.layer_sizes[-1] + 3, self.params["estimation_hidden"],
                                         self.params["n_components"], rng)

        # 2. 学習し、学習データ全体の混合ガウス分布と、異常の閾値を決める
        self.loss_history = self._train(scaled, rng, on_epoch)
        z, _, _ = _embed(self.encoder, self.decoder, scaled)
        self.phi, self.mu, self.cov = _gmm_parameters(z, _estimate(self.estimator, z)[0])
        self.anomaly_threshold = float(np.percentile(self.anomaly_scores(x), self.params["anomaly_percentile"]))
        return self.loss_history

    def _train(self, scaled: np.ndarray, rng: np.random.Generator, on_epoch) -> list:
        # 1. 更新する値(圧縮・復元・推定の、全ての重みと偏り)と、更新方法(Adam)
        parameters = parameter_arrays(self.encoder) + parameter_arrays(self.decoder) + parameter_arrays(self.estimator)
        optimizer = Adam(parameters, self.params["learning_rate"])
        batch_size, history = self.params["batch_size"], []
        for epoch in range(self.params["epochs"]):
            # 2. データをシャッフルして、ミニバッチごとに学習する
            order = rng.permutation(len(scaled))
            epoch_loss = 0.0
            for start in range(0, len(order), batch_size):
                batch = scaled[order[start:start + batch_size]]
                if len(batch) < 2:      # 共分散が求められないので飛ばす
                    continue
                # 2-1. 損失と、全ての重みの勾配を求める
                loss, grads = self._loss_and_gradients(batch)
                # 2-2. 勾配全体の大きさが CLIP_NORM を超えていたら、向きを保ったまま縮める
                total_norm = np.sqrt(sum(float((grad ** 2).sum()) for grad in grads))
                scale = min(1.0, CLIP_NORM / (total_norm + 1e-6))
                # 2-3. Adam で重みを更新する
                optimizer.step([grad * scale for grad in grads])
                epoch_loss += loss * len(batch)
            history.append(epoch_loss / len(order))
            if on_epoch:
                on_epoch("dagmm", epoch + 1, history[-1])
        return history

    def _loss_and_gradients(self, batch: np.ndarray) -> tuple:
        """バッチの損失と、全ての重み・偏りの勾配(圧縮→復元→推定の順に並べた、配列のリスト)を返す

        損失 L = 再構成MSE + λ1 × mean(E) + λ2 × Σ_k Σ_d 1 / Σ_k[d,d]
        """
        lambda_energy, lambda_cov = self.params["lambda_energy"], self.params["lambda_cov"]
        sample_count, feature_count = batch.shape

        # ===== 順伝播 =====
        # 1. 圧縮・復元して z を作り、推定ネットワークで γ を出し、GMM のパラメータとエネルギーを求める
        z, restored, (encoder_cache, decoder_cache) = _embed(self.encoder, self.decoder, batch)
        gamma, activation = _estimate(self.estimator, z)
        phi, mu, cov = _gmm_parameters(z, gamma)
        energy, (diff, precision, responsibility) = _energy(z, phi, mu, cov)
        weight = gamma.sum(axis=0) + EPSILON

        # 2. 損失
        reconstruction = float(np.mean((batch - restored) ** 2))
        covariance_penalty = float((1.0 / np.diagonal(cov, axis1=1, axis2=2)).sum())
        loss = reconstruction + lambda_energy * float(energy.mean()) + lambda_cov * covariance_penalty

        # ===== 逆伝播(連鎖律。出力側から順に) =====
        # 3. エネルギーの微分。E_n = -log Σ_k exp(s_nk) なので dE_n/ds_nk = -p_nk(p は事後確率)。
        #    損失への係数 λ1/N を掛けたものを g とする
        g = -(lambda_energy / sample_count) * responsibility                       # (N, K)
        #    s_nk = log φ_k - 0.5 (d^T P d + log|Σ_k| + D log 2π)、 d = z_n - μ_k、 P = Σ_k^-1 として:
        #      ds/dz_n = -P d、 ds/dμ_k = +P d、 ds/dφ_k = 1/φ_k、 ds/dΣ_k = 0.5 (P d d^T P - P)
        precision_diff = np.einsum("kde,nke->nkd", precision, diff)                # P d
        grad_z = -np.einsum("nk,nkd->nd", g, precision_diff)
        grad_mu = np.einsum("nk,nkd->kd", g, precision_diff)
        grad_phi = g.sum(axis=0) / phi
        weighted_outer = np.einsum("nk,nkd,nke->kde", g, diff, diff)               # Σ_n g d d^T
        grad_cov = 0.5 * (precision @ weighted_outer @ precision - g.sum(axis=0)[:, None, None] * precision)
        #    共分散の罰則 λ2 Σ 1/Σ_dd の微分: -λ2 / Σ_dd²(対角だけ)
        diagonal = np.arange(z.shape[1])
        grad_cov[:, diagonal, diagonal] += -lambda_cov / cov[:, diagonal, diagonal] ** 2

        # 4. Σ の求め方 Σ_k = Σ_n γ_nk d d^T / w_k + jitter の微分(a_nk = γ_nk / w_k とする)
        a = gamma / weight[None, :]
        #    d = z_n - μ_k を通した分: dL/dd_n = 2 a_nk G_Σ d_n(G_Σ = dL/dΣ_k)。z_n へは +、μ_k へは - で渡る
        grad_diff = 2.0 * np.einsum("nk,kde,nke->nkd", a, grad_cov, diff)
        grad_z += grad_diff.sum(axis=1)
        grad_mu -= grad_diff.sum(axis=0)

        # 5. μ の求め方 μ_k = Σ_n γ_nk z_n / w_k の微分:  dμ_k/dz_n = a_nk、 dμ_k/dγ_nk = (z_n - μ_k) / w_k
        grad_z += np.einsum("nk,kd->nd", a, grad_mu)
        grad_gamma = np.einsum("kd,nkd->nk", grad_mu, diff) / weight[None, :]

        # 6. φ の求め方 φ_k = w_k / N の微分: dφ_k/dγ_nk = 1/N
        grad_gamma += grad_phi[None, :] / sample_count

        # 7. Σ の分母・分子を通した、γ への微分:  dΣ_k/dγ_nk = (d d^T - (Σ_k - jitter)) / w_k
        covariance_core = cov - JITTER * np.eye(z.shape[1])
        quadratic = np.einsum("nkd,kde,nke->nk", diff, grad_cov, diff)
        grad_gamma += (quadratic - np.einsum("kde,kde->k", grad_cov, covariance_core)[None, :]) / weight[None, :]

        # 8. 推定ネットワーク(softmax → 全結合 → tanh → 全結合)を逆にたどる。z への勾配が足される
        estimator_grads, grad_z_from_estimator = _estimate_backward(self.estimator, z, activation, gamma, grad_gamma)
        grad_z += grad_z_from_estimator

        # 9. z = [圧縮, 相対距離, コサイン, 誤差の大きさ] を逆にたどる。復元した値 x' への勾配を集める
        #    再構成MSE = mean((x' - x)²) の微分: 2 (x' - x) / (N D)
        grad_restored = 2.0 * (restored - batch) / (sample_count * feature_count)
        grad_restored += _restored_gradient_from_features(batch, restored, grad_z[:, -3:])

        # 10. デコーダー → エンコーダーの逆伝播。圧縮 z_c への勾配は、z から直接来る分と、復元を通って来る分の和
        decoder_grads, grad_compressed = backward(self.decoder, decoder_cache, grad_restored)
        encoder_grads, _ = backward(self.encoder, encoder_cache, grad_compressed + grad_z[:, :-3])

        grads = gradient_arrays(encoder_grads) + gradient_arrays(decoder_grads) + gradient_arrays(estimator_grads)
        return loss, grads

    # ---------------- 予測 ----------------
    def anomaly_scores(self, x) -> np.ndarray:
        """サンプルごとのエネルギー(大きいほど異常)"""
        scaled = (as_2d_array(x) - self.mean) / self.std
        z, _, _ = _embed(self.encoder, self.decoder, scaled)
        return _energy(z, self.phi, self.mu, self.cov)[0]

    def is_anomalous(self, x) -> np.ndarray:
        return self.anomaly_scores(x) >= self.anomaly_threshold

    # ---------------- 説明・保存 ----------------
    def describe(self, include_values: bool = False) -> dict:
        count = lambda *networks: int(sum(a.size for network in networks for a in parameter_arrays(network)))
        return {
            "model": "dagmm", "input_dim": self.layer_sizes[0], "latent_dim": self.layer_sizes[-1],
            "layer_sizes": self.layer_sizes, "gmm_input_dim": self.layer_sizes[-1] + 3,
            "n_components": self.params["n_components"],
            "component_weights": [float(w) for w in self.phi],
            "total_parameters": count(self.encoder, self.decoder, self.estimator),
            "anomaly_threshold": self.anomaly_threshold, "hyperparameters": self.params,
        }

    def save(self, directory) -> None:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        arrays = {"phi": self.phi, "mu": self.mu, "cov": self.cov}
        for part in ("encoder", "decoder", "estimator"):
            for index, layer in enumerate(getattr(self, part)):
                arrays[f"{part}_{index}_weight"] = layer["weight"]
                arrays[f"{part}_{index}_bias"] = layer["bias"]
        np.savez(directory / "weights.npz", **arrays)
        save_json({"params": self.params, "layer_sizes": self.layer_sizes, "mean": self.mean.tolist(), "std": self.std.tolist(),
                   "anomaly_threshold": self.anomaly_threshold, "loss_history": self.loss_history}, directory / "meta.json")

    @classmethod
    def load(cls, directory) -> "Dagmm":
        directory = Path(directory)
        meta = load_json(directory / "meta.json")
        model = cls(meta["params"])
        model.layer_sizes = meta["layer_sizes"]
        layer_counts = {"encoder": len(model.layer_sizes) - 1, "decoder": len(model.layer_sizes) - 1, "estimator": 2}
        with np.load(directory / "weights.npz", allow_pickle=False) as weights:
            for part, layer_count in layer_counts.items():
                setattr(model, part, [{"weight": weights[f"{part}_{index}_weight"], "bias": weights[f"{part}_{index}_bias"]}
                                      for index in range(layer_count)])
            model.phi, model.mu, model.cov = weights["phi"], weights["mu"], weights["cov"]
        model.mean, model.std = np.array(meta["mean"]), np.array(meta["std"])
        model.anomaly_threshold, model.loss_history = meta["anomaly_threshold"], meta["loss_history"]
        return model
