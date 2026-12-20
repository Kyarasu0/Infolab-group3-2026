"""通常時のデータを学習し、そこからの乖離(再構成誤差)を測るオートエンコーダー

入力の次元数は fit() に渡したデータから自動で決まる。
パラメータは autoencoder.json(またはシナリオの上書き値)で指定する。

NumPy だけで書いてある。順伝播・損失・逆伝播・Adam による更新は、すべてこのファイルの中で計算する。
(層の部品 init_network / forward / backward / Adam は、DAGMM も使う)
"""
from pathlib import Path

import numpy as np

from models.common import as_2d_array, load_json, save_json

DEFAULT_PARAMS_PATH = Path(__file__).with_name("autoencoder.json")

# Adam の定数(元論文の推奨値)
ADAM_BETA1 = 0.9        # 勾配の移動平均(勢い)の減衰率
ADAM_BETA2 = 0.999      # 勾配の二乗の移動平均(大きさ)の減衰率
ADAM_EPSILON = 1e-8     # 0 割りを防ぐ小さな値


def build_layer_sizes(input_dim: int, latent_dim: int, hidden_layers: int) -> list:
    """入力次元から圧縮次元まで、等比で小さくなる層の大きさを返す"""
    # 1. 圧縮次元は入力次元を超えられないので、範囲に収める
    latent_dim = max(1, min(latent_dim, input_dim))

    # 2. 入力と圧縮の間に、hidden_layers 個の中間層を等比で置く
    sizes = np.geomspace(input_dim, latent_dim, hidden_layers + 2)
    return [max(1, int(round(size))) for size in sizes]


# ---------------- 層の部品(全結合 + ReLU) ----------------
# ネットワークは、層(重み W と偏り b の辞書)のリストで表す。
#   層の計算:  u = h W^T + b   (h: バッチ × 入力の次元、W: 出力の次元 × 入力の次元)
#   最後の層以外は、u に ReLU(負の値を 0 にする)を通す。

def init_network(layer_sizes: list, rng: np.random.Generator) -> list:
    """層の大きさ(例: [16, 10, 6, 4])から、重みを乱数で初期化した層のリストを作る"""
    layers = []
    for input_dim, output_dim in zip(layer_sizes[:-1], layer_sizes[1:]):
        # 1. 重みは平均0・標準偏差 sqrt(2 / 入力の次元) の正規乱数(He の初期化。ReLU で信号が小さくなりすぎないため)
        weight = rng.normal(0.0, np.sqrt(2.0 / input_dim), size=(output_dim, input_dim))
        # 2. 偏りは 0 から始める
        layers.append({"weight": weight, "bias": np.zeros(output_dim)})
    return layers


def forward(layers: list, x: np.ndarray) -> tuple:
    """順伝播。出力と、逆伝播で使うために途中の値(各層の入力と、活性化前の値)を返す"""
    layer_inputs, pre_activations = [], []
    h = x
    for index, layer in enumerate(layers):
        layer_inputs.append(h)
        u = h @ layer["weight"].T + layer["bias"]
        pre_activations.append(u)
        is_last = index == len(layers) - 1
        h = u if is_last else np.maximum(0.0, u)
    return h, (layer_inputs, pre_activations)


def backward(layers: list, cache: tuple, grad_output: np.ndarray) -> tuple:
    """【学習 5】逆伝播(連鎖律)。出力側の勾配 dL/dh から、入力側へ順に、各層の dL/dW・dL/db を求める

    返すもの: (層ごとの {"weight": dL/dW, "bias": dL/db} のリスト, 入力の勾配 dL/dx)
    """
    layer_inputs, pre_activations = cache
    grads = [None] * len(layers)
    grad = grad_output
    for index in reversed(range(len(layers))):
        # 1. ReLU の微分: 活性化前の値が正なら 1、そうでなければ 0(最後の層は ReLU が無いので、そのまま)
        if index < len(layers) - 1:
            grad = grad * (pre_activations[index] > 0)
        # 2. u = h W^T + b の微分: dL/dW = (dL/du)^T h、dL/db = dL/du をバッチで足したもの
        grads[index] = {"weight": grad.T @ layer_inputs[index], "bias": grad.sum(axis=0)}
        # 3. 1つ前の層へ渡す勾配: dL/dh = (dL/du) W
        grad = grad @ layers[index]["weight"]
    return grads, grad


def parameter_arrays(layers: list) -> list:
    """更新する配列(重みと偏り)を、層の順に並べる(配列そのものを返すので、その場で更新できる)"""
    return [array for layer in layers for array in (layer["weight"], layer["bias"])]


def gradient_arrays(grads: list) -> list:
    """parameter_arrays と同じ順に、勾配を並べる"""
    return [array for grad in grads for array in (grad["weight"], grad["bias"])]


class Adam:
    """Adam: 勾配の移動平均(勢い)と、勾配の二乗の移動平均(大きさ)で、重みごとに歩幅を調整する"""

    def __init__(self, parameters: list, learning_rate: float):
        self.parameters = parameters
        self.learning_rate = learning_rate
        self.momentum = [np.zeros_like(p) for p in parameters]      # m: 勾配の移動平均
        self.magnitude = [np.zeros_like(p) for p in parameters]     # v: 勾配の二乗の移動平均
        self.step_count = 0

    def step(self, grads: list) -> None:
        # 1. 何回目の更新か数える(最初の数回の偏りを直すために使う)
        self.step_count += 1
        for parameter, grad, m, v in zip(self.parameters, grads, self.momentum, self.magnitude):
            # 2. 移動平均を更新する:  m = β1 m + (1-β1) g、 v = β2 v + (1-β2) g²
            m *= ADAM_BETA1
            m += (1 - ADAM_BETA1) * grad
            v *= ADAM_BETA2
            v += (1 - ADAM_BETA2) * grad * grad
            # 3. 0 から始めた分の偏りを直す:  m̂ = m / (1-β1^t)、 v̂ = v / (1-β2^t)
            m_hat = m / (1 - ADAM_BETA1 ** self.step_count)
            v_hat = v / (1 - ADAM_BETA2 ** self.step_count)
            # 4. 重みを動かす:  W = W - η m̂ / (√v̂ + ε)  【学習 6。単純な形は W = W - η g】
            parameter -= self.learning_rate * m_hat / (np.sqrt(v_hat) + ADAM_EPSILON)


def _describe_layers(part: str, layers: list, first_number: int, include_values: bool) -> list:
    """層ごとの構成(全結合 → ReLU → …。最後の層に ReLU は無い)を説明する"""
    descriptions = []
    for index, layer in enumerate(layers):
        number = first_number + len(descriptions)
        descriptions.append(_describe_linear(part, number, layer, include_values))
        if index < len(layers) - 1:
            descriptions.append(
                {"layer_number": number + 1, "part": part, "type": "ReLU", "parameter_count": 0}
            )
    return descriptions


def _describe_linear(part: str, number: int, layer: dict, include_values: bool) -> dict:
    # 全結合層は、重み(行列)とバイアスの形・個数・値の統計を返す
    out_features, in_features = layer["weight"].shape
    description = {
        "layer_number": number, "part": part, "type": "Linear",
        "in_features": int(in_features), "out_features": int(out_features),
        "parameter_count": int(layer["weight"].size + layer["bias"].size),
    }
    for name in ("weight", "bias"):
        values = layer[name]
        description[name] = {
            "shape": list(values.shape),
            "count": int(values.size),
            "mean": float(values.mean()),
            "std": float(values.std()),
            "min": float(values.min()),
            "max": float(values.max()),
        }
        if include_values:
            description[name]["values"] = values.tolist()
    return description


MIN_SAMPLES_FOR_THRESHOLD_CV = 6      # threshold_cv_folds を使うのに必要な、通常データの最小の数(分割数より少ないときも、使わない)


class Autoencoder:
    def __init__(self, params: dict = None):
        # 1. 引数が無ければ、既定のJSONを使う
        self.params = params or load_json(DEFAULT_PARAMS_PATH)
        self.layer_sizes = None
        self.encoder = None     # 層のリスト(入力 → 圧縮)
        self.decoder = None     # 層のリスト(圧縮 → 入力)
        self.mean = None
        self.std = None
        self.anomaly_threshold = None
        self.loss_history = []

    def fit(self, normal_x, on_epoch=None) -> list:
        # 1. 入力を受け取る
        # 1-1. どんな形の入力でも (サンプル数, 特徴量数) の2次元にそろえる
        x = as_2d_array(normal_x)

        # 2. 標準化する(特徴量ごとに、平均0・標準偏差1にそろえる)  【学習 1】
        # 2-1. 特徴量ごとの平均を求める(判定のときにも使うので保存する)
        self.mean = x.mean(axis=0)
        # 2-2. 特徴量ごとの標準偏差を求める(ほぼ0なら1にして、0割りを防ぐ)
        self.std = np.where(x.std(axis=0) < 1e-8, 1.0, x.std(axis=0))
        # 2-3. (値 - 平均) / 標準偏差 を計算する
        scaled_x = (x - self.mean) / self.std

        # 3. ネットワークを組み立てる
        # 3-1. 乱数の種を決める(同じ種なら、重みの初期値とシャッフルの順番が同じになる)
        rng = np.random.default_rng(self.params["seed"])
        # 3-2. 層の大きさを決める(例: 入力16・圧縮4・中間層2 → 16, 10, 6, 4)
        self.layer_sizes = build_layer_sizes(
            x.shape[1], self.params["latent_dim"], self.params["hidden_layers"]
        )
        # 3-3. エンコーダー(入力 → 圧縮)を作る
        self.encoder = init_network(self.layer_sizes, rng)
        # 3-4. デコーダー(圧縮 → 入力)を作る。層の大きさは、エンコーダーの逆順
        self.decoder = init_network(self.layer_sizes[::-1], rng)

        # 4. 学習する(詳しい手順は _train を参照)
        self.loss_history = self._train(scaled_x, rng, on_epoch)

        # 5. 乖離とみなす閾値を決める  【判定 2(閾値は、学習の最後に1回だけ決める)】
        # 5-1. 通常データの、再構成誤差を求める(threshold_cv_folds が2以上なら、学習に使わなかった通常の誤差。そうでなければ、学習に使った通常の誤差)
        folds = int(self.params.get("threshold_cv_folds", 0))
        errors = self._out_of_fold_errors(x, folds) if folds >= 2 and len(x) >= max(folds, MIN_SAMPLES_FOR_THRESHOLD_CV) else self.reconstruction_error(x)
        # 5-2. その誤差の上位 (100 - anomaly_percentile)% の境目を、閾値にする
        self.anomaly_threshold = float(
            np.percentile(errors, self.params["anomaly_percentile"])
        )
        return self.loss_history

    def _out_of_fold_errors(self, x: np.ndarray, folds: int) -> np.ndarray:
        """通常データを folds 個に分け、1つを除いた残りで学習し直して、除いた分の誤差を測る(全部の分を集めて返す)

        学習に使ったデータの誤差は、学習が進むほど小さくなるので、それで閾値を決めると、まだ見ていない通常まで「乖離」になりやすい。
        学習に使わなかった通常の誤差で決めると、「初めて見る通常」の誤差の大きさに合った閾値になる。
        """
        order = np.random.default_rng(self.params["seed"]).permutation(len(x))
        errors = []
        for part in np.array_split(order, folds):
            train = np.setdiff1d(order, part)
            inner = Autoencoder({**self.params, "threshold_cv_folds": 0})
            inner.fit(x[train])
            errors.append(inner.reconstruction_error(x[part]))
        return np.concatenate(errors)

    def encode(self, x) -> np.ndarray:
        # 1. 標準化して、圧縮ベクトルを返す
        return forward(self.encoder, self._scale(as_2d_array(x)))[0]

    def decode(self, latent) -> np.ndarray:
        # 1. 圧縮ベクトルを復号し、元のスケールに戻す
        decoded = forward(self.decoder, np.asarray(latent, dtype=np.float64))[0]
        return decoded * self.std + self.mean

    def reconstruct(self, x) -> np.ndarray:
        return self.decode(self.encode(x))

    def residual(self, x) -> np.ndarray:
        # 元の値と復号後の値の差(どの特徴量がズレたかが分かる)
        return as_2d_array(x) - self.reconstruct(x)

    def reconstruction_error(self, x) -> np.ndarray:
        # 標準化したスケールでの二乗誤差の平均(サンプルごとに1つ)  【判定 1】
        return ((self.residual(x) / self.std) ** 2).mean(axis=1)

    def is_anomalous(self, x) -> np.ndarray:
        # 誤差が閾値以上なら、通常から外れている  【判定 3】
        return self.reconstruction_error(x) >= self.anomaly_threshold

    def describe(self, include_values: bool = False) -> dict:
        """各層の構成とパラメータ量を返す(include_values=True で値そのものも含める)"""
        # 1. エンコーダーとデコーダーの層を、順番に説明する
        layers = _describe_layers("encoder", self.encoder, 1, include_values)
        layers += _describe_layers("decoder", self.decoder, len(layers) + 1, include_values)

        # 2. 全体のパラメータ数と、入力・圧縮の次元をまとめる
        return {
            "model": "autoencoder",
            "input_dim": self.layer_sizes[0],
            "latent_dim": self.layer_sizes[-1],
            "layer_sizes": self.layer_sizes,
            "total_parameters": sum(layer["parameter_count"] for layer in layers),
            "anomaly_threshold": self.anomaly_threshold,
            "hyperparameters": self.params,
            "layers": layers,
        }

    def save(self, directory) -> None:
        # 1. 重みを weights.npz に、メタ情報を meta.json に保存する
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        arrays = {}
        for part, layers in (("encoder", self.encoder), ("decoder", self.decoder)):
            for index, layer in enumerate(layers):
                arrays[f"{part}_{index}_weight"] = layer["weight"]
                arrays[f"{part}_{index}_bias"] = layer["bias"]
        np.savez(directory / "weights.npz", **arrays)
        save_json(
            {
                "params": self.params,
                "layer_sizes": self.layer_sizes,
                "mean": self.mean.tolist(),
                "std": self.std.tolist(),
                "anomaly_threshold": self.anomaly_threshold,
                "loss_history": self.loss_history,
            },
            directory / "meta.json",
        )

    @classmethod
    def load(cls, directory) -> "Autoencoder":
        # 1. メタ情報を読み、同じ形の層に重みを入れる
        directory = Path(directory)
        meta = load_json(directory / "meta.json")
        model = cls(meta["params"])
        model.layer_sizes = meta["layer_sizes"]
        with np.load(directory / "weights.npz", allow_pickle=False) as weights:
            for part, sizes in (("encoder", model.layer_sizes), ("decoder", model.layer_sizes[::-1])):
                layers = [
                    {"weight": weights[f"{part}_{index}_weight"], "bias": weights[f"{part}_{index}_bias"]}
                    for index in range(len(sizes) - 1)
                ]
                setattr(model, part, layers)
        model.mean = np.array(meta["mean"])
        model.std = np.array(meta["std"])
        model.anomaly_threshold = meta["anomaly_threshold"]
        model.loss_history = meta["loss_history"]
        return model

    def _scale(self, x: np.ndarray) -> np.ndarray:
        return (x - self.mean) / self.std

    def _train(self, scaled_x: np.ndarray, rng: np.random.Generator, on_epoch) -> list:
        # 1. 学習の道具をそろえる
        # 1-1. 更新する値(エンコーダーとデコーダーの、全ての重みとバイアス。配列そのものを持ち、その場で更新する)
        parameters = parameter_arrays(self.encoder) + parameter_arrays(self.decoder)
        # 1-2. 重みの更新方法(Adam)
        optimizer = Adam(parameters, self.params["learning_rate"])
        batch_size = self.params["batch_size"]
        sample_count, feature_count = scaled_x.shape
        history = []

        # 2. エポック(全データを1周する単位)を、epochs 回繰り返す
        for epoch in range(self.params["epochs"]):
            # 2-1. データの並びをシャッフルする
            order = rng.permutation(sample_count)
            epoch_loss = 0.0

            # 3. ミニバッチ(batch_size 個ずつ)に分けて、順に学習する
            for start in range(0, sample_count, batch_size):
                # 3-1. 今回使うサンプルを取り出す
                batch = scaled_x[order[start:start + batch_size]]
                # 3-2. 順伝播: 圧縮して、元の形に復元する  【学習 2: 圧縮 z】【学習 3: 復元 x̂】
                latent, encoder_cache = forward(self.encoder, batch)
                restored, decoder_cache = forward(self.decoder, latent)
                # 3-3. 損失を計算する(元の入力と復元結果のズレ。二乗誤差の平均)  【学習 4】
                difference = restored - batch
                loss = float(np.mean(difference ** 2))
                # 3-4. 誤差逆伝播: 損失が減る向き(勾配)を、出力側から入力側へ順に求める  【学習 5】
                #      まず損失そのものの微分  dL/d復元 = 2 (復元 - 入力) / (バッチ数 × 特徴量数)
                grad_restored = 2.0 * difference / (len(batch) * feature_count)
                decoder_grads, grad_latent = backward(self.decoder, decoder_cache, grad_restored)
                encoder_grads, _ = backward(self.encoder, encoder_cache, grad_latent)
                # 3-5. 重みを更新する: 勾配の向きに、少しだけ動かす(Adam)  【学習 6】
                optimizer.step(gradient_arrays(encoder_grads) + gradient_arrays(decoder_grads))
                # 3-6. エポックの損失に、このバッチ分を足す(サンプル数で重み付け)
                epoch_loss += loss * len(batch)

            # 4. このエポックの平均損失を記録する(学習曲線になる)
            history.append(epoch_loss / sample_count)
            if on_epoch:
                on_epoch("autoencoder", epoch + 1, history[-1])

        # 5. 損失の履歴を返す
        return history
