"""時系列(窓の並び)の通常パターンを学習し、そこからの乖離(再構成誤差)を測る LSTM オートエンコーダー

入力は「窓の特徴量ベクトルを、時間順に並べた系列」(例: 1連続作業 = 数窓)。系列の長さ(窓の数)は、ばらばらでよい。
  エンコーダー: LSTM が系列を先頭から読み、最後の状態 h_T を、全結合で圧縮ベクトル z にする
  デコーダー  : z を、各時刻に同じように入力し、LSTM と全結合で、系列を復元する
パラメータは lstm_autoencoder.json(またはシナリオの上書き値)で指定する。

NumPy だけで書いてある。順伝播・損失・逆伝播(時間をさかのぼる BPTT)・Adam による更新は、すべてこのファイルの中で計算する。
(全結合層・Adam は、通常の AE(models/autoencoder/autoencoder.py)の部品を使う)
"""
from pathlib import Path

import numpy as np

from models.autoencoder.autoencoder import Adam, backward, forward, gradient_arrays, init_network, parameter_arrays
from models.common import load_json, save_json

DEFAULT_PARAMS_PATH = Path(__file__).with_name("lstm_autoencoder.json")


def as_sequences(values) -> list:
    """入力を、「(時刻数 T, 特徴量数 D) の配列」のリストにそろえる

    - 3次元配列 (系列数, T, D): 系列ごとに分ける
    - 配列のリスト(各 (T_i, D)): 時刻数がばらばらでもよい
    - 2次元配列 (T, D): 1本の系列として扱う
    - 空・形がそろっていない・数でない値・無限大・欠損は、日本語のエラーにする
    """
    # 1. 系列ごとの配列のリストにする
    if isinstance(values, np.ndarray) and values.ndim == 3:
        raw_sequences = list(values)
    elif isinstance(values, np.ndarray) and values.ndim == 2:
        raw_sequences = [values]
    elif isinstance(values, (list, tuple)) and len(values) > 0:
        raw_sequences = list(values)
    else:
        raise ValueError("入力は、(系列数, 時刻数, 特徴量数)の配列か、(時刻数, 特徴量数)の配列のリストにしてください")

    # 2. 系列ごとに、形と中身を確認する
    sequences = []
    for raw in raw_sequences:
        try:
            sequence = np.asarray(raw, dtype=np.float64)
        except (ValueError, TypeError) as error:
            raise ValueError("入力に、数でない値が含まれているか、形がそろっていません") from error
        if sequence.ndim != 2 or sequence.shape[0] < 1 or sequence.shape[1] < 1:
            raise ValueError("1本の系列は、(時刻数, 特徴量数)の2次元で、1時刻以上・1特徴量以上にしてください")
        if not np.isfinite(sequence).all():
            raise ValueError("入力に、無限大か欠損(null)が含まれています")
        sequences.append(sequence)
    if len({sequence.shape[1] for sequence in sequences}) != 1:
        raise ValueError("系列ごとに、特徴量の数が違います。特徴量の数は、そろえてください")
    return sequences


def group_by_length(sequences: list) -> dict:
    """時刻数が同じ系列どうしの番号を集める({時刻数: [番号, ...]})。同じ長さなら、表にまとめて一度に計算できる"""
    groups = {}
    for index, sequence in enumerate(sequences):
        groups.setdefault(len(sequence), []).append(index)
    return groups


# ---------------- LSTM の部品 ----------------
# 1つの LSTM 層は、重みの辞書で表す。4つのゲート(入力 i・忘却 f・候補 g・出力 o)を、縦に並べて1つの表にしてある。
#   weight_x: (4H × 入力の次元)、weight_h: (4H × H)、bias: (4H)    (H = 隠れ状態の大きさ。上から i, f, g, o の順)
#
# 時刻 t の計算(x_t = 入力、h = 隠れ状態、c = セル状態):
#   z = x_t W_x^T + h_{t-1} W_h^T + b
#   i = σ(z の i 部分)   f = σ(z の f 部分)   g = tanh(z の g 部分)   o = σ(z の o 部分)
#   c_t = f ⊙ c_{t-1} + i ⊙ g            (忘れる量 f で前の記憶を残し、入力 i で新しい候補 g を足す)
#   h_t = o ⊙ tanh(c_t)                  (出力 o で、記憶から取り出す量を決める)

def sigmoid(u: np.ndarray) -> np.ndarray:
    # σ(u) = 1 / (1 + e^{-u}) と同じ値。tanh を使った形にすると、u が大きな負の値でも、あふれない
    return 0.5 * (1.0 + np.tanh(0.5 * u))


def init_lstm(input_dim: int, hidden_size: int, rng: np.random.Generator) -> dict:
    # 1. 重みは、平均 0・標準偏差 1/sqrt(入力の数) の正規乱数(σ や tanh の中で、値が大きくなりすぎない)
    weight_x = rng.normal(0.0, 1.0 / np.sqrt(input_dim), size=(4 * hidden_size, input_dim))
    weight_h = rng.normal(0.0, 1.0 / np.sqrt(hidden_size), size=(4 * hidden_size, hidden_size))
    # 2. 偏りは 0。ただし忘却ゲート f の分だけ 1 にする(最初は「前の記憶を残す」側から始めると、学習が進みやすい)
    bias = np.zeros(4 * hidden_size)
    bias[hidden_size:2 * hidden_size] = 1.0
    return {"weight_x": weight_x, "weight_h": weight_h, "bias": bias}


def lstm_forward(layer: dict, x: np.ndarray) -> tuple:
    """順伝播。x は (系列数 B, 時刻数 T, 入力の次元)。各時刻の隠れ状態 (B, T, H) と、逆伝播で使う途中の値を返す"""
    batch, steps, _ = x.shape
    hidden = layer["bias"].size // 4
    h = np.zeros((batch, hidden))
    c = np.zeros((batch, hidden))
    outputs = np.zeros((batch, steps, hidden))
    cache = []
    for t in range(steps):
        # 1. 4つのゲートの、活性化前の値を、まとめて計算する
        x_t = x[:, t, :]
        z = x_t @ layer["weight_x"].T + h @ layer["weight_h"].T + layer["bias"]
        # 2. 4つのゲートに分けて、活性化する
        i = sigmoid(z[:, :hidden])
        f = sigmoid(z[:, hidden:2 * hidden])
        g = np.tanh(z[:, 2 * hidden:3 * hidden])
        o = sigmoid(z[:, 3 * hidden:])
        # 3. セル状態と、隠れ状態を更新する
        c_new = f * c + i * g
        tanh_c = np.tanh(c_new)
        h_new = o * tanh_c
        cache.append((x_t, h, c, i, f, g, o, tanh_c))
        h, c = h_new, c_new
        outputs[:, t, :] = h
    return outputs, cache


def lstm_backward(layer: dict, cache: list, grad_outputs: np.ndarray) -> tuple:
    """逆伝播(BPTT: 時間をさかのぼる)。各時刻の隠れ状態への勾配 (B, T, H) から、重みの勾配と、入力への勾配を求める

    時刻 t の隠れ状態 h_t は、「その時刻の出力」と「次の時刻の計算(h_{t+1}, c_{t+1})」の両方に使われる。
    だから、h_t の勾配は、出力側から来る分(grad_outputs)に、次の時刻から戻ってきた分(dh_next)を足す。
    セル状態 c_t も同じで、次の時刻から戻ってきた分(dc_next)を足す。
    返すもの: ({"weight_x", "weight_h", "bias"} の勾配, 入力 x への勾配 (B, T, 入力の次元))
    """
    batch, steps, hidden = grad_outputs.shape
    grads = {name: np.zeros_like(value) for name, value in layer.items()}
    grad_x = np.zeros((batch, steps, layer["weight_x"].shape[1]))
    dh_next = np.zeros((batch, hidden))
    dc_next = np.zeros((batch, hidden))
    for t in reversed(range(steps)):
        x_t, h_prev, c_prev, i, f, g, o, tanh_c = cache[t]
        # 1. h_t = o ⊙ tanh(c_t) の微分
        dh = grad_outputs[:, t, :] + dh_next
        d_o = dh * tanh_c
        dc = dh * o * (1.0 - tanh_c ** 2) + dc_next
        # 2. c_t = f ⊙ c_{t-1} + i ⊙ g の微分
        d_i = dc * g
        d_g = dc * i
        d_f = dc * c_prev
        dc_next = dc * f                                  # 1つ前の時刻のセル状態へ戻る分
        # 3. 活性化の微分: σ'(z) = σ(1-σ)、tanh'(z) = 1 - tanh²。4つを縦に並べて、dz にする
        dz = np.concatenate([d_i * i * (1.0 - i), d_f * f * (1.0 - f), d_g * (1.0 - g ** 2), d_o * o * (1.0 - o)], axis=1)
        # 4. z = x_t W_x^T + h_{t-1} W_h^T + b の微分(重みの勾配は、全時刻の分を足す)
        grads["weight_x"] += dz.T @ x_t
        grads["weight_h"] += dz.T @ h_prev
        grads["bias"] += dz.sum(axis=0)
        grad_x[:, t, :] = dz @ layer["weight_x"]
        dh_next = dz @ layer["weight_h"]                  # 1つ前の時刻の隠れ状態へ戻る分
    return grads, grad_x


def lstm_parameter_arrays(layer: dict) -> list:
    return [layer["weight_x"], layer["weight_h"], layer["bias"]]


def _statistics(values: np.ndarray, include_values: bool) -> dict:
    description = {
        "shape": list(values.shape), "count": int(values.size), "mean": float(values.mean()),
        "std": float(values.std()), "min": float(values.min()), "max": float(values.max()),
    }
    if include_values:
        description["values"] = values.tolist()
    return description


class LstmAutoencoder:
    def __init__(self, params: dict = None):
        # 1. 引数が無ければ、既定のJSONを使う
        self.params = params or load_json(DEFAULT_PARAMS_PATH)
        self.input_dim = None
        self.encoder = None        # LSTM 層(入力の次元 → 隠れ状態)
        self.to_latent = None      # 全結合(最後の隠れ状態 → 圧縮 z)。層のリスト(1層)
        self.decoder = None        # LSTM 層(圧縮 z → 隠れ状態)
        self.to_output = None      # 全結合(隠れ状態 → 復元した特徴量)。層のリスト(1層)
        self.mean = None
        self.std = None
        self.anomaly_threshold = None
        self.loss_history = []

    def fit(self, normal_sequences, on_epoch=None) -> list:
        # 1. 入力を受け取る
        # 1-1. どんな形の入力でも、「(時刻数, 特徴量数) の系列のリスト」にそろえる
        sequences = as_sequences(normal_sequences)
        self.input_dim = sequences[0].shape[1]

        # 2. 標準化する(特徴量ごとに、平均0・標準偏差1にそろえる。全系列の全時刻をまとめて数える)  【学習 1】
        # 2-1. 特徴量ごとの平均を求める(判定のときにも使うので保存する)
        all_steps = np.vstack(sequences)
        self.mean = all_steps.mean(axis=0)
        # 2-2. 特徴量ごとの標準偏差を求める(ほぼ0なら1にして、0割りを防ぐ)
        self.std = np.where(all_steps.std(axis=0) < 1e-8, 1.0, all_steps.std(axis=0))
        # 2-3. (値 - 平均) / 標準偏差 を、系列ごとに計算する
        scaled_sequences = [self._scale(sequence) for sequence in sequences]

        # 3. ネットワークを組み立てる
        # 3-1. 乱数の種を決める(同じ種なら、重みの初期値とシャッフルの順番が同じになる)
        rng = np.random.default_rng(self.params["seed"])
        hidden, latent = self.params["hidden_size"], self.params["latent_dim"]
        # 3-2. エンコーダー(LSTM → 全結合で圧縮)を作る
        self.encoder = init_lstm(self.input_dim, hidden, rng)
        self.to_latent = init_network([hidden, latent], rng)
        # 3-3. デコーダー(圧縮を各時刻に入力 → LSTM → 全結合で復元)を作る
        self.decoder = init_lstm(latent, hidden, rng)
        self.to_output = init_network([hidden, self.input_dim], rng)

        # 4. 学習する(詳しい手順は _train を参照)
        self.loss_history = self._train(scaled_sequences, rng, on_epoch)

        # 5. 乖離とみなす閾値を決める  【判定 2(閾値は、学習の最後に1回だけ決める)】
        # 5-1. 学習に使った通常の系列の、再構成誤差を求める
        errors = self.reconstruction_error(sequences)
        # 5-2. その誤差の上位 (100 - anomaly_percentile)% の境目を、閾値にする
        self.anomaly_threshold = float(np.percentile(errors, self.params["anomaly_percentile"]))
        return self.loss_history

    def encode(self, sequences) -> np.ndarray:
        # 1. 系列ごとに、標準化して、圧縮ベクトル z を求める(系列数 × latent_dim)。長さが同じ系列は、まとめて計算する
        sequences = as_sequences(sequences)
        latent = np.zeros((len(sequences), self.params["latent_dim"]))
        for indices in group_by_length(sequences).values():
            x = np.stack([self._scale(sequences[index]) for index in indices])
            latent[indices] = self._encode_scaled(x)[0]
        return latent

    def decode(self, latent, lengths) -> list:
        # 1. 圧縮ベクトルから、指定した時刻数の系列を復元し、元のスケールに戻す(系列ごとの (T, D) のリスト)
        latent = np.asarray(latent, dtype=np.float64)
        if latent.ndim != 2 or latent.shape[0] != len(lengths):
            raise ValueError("圧縮ベクトルは (系列数, latent_dim) の2次元で、時刻数のリストと、系列数をそろえてください")
        restored = [None] * len(lengths)
        groups = {}
        for index, steps in enumerate(lengths):
            groups.setdefault(steps, []).append(index)
        for steps, indices in groups.items():
            decoded = self._decode_scaled(latent[indices], steps)[0]
            for row, index in enumerate(indices):
                restored[index] = decoded[row] * self.std + self.mean
        return restored

    def reconstruct(self, sequences) -> list:
        sequences = as_sequences(sequences)
        return self.decode(self.encode(sequences), [len(sequence) for sequence in sequences])

    def residual(self, sequences) -> list:
        # 元の値と復元後の値の差(系列ごとの (T, D)。どの時刻・どの特徴量がズレたかが分かる)
        sequences = as_sequences(sequences)
        return [sequence - restored for sequence, restored in zip(sequences, self.reconstruct(sequences))]

    def step_errors(self, sequences) -> list:
        # 時刻ごとの誤差(系列ごとの長さ T の配列)。標準化したスケールでの二乗誤差の、特徴量にわたる平均
        return [((residual / self.std) ** 2).mean(axis=1) for residual in self.residual(sequences)]

    def reconstruction_error(self, sequences) -> np.ndarray:
        # 系列ごとの誤差(1系列に1つ)。時刻ごとの誤差の平均  【判定 1】
        return np.array([errors.mean() for errors in self.step_errors(sequences)])

    def is_anomalous(self, sequences) -> np.ndarray:
        # 誤差が閾値以上なら、通常から外れている  【判定 3】
        return self.reconstruction_error(sequences) >= self.anomaly_threshold

    def describe(self, include_values: bool = False) -> dict:
        """各層の構成とパラメータ量を返す(include_values=True で値そのものも含める)"""
        hidden, latent = self.params["hidden_size"], self.params["latent_dim"]
        specs = [
            ("encoder", "LSTM", self.input_dim, hidden, self.encoder),
            ("encoder", "Linear", hidden, latent, self.to_latent[0]),
            ("decoder", "LSTM", latent, hidden, self.decoder),
            ("decoder", "Linear", hidden, self.input_dim, self.to_output[0]),
        ]
        layers = []
        for number, (part, kind, in_features, out_features, layer) in enumerate(specs, start=1):
            arrays = {name: value for name, value in layer.items()}
            layers.append({
                "layer_number": number, "part": part, "type": kind,
                "in_features": int(in_features), "out_features": int(out_features),
                "parameter_count": int(sum(value.size for value in arrays.values())),
                **{name: _statistics(value, include_values) for name, value in arrays.items()},
            })
        return {
            "model": "lstm_autoencoder",
            "input_dim": self.input_dim,
            "hidden_size": hidden,
            "latent_dim": latent,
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
        for part, layer in (("encoder", self.encoder), ("to_latent", self.to_latent[0]),
                            ("decoder", self.decoder), ("to_output", self.to_output[0])):
            for name, value in layer.items():
                arrays[f"{part}_{name}"] = value
        np.savez(directory / "weights.npz", **arrays)
        save_json(
            {
                "params": self.params,
                "input_dim": self.input_dim,
                "mean": self.mean.tolist(),
                "std": self.std.tolist(),
                "anomaly_threshold": self.anomaly_threshold,
                "loss_history": self.loss_history,
            },
            directory / "meta.json",
        )

    @classmethod
    def load(cls, directory) -> "LstmAutoencoder":
        # 1. メタ情報を読み、保存した重みを、層の形に戻す
        directory = Path(directory)
        meta = load_json(directory / "meta.json")
        model = cls(meta["params"])
        model.input_dim = meta["input_dim"]
        with np.load(directory / "weights.npz", allow_pickle=False) as weights:
            pick = lambda part, names: {name: weights[f"{part}_{name}"] for name in names}
            lstm_names, linear_names = ("weight_x", "weight_h", "bias"), ("weight", "bias")
            model.encoder = pick("encoder", lstm_names)
            model.to_latent = [pick("to_latent", linear_names)]
            model.decoder = pick("decoder", lstm_names)
            model.to_output = [pick("to_output", linear_names)]
        model.mean = np.array(meta["mean"])
        model.std = np.array(meta["std"])
        model.anomaly_threshold = meta["anomaly_threshold"]
        model.loss_history = meta["loss_history"]
        return model

    # ---------------- 内部の計算 ----------------
    def _scale(self, sequence: np.ndarray) -> np.ndarray:
        return (sequence - self.mean) / self.std

    def _encode_scaled(self, x: np.ndarray) -> tuple:
        """標準化した系列 x (B, T, D) を圧縮する。圧縮 z (B, latent_dim) と、逆伝播用の値を返す"""
        # 1. LSTM で系列を先頭から読み、最後の時刻の隠れ状態だけを取り出す  【学習 2: 圧縮】
        hidden_states, lstm_cache = lstm_forward(self.encoder, x)
        last_hidden = hidden_states[:, -1, :]
        # 2. 全結合で、圧縮 z にする
        latent, linear_cache = forward(self.to_latent, last_hidden)
        return latent, (lstm_cache, linear_cache, hidden_states.shape)

    def _decode_scaled(self, latent: np.ndarray, steps: int) -> tuple:
        """圧縮 z (B, latent_dim) から、標準化したスケールで、時刻数 steps の系列を復元する"""
        batch = latent.shape[0]
        # 1. z を、全ての時刻に、同じ値で入力する  【学習 3: 復元】
        repeated = np.repeat(latent[:, None, :], steps, axis=1)
        # 2. LSTM で時刻ごとの隠れ状態を作り、全結合で、時刻ごとに特徴量へ戻す(全時刻を1つの表にまとめて計算する)
        hidden_states, lstm_cache = lstm_forward(self.decoder, repeated)
        flat, linear_cache = forward(self.to_output, hidden_states.reshape(batch * steps, -1))
        return flat.reshape(batch, steps, -1), (lstm_cache, linear_cache, hidden_states.shape)

    def _parameter_arrays(self) -> list:
        return (lstm_parameter_arrays(self.encoder) + parameter_arrays(self.to_latent)
                + lstm_parameter_arrays(self.decoder) + parameter_arrays(self.to_output))

    def _loss_and_gradients(self, batch: list) -> tuple:
        """ミニバッチ(標準化した系列のリスト)の損失と、全ての重みの勾配(_parameter_arrays と同じ順)を求める"""
        # 1. 時刻数が同じ系列ごとに、表にまとめる(時刻数がばらばらでも、計算できる)
        groups = [np.stack([batch[index] for index in indices]) for indices in group_by_length(batch).values()]
        # 2. 損失は、バッチ全体の「系列 × 時刻 × 特徴量」の全マスの、二乗誤差の平均
        total_count = sum(group.size for group in groups)
        loss = 0.0
        grads = [np.zeros_like(array) for array in self._parameter_arrays()]
        for x in groups:
            # 2-1. 順伝播: 圧縮して、復元する
            latent, encoder_cache = self._encode_scaled(x)
            restored, decoder_cache = self._decode_scaled(latent, x.shape[1])
            # 2-2. 損失: 二乗誤差の合計(あとで、全マスの数で割る)  【学習 4】
            difference = restored - x
            loss += float(np.sum(difference ** 2)) / total_count
            # 2-3. 逆伝播: 復元 → デコーダー → 圧縮 z → エンコーダーの順にさかのぼる  【学習 5: 時間もさかのぼる】
            for total, grad in zip(grads, self._backward(encoder_cache, decoder_cache, 2.0 * difference / total_count)):
                total += grad
        return loss, grads

    def _backward(self, encoder_cache: tuple, decoder_cache: tuple, grad_restored: np.ndarray) -> list:
        encoder_lstm_cache, latent_cache, encoder_shape = encoder_cache
        decoder_lstm_cache, output_cache, decoder_shape = decoder_cache
        batch, steps, hidden = decoder_shape
        # 1. 復元の全結合 → デコーダーの LSTM(全時刻の隠れ状態への勾配を、時間をさかのぼって伝える)
        output_grads, grad_flat = backward(self.to_output, output_cache, grad_restored.reshape(batch * steps, -1))
        decoder_grads, grad_repeated = lstm_backward(self.decoder, decoder_lstm_cache, grad_flat.reshape(batch, steps, hidden))
        # 2. z は全ての時刻に同じ値で入力したので、各時刻から戻ってきた勾配を、全部足す
        grad_latent = grad_repeated.sum(axis=1)
        # 3. 圧縮の全結合 → エンコーダーの LSTM(最後の時刻の隠れ状態にだけ、勾配が入る)
        latent_grads, grad_last_hidden = backward(self.to_latent, latent_cache, grad_latent)
        grad_hidden_states = np.zeros(encoder_shape)
        grad_hidden_states[:, -1, :] = grad_last_hidden
        encoder_grads, _ = lstm_backward(self.encoder, encoder_lstm_cache, grad_hidden_states)
        # 4. _parameter_arrays と同じ順に並べる
        return (lstm_parameter_arrays(encoder_grads) + gradient_arrays(latent_grads)
                + lstm_parameter_arrays(decoder_grads) + gradient_arrays(output_grads))

    def _train(self, scaled_sequences: list, rng: np.random.Generator, on_epoch) -> list:
        # 1. 学習の道具をそろえる
        # 1-1. 更新する値(エンコーダーとデコーダーの、全ての重みとバイアス。配列そのものを持ち、その場で更新する)
        optimizer = Adam(self._parameter_arrays(), self.params["learning_rate"])
        batch_size, clip = self.params["batch_size"], self.params["gradient_clip"]
        count = len(scaled_sequences)
        history = []

        # 2. エポック(全系列を1周する単位)を、epochs 回繰り返す
        for epoch in range(self.params["epochs"]):
            # 2-1. 系列の並びをシャッフルする
            order = rng.permutation(count)
            epoch_loss = 0.0

            # 3. ミニバッチ(batch_size 本ずつ)に分けて、順に学習する
            for start in range(0, count, batch_size):
                # 3-1. 今回使う系列を取り出す
                batch = [scaled_sequences[index] for index in order[start:start + batch_size]]
                # 3-2. 順伝播と損失と逆伝播(勾配を求める)
                loss, grads = self._loss_and_gradients(batch)
                # 3-3. 勾配全体の大きさが clip を超えたら、向きはそのままで、clip に縮める
                #      (LSTM は、時間をさかのぼって勾配が積み重なるので、大きくなりすぎて学習が壊れるのを防ぐ)
                norm = float(np.sqrt(sum(np.sum(grad ** 2) for grad in grads)))
                if norm > clip:
                    grads = [grad * (clip / norm) for grad in grads]
                # 3-4. 重みを更新する: 勾配の逆向きに、少しだけ動かす(Adam)  【学習 6(3-3 のクリップのあと)】
                optimizer.step(grads)
                # 3-5. エポックの損失に、このバッチ分を足す(系列の数で重み付け)
                epoch_loss += loss * len(batch)

            # 4. このエポックの平均損失を記録する(学習曲線になる)
            history.append(epoch_loss / count)
            if on_epoch:
                on_epoch("lstm_autoencoder", epoch + 1, history[-1])

        # 5. 損失の履歴を返す
        return history
