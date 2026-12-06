"""DAGMM(Deep Autoencoding Gaussian Mixture Model): 教師なしの異常検知

通常時のデータだけを学習する(答えの疲労・ストレスは使わない)。
  1. 圧縮ネットワーク(オートエンコーダー): 入力 x を z_c に圧縮し、x' に復元する
  2. 再構成の特徴 z_r: 相対ユークリッド距離と、コサイン類似度(元論文)に、誤差の大きさ log(1+MSE) を足したもの(この実装での拡張。
     足さないと、通常と同じ向きに大きくずれたデータを、見逃しやすかった)。z = [z_c, z_r]
  3. 推定ネットワーク: z から、各ガウス分布への所属の確率 γ を出す
  4. 混合ガウス分布(GMM): γ から φ・μ・Σ を求め、z のエネルギー E(z) = -log Σ_k φ_k N(z | μ_k, Σ_k) を測る
損失 = 再構成誤差 + λ1 × エネルギーの平均 + λ2 × 共分散の対角の逆数の和。エネルギーが大きいほど異常。
"""
from pathlib import Path

import numpy as np
import torch
from torch import nn

from models.autoencoder.autoencoder import build_layer_sizes, build_mlp
from models.common import as_2d_array, load_json, save_json

DEFAULT_PARAMS_PATH = Path(__file__).with_name("dagmm.json")
JITTER = 1e-3        # 共分散の対角に足す、数値を安定させるための小さな値
EPSILON = 1e-8


def _gmm_parameters(z: torch.Tensor, gamma: torch.Tensor) -> tuple:
    """所属確率 γ から、混合ガウス分布の φ(重み)・μ(中心)・Σ(共分散)を求める"""
    weight = gamma.sum(dim=0) + EPSILON
    phi = weight / z.shape[0]
    mu = (gamma.T @ z) / weight[:, None]
    diff = z[:, None, :] - mu[None]
    cov = torch.einsum("nk,nkd,nke->kde", gamma, diff, diff) / weight[:, None, None]
    return phi, mu, cov + JITTER * torch.eye(z.shape[1])


def _energy(z: torch.Tensor, phi: torch.Tensor, mu: torch.Tensor, cov: torch.Tensor) -> torch.Tensor:
    """サンプルごとのエネルギー(= -log 尤度。大きいほど、通常の分布から遠い)"""
    diff = z[:, None, :] - mu[None]
    mahalanobis = torch.einsum("nkd,kde,nke->nk", diff, torch.linalg.inv(cov), diff)
    log_density = -0.5 * (mahalanobis + torch.logdet(cov)[None] + z.shape[1] * np.log(2 * np.pi))
    return -torch.logsumexp(torch.log(phi)[None] + log_density, dim=1)


class Dagmm:
    def __init__(self, params: dict = None):
        self.params = params or load_json(DEFAULT_PARAMS_PATH)
        self.layer_sizes = None
        self.encoder = self.decoder = self.estimator = None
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
        scaled = torch.tensor((x - self.mean) / self.std, dtype=torch.float32)
        torch.manual_seed(self.params["seed"])
        self.layer_sizes = build_layer_sizes(x.shape[1], self.params["latent_dim"], self.params["hidden_layers"])
        self.encoder, self.decoder = build_mlp(self.layer_sizes), build_mlp(self.layer_sizes[::-1])
        self.estimator = self._build_estimator(self.layer_sizes[-1] + 3)

        # 2. 学習し、学習データ全体の混合ガウス分布と、異常の閾値を決める
        self.loss_history = self._train(scaled, on_epoch)
        with torch.no_grad():
            z, _ = self._embed(scaled)
            self.phi, self.mu, self.cov = _gmm_parameters(z, self.estimator(z))
        self.anomaly_threshold = float(np.percentile(self.anomaly_scores(x), self.params["anomaly_percentile"]))
        return self.loss_history

    def _build_estimator(self, z_dim: int) -> nn.Sequential:
        return nn.Sequential(nn.Linear(z_dim, self.params["estimation_hidden"]), nn.Tanh(),
                             nn.Linear(self.params["estimation_hidden"], self.params["n_components"]), nn.Softmax(dim=1))

    def _embed(self, scaled: torch.Tensor) -> tuple:
        """z = [圧縮, 相対ユークリッド距離, コサイン類似度] と、復元した値を返す"""
        compressed = self.encoder(scaled)
        restored = self.decoder(compressed)
        relative_distance = (scaled - restored).norm(dim=1) / (scaled.norm(dim=1) + EPSILON)
        cosine = nn.functional.cosine_similarity(scaled, restored, dim=1, eps=EPSILON)
        absolute = torch.log1p(((scaled - restored) ** 2).mean(dim=1))      # 元論文に足した特徴: 誤差の大きさそのもの
        return torch.cat([compressed, relative_distance[:, None], cosine[:, None], absolute[:, None]], dim=1), restored

    def _train(self, scaled: torch.Tensor, on_epoch) -> list:
        parameters = [p for net in (self.encoder, self.decoder, self.estimator) for p in net.parameters()]
        optimizer = torch.optim.Adam(parameters, lr=self.params["learning_rate"])
        batch_size, history = self.params["batch_size"], []
        for epoch in range(self.params["epochs"]):
            order = torch.randperm(scaled.shape[0])
            epoch_loss = 0.0
            for start in range(0, len(order), batch_size):
                batch = scaled[order[start:start + batch_size]]
                if len(batch) < 2:
                    continue
                loss = self._loss(batch)
                optimizer.zero_grad()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(parameters, 5.0)
                optimizer.step()
                epoch_loss += loss.item() * len(batch)
            history.append(epoch_loss / len(order))
            if on_epoch:
                on_epoch("dagmm", epoch + 1, history[-1])
        return history

    def _loss(self, batch: torch.Tensor) -> torch.Tensor:
        z, restored = self._embed(batch)
        phi, mu, cov = _gmm_parameters(z, self.estimator(z))
        reconstruction = ((batch - restored) ** 2).mean()
        energy = _energy(z, phi, mu, cov).mean()
        covariance_penalty = (1.0 / torch.diagonal(cov, dim1=1, dim2=2)).sum()
        return reconstruction + self.params["lambda_energy"] * energy + self.params["lambda_cov"] * covariance_penalty

    # ---------------- 予測 ----------------
    def anomaly_scores(self, x) -> np.ndarray:
        """サンプルごとのエネルギー(大きいほど異常)"""
        scaled = torch.tensor((as_2d_array(x) - self.mean) / self.std, dtype=torch.float32)
        with torch.no_grad():
            z, _ = self._embed(scaled)
            return _energy(z, self.phi, self.mu, self.cov).numpy().astype(np.float64)

    def is_anomalous(self, x) -> np.ndarray:
        return self.anomaly_scores(x) >= self.anomaly_threshold

    # ---------------- 説明・保存 ----------------
    def describe(self, include_values: bool = False) -> dict:
        count = lambda *nets: int(sum(p.numel() for net in nets for p in net.parameters()))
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
        torch.save({"encoder": self.encoder.state_dict(), "decoder": self.decoder.state_dict(),
                    "estimator": self.estimator.state_dict(), "phi": self.phi, "mu": self.mu, "cov": self.cov},
                   directory / "weights.pt")
        save_json({"params": self.params, "layer_sizes": self.layer_sizes, "mean": self.mean.tolist(), "std": self.std.tolist(),
                   "anomaly_threshold": self.anomaly_threshold, "loss_history": self.loss_history}, directory / "meta.json")

    @classmethod
    def load(cls, directory) -> "Dagmm":
        directory = Path(directory)
        meta = load_json(directory / "meta.json")
        model = cls(meta["params"])
        model.layer_sizes = meta["layer_sizes"]
        model.encoder, model.decoder = build_mlp(model.layer_sizes), build_mlp(model.layer_sizes[::-1])
        model.estimator = model._build_estimator(model.layer_sizes[-1] + 3)
        weights = torch.load(directory / "weights.pt", weights_only=True)
        for name, net in (("encoder", model.encoder), ("decoder", model.decoder), ("estimator", model.estimator)):
            net.load_state_dict(weights[name])
        model.phi, model.mu, model.cov = weights["phi"], weights["mu"], weights["cov"]
        model.mean, model.std = np.array(meta["mean"]), np.array(meta["std"])
        model.anomaly_threshold, model.loss_history = meta["anomaly_threshold"], meta["loss_history"]
        return model
