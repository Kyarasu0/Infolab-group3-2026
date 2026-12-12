"""AE の重みの初期値を図にする(models/autoencoder/README.md の 3-1 / 3-3 の図)

作る図:
  1. initial_weights_flow.png: 入力 → 1層目 → 2層目 → 3層目 の順に、重みと値が進む様子(表の見方)
  2. initial_weights.png: seed が違うと初期値が変わること、初期値の分布
  3. autoencoder_hourglass.png: ネットワーク全体の形(砂時計)と、初期値の線

実行: PYTHONPATH=. python3 tools/plot_ae_initial_weights.py
matplotlib が必要(プロジェクトの依存には入れていない。図を作り直すときだけ使う)。
"""
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Rectangle

from models.autoencoder.autoencoder import build_layer_sizes, init_network

IMAGE_DIR = Path("models/autoencoder/images")
plt.rcParams["font.family"] = ["Noto Sans CJK JP", "sans-serif"]
COLOR_MAP = "RdBu_r"        # 赤 = 正、青 = 負、白 = 0

# README の例と同じ形(入力16・圧縮4・中間層2 → 16, 10, 6, 4)
SIZES = build_layer_sizes(16, 4, 2)


def make_weights(seed: int) -> list:
    return init_network(SIZES, np.random.default_rng(seed))


# ---------------- 図1: 入力から順に進む ----------------
CELL = 0.3          # 1マスの大きさ(インチ)
FIGURE_WIDTH, FIGURE_HEIGHT = 16.6, 5.9


def add_cells(figure, left: float, top: float, values: np.ndarray, vmax: float, ticks: bool = False):
    """左上が (left, top) インチの位置に、values(2次元)を1マス CELL の大きさで描く"""
    rows, cols = values.shape
    axis = figure.add_axes([left / FIGURE_WIDTH, 1 - (top + rows * CELL) / FIGURE_HEIGHT,
                            cols * CELL / FIGURE_WIDTH, rows * CELL / FIGURE_HEIGHT])
    axis.imshow(values, cmap=COLOR_MAP, vmin=-vmax, vmax=vmax, aspect="auto")
    axis.set_xticks(np.arange(cols) if ticks else [], [str(j + 1) for j in range(cols)] if ticks else [])
    axis.set_yticks(np.arange(rows) if ticks else [], [str(i + 1) for i in range(rows)] if ticks else [])
    axis.tick_params(labelsize=6, length=0, pad=2)
    axis.set_xticks(np.arange(-0.5, cols, 1), minor=True)
    axis.set_yticks(np.arange(-0.5, rows, 1), minor=True)
    axis.grid(which="minor", color="white", linewidth=0.8)
    axis.tick_params(which="minor", length=0)
    for spine in axis.spines.values():
        spine.set_linewidth(0.5)
    return axis


def arrow(figure, start: tuple, end: tuple, rad: float = 0.0) -> None:
    """インチ座標(左上が原点)の start から end へ矢印を引く"""
    to_figure = lambda point: (point[0] / FIGURE_WIDTH, 1 - point[1] / FIGURE_HEIGHT)
    figure.add_artist(FancyArrowPatch(
        to_figure(start), to_figure(end), transform=figure.transFigure, arrowstyle="-|>", mutation_scale=14,
        connectionstyle=f"arc3,rad={rad}", color="#444444", linewidth=1.4))


def plot_flow() -> None:
    # 1. 1層目から順に、重み W(出力 × 入力)を作り、例の入力を流して、各層の出力を求める
    layers = make_weights(0)[:3]                        # エンコーダー(16→10→6→4)
    x = np.random.default_rng(123).normal(size=SIZES[0])
    vectors, pre_activations = [x], []
    for index, layer in enumerate(layers):
        u = vectors[-1] @ layer["weight"].T + layer["bias"]      # u = h W^T + b
        pre_activations.append(u)
        vectors.append(u if index == len(layers) - 1 else np.maximum(0.0, u))    # 最後の層以外は ReLU
    example = int(np.argmax(pre_activations[0]))                 # 例にする、1層目の出力(正になるもの)
    weight_limit = max(np.abs(layer["weight"]).max() for layer in layers)
    value_limit = max(np.abs(v).max() for v in vectors)

    # 2. 層ごとに、「入力(上の帯)・重み W(表)・出力(右の帯)」を、左から順に並べる
    figure = plt.figure(figsize=(FIGURE_WIDTH, FIGURE_HEIGHT))
    strip_top, matrix_top = 1.15, 1.15 + CELL + 0.12
    left = 0.8
    previous_strip = None
    titles = ["① 入力 → 1層目", "② 1層目 → 2層目", "③ 2層目 → 3層目(圧縮 z)"]
    for index, layer in enumerate(layers):
        out_dim, in_dim = layer["weight"].shape
        matrix_width = in_dim * CELL
        # 2-1. 入力のベクトル(横に並べる。表の列と、位置をそろえる)
        add_cells(figure, left, strip_top, vectors[index][None, :], value_limit, ticks=True)
        input_strip_left = (left, strip_top + CELL / 2)
        # 2-2. 重み W(行 = 出力のユニット、列 = 入力のユニット)
        axis = add_cells(figure, left, matrix_top, layer["weight"], weight_limit, ticks=True)
        # 2-3. 出力のベクトル(縦に並べる。表の行と、位置をそろえる)
        strip_left = left + matrix_width + 0.18
        add_cells(figure, strip_left, matrix_top, vectors[index + 1][:, None], value_limit)
        # 2-4. 見出し
        figure.text((left + matrix_width / 2) / FIGURE_WIDTH, 1 - 0.45 / FIGURE_HEIGHT, titles[index],
                    ha="center", fontsize=11, fontweight="bold")
        figure.text((left + matrix_width / 2) / FIGURE_WIDTH, 1 - 0.78 / FIGURE_HEIGHT,
                    f"W{index + 1}({out_dim}行 × {in_dim}列)", ha="center", fontsize=9)
        figure.text(left / FIGURE_WIDTH, 1 - (strip_top - 0.05) / FIGURE_HEIGHT, f"入力 {in_dim}個",
                    ha="left", va="bottom", fontsize=8)
        figure.text((strip_left + CELL / 2) / FIGURE_WIDTH, 1 - (matrix_top - 0.05) / FIGURE_HEIGHT,
                    f"出力\n{out_dim}個" + ("" if index == len(layers) - 1 else "\n(ReLU後)"),
                    ha="center", va="bottom", fontsize=8)
        axis.set_xlabel("列 = 入力ユニット(前の層)の番号", fontsize=8)
        axis.set_ylabel("行 = 出力ユニット(次の層)の番号", fontsize=8)
        # 2-5. 例にする出力の行を囲む(1層目だけ)
        if index == 0:
            axis.add_patch(Rectangle((-0.5, example - 0.5), in_dim, 1, fill=False, edgecolor="black", linewidth=2))
            output_axis = figure.axes[-1]
            output_axis.add_patch(Rectangle((-0.5, example - 0.5), 1, 1, fill=False, edgecolor="black", linewidth=2))
        # 2-6. 前の層の出力の帯から、この層の入力の帯へ、矢印を引く
        if previous_strip is not None:
            arrow(figure, previous_strip, (left - 0.35, strip_top + CELL / 2), rad=-0.3)
            figure.text((previous_strip[0] + left) / 2 / FIGURE_WIDTH, 1 - (strip_top - 0.12) / FIGURE_HEIGHT,
                        "そのまま次の層の入力へ", ha="center", va="bottom", fontsize=8, color="#444444")
        previous_strip = (strip_left + CELL + 0.05, matrix_top + out_dim * CELL / 2)
        left = strip_left + CELL + 2.05

    # 3. 例にした出力の計算を、実際の値で書く
    u, h = pre_activations[0][example], vectors[1][example]
    clipped = int(np.argmin(pre_activations[0]))
    figure.text(
        0.02, 1 - 5.05 / FIGURE_HEIGHT,
        f"例: 1層目の出力 {example + 1}(黒枠)は、W1 の {example + 1} 行目(16個の重み)と、入力 x(16個)の、"
        f"かけ算の合計に、偏り b を足したもの。\n"
        f"　　出力{example + 1} = ReLU( W[{example + 1},1]×x[1] + W[{example + 1},2]×x[2] + … + W[{example + 1},16]×x[16] + b[{example + 1}] )"
        f" = ReLU({u:.2f}) = {h:.2f}\n"
        f"　　ReLU は、負の値を 0 にする(例: 出力{clipped + 1} は {pre_activations[0][clipped]:.2f} → 0)。"
        f"最後の層(③)だけ ReLU が無いので、負の値のまま z になる。\n"
        f"　　色は、赤 = 正、青 = 負、白 = 0。重み W と、入力・出力の値は、別の色の濃さ。番号は 1 から数える(偏り b は、全て 0 から始める)。",
        ha="left", va="top", fontsize=9, linespacing=1.6)
    figure.savefig(IMAGE_DIR / "initial_weights_flow.png", dpi=130)


# ---------------- 図2: seed と、初期値の分布 ----------------
def plot_seed_and_distribution() -> None:
    # 1. 1層目の W(10 × 16)を、seed ごとに作る
    weights = {seed: make_weights(seed)[0]["weight"] for seed in (0, 1)}
    limit = np.abs(np.concatenate([w.ravel() for w in weights.values()])).max()
    figure, axes = plt.subplots(1, 3, figsize=(14, 4), layout="constrained", gridspec_kw={"width_ratios": [1, 1, 1.2]})

    # 2. 左2つ: W1 の中身。seed が違うと、別の値になる
    for axis, seed in zip(axes[:2], weights):
        image = axis.imshow(weights[seed], cmap=COLOR_MAP, vmin=-limit, vmax=limit)
        axis.set_title(f"seed = {seed} の W1(10行 × 16列)")
        axis.set_xlabel("列 = 入力のユニットの番号(16個)")
        axis.set_ylabel("行 = 出力のユニットの番号(10個)")
        axis.set_xticks(range(16), [str(j + 1) for j in range(16)], fontsize=6)
        axis.set_yticks(range(10), [str(i + 1) for i in range(10)], fontsize=6)
    figure.colorbar(image, ax=axes[:2], shrink=0.85, label="重みの値")

    # 3. 右: seed=0 の値の分布と、理論上の正規分布(平均 0・標準偏差 sqrt(2 / 入力の次元))
    values = weights[0].ravel()
    sigma = np.sqrt(2.0 / SIZES[0])
    grid = np.linspace(-4 * sigma, 4 * sigma, 200)
    axes[2].hist(values, bins=16, density=True, color="#6aa0d8", edgecolor="white",
                 label=f"seed=0 の160個(標準偏差 {values.std():.2f})")
    axes[2].plot(grid, np.exp(-grid ** 2 / (2 * sigma ** 2)) / (sigma * np.sqrt(2 * np.pi)), color="#d9534f",
                 label=f"正規分布(標準偏差 {sigma:.2f})")
    axes[2].set_title("初期値の分布(偏り b は、全て 0)")
    axes[2].set_xlabel("重みの値")
    axes[2].set_ylabel("密度")
    axes[2].set_ylim(0, 1.7)
    axes[2].legend(fontsize=8, loc="upper right")
    figure.savefig(IMAGE_DIR / "initial_weights.png", dpi=130, bbox_inches="tight")


# ---------------- 図3: ネットワーク全体(砂時計の形) ----------------
def plot_hourglass() -> None:
    # 1. 実際の初期化と同じ順(エンコーダー → デコーダー)で、重みを作る
    rng = np.random.default_rng(0)
    layers = init_network(SIZES, rng) + init_network(SIZES[::-1], rng)
    column_sizes = SIZES + SIZES[::-1][1:]                       # 16, 10, 6, 4, 6, 10, 16
    limit = max(np.abs(layer["weight"]).max() for layer in layers)

    # 2. ユニット(丸)の位置: 列ごとに縦中央にそろえる(だから、砂時計の形になる)
    spacing = 0.6
    positions = [[(column, (size - 1) / 2 * spacing - index * spacing) for index in range(size)]
                 for column, size in enumerate(column_sizes)]
    figure, axis = plt.subplots(figsize=(13, 7.2))

    # 3. 線(重み): 前の層のユニット j から、次の層のユニット i へ。色 = 値の正負、太さ = 大きさ
    cmap = plt.get_cmap(COLOR_MAP)
    for column, layer in enumerate(layers):
        for i, end in enumerate(positions[column + 1]):
            for j, start in enumerate(positions[column]):
                weight = layer["weight"][i, j]
                axis.plot([start[0], end[0]], [start[1], end[1]], color=cmap(0.5 + 0.5 * weight / limit),
                          linewidth=0.3 + 1.6 * abs(weight) / limit, alpha=0.55, zorder=1)

    # 4. ユニット(丸)。ReLU を通る層は濃い色、通らない層(圧縮 z と、復元 x̂)は白抜き
    for column, points in enumerate(positions):
        has_relu = column in (1, 2, 4, 5)
        axis.scatter([p[0] for p in points], [p[1] for p in points], s=150, zorder=2,
                     color="#3f6fb5" if has_relu else "white", edgecolor="#1f3b66", linewidth=1.2)

    # 5. 列の名前(下)と、重みの名前(上)
    names = ["入力 x̃", "1層目", "2層目", "3層目\n圧縮 z", "4層目", "5層目", "6層目\n復元 x̂"]
    top = column_sizes[0] / 2 * spacing + 0.3
    bottom = -top - 0.2
    for column, (size, name) in enumerate(zip(column_sizes, names)):
        axis.text(column, bottom, f"{name}\n{size}個", ha="center", va="top", fontsize=10)
        if column > 0:        # 入力は層ではないので、ReLU の有無は書かない
            axis.text(column, bottom - 1.5, "ReLU あり" if column in (1, 2, 4, 5) else "ReLU なし", ha="center",
                      va="top", fontsize=8, color="#3f6fb5" if column in (1, 2, 4, 5) else "#666666")
    for column in range(len(layers)):
        axis.text(column + 0.5, top + 0.05, f"W{column + 1}\n({column_sizes[column + 1]}×{column_sizes[column]})",
                  ha="center", va="bottom", fontsize=8)

    # 6. エンコーダー(圧縮)とデコーダー(復元)の範囲を、括弧で示す
    for start, end, label in ((0, 3, "エンコーダー(圧縮): 少しずつ小さくする"), (3, 6, "デコーダー(復元): 逆に、少しずつ大きくする")):
        axis.annotate("", xy=(end, top + 0.95), xytext=(start, top + 0.95),
                      arrowprops=dict(arrowstyle="<->", color="#444444"))
        axis.text((start + end) / 2, top + 1.05, label, ha="center", va="bottom", fontsize=11, fontweight="bold")
    axis.set_xlim(-0.5, 6.5)
    axis.set_ylim(bottom - 2.5, top + 1.8)
    axis.axis("off")
    figure.savefig(IMAGE_DIR / "autoencoder_hourglass.png", dpi=130, bbox_inches="tight")


IMAGE_DIR.mkdir(parents=True, exist_ok=True)
plot_flow()
plot_hourglass()
plot_seed_and_distribution()
print("保存しました:", IMAGE_DIR)
