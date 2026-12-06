// モデルの中で「どの関数を、どの順で通るか」を、部品の並びにする(画面で、矢印つきの図にする)
import type { Architecture, ParameterSet } from "@/functions/api-types";

export type StepKind = "data" | "layer" | "activation" | "calc" | "loss" | "decision";

export interface ChainStep { kind: StepKind; title: string; detail?: string }

const KIND_LABELS: Record<StepKind, string> = {
  data: "データ", layer: "全結合層", activation: "活性化関数", calc: "計算", loss: "損失・学習", decision: "判定",
};
export const kindLabel = (kind: StepKind) => KIND_LABELS[kind];

// ニューラルネットの層を、そのまま並べる(Linear は全結合、ReLU は 0 未満を 0 にする関数)
function networkSteps(architecture: Architecture): ChainStep[] {
  const layers = architecture.autoencoder?.layers ?? [];
  const steps: ChainStep[] = [];
  let previousPart = "";
  for (const layer of layers) {
    if (previousPart === "encoder" && layer.part === "decoder") steps.push({ kind: "data", title: "z(圧縮)", detail: `${architecture.autoencoder?.latent_dim}次元` });
    previousPart = layer.part;
    const side = layer.part === "encoder" ? "圧縮" : "復元";
    if (layer.type === "Linear") steps.push({ kind: "layer", title: `${layer.in_features}→${layer.out_features}`, detail: `${side}の全結合層(重み+偏り)` });
    else if (layer.type === "ReLU") steps.push({ kind: "activation", title: "ReLU", detail: "負の値を 0 にする: max(0, x)" });
    else steps.push({ kind: "activation", title: layer.type });
  }
  return steps;
}

function layerSteps(sizes: number[], side: string): ChainStep[] {
  const steps: ChainStep[] = [];
  for (let i = 0; i < sizes.length - 1; i++) {
    steps.push({ kind: "layer", title: `${sizes[i]}→${sizes[i + 1]}`, detail: `${side}の全結合層` });
    if (i < sizes.length - 2) steps.push({ kind: "activation", title: "ReLU", detail: "負の値を 0 にする: max(0, x)" });
  }
  return steps;
}

export function chainOf(model: string, architecture: Architecture, parameters: ParameterSet | null): ChainStep[] {
  const ae = architecture.autoencoder;
  const dagmm = architecture.dagmm;
  if (model === "autoencoder" && ae) {
    return [
      { kind: "data", title: "x(入力)", detail: `${ae.input_dim}次元` }, ...networkSteps(architecture),
      { kind: "data", title: "x̂(復元)", detail: `${ae.input_dim}次元` },
      { kind: "loss", title: "MSE", detail: "学習: 元と復元の二乗誤差を小さくする(最適化は Adam)" },
      { kind: "decision", title: "誤差 > 閾値", detail: `誤差が大きければ「乖離あり」。閾値 ${ae.input_dim ? "τ" : ""} は通常データの誤差のパーセンタイル` },
    ];
  }
  if (model === "dagmm" && dagmm) {
    const half = dagmm.layer_sizes;
    return [
      { kind: "data", title: "x(入力)", detail: `${dagmm.input_dim}次元` }, ...layerSteps(half, "圧縮"),
      { kind: "data", title: "z_c(圧縮)", detail: `${dagmm.latent_dim}次元` },
      ...layerSteps([...half].reverse(), "復元"),
      { kind: "calc", title: "再構成の特徴 3つ", detail: "相対誤差・コサイン類似度・log(1+MSE)" },
      { kind: "data", title: "z(連結)", detail: `${dagmm.gmm_input_dim}次元 = 圧縮 + 3` },
      { kind: "activation", title: "softmax", detail: `推定ネットワーク(MLP)が、${dagmm.n_components}個のガウス分布への所属確率を出す` },
      { kind: "calc", title: `混合ガウス ×${dagmm.n_components}`, detail: "重み φ・中心 μ・共分散 Σ を求める" },
      { kind: "calc", title: "エネルギー E(z)", detail: "−log(ガウス分布の重み付き和)。大きいほど異常" },
      { kind: "loss", title: "復元+E+共分散罰則", detail: "学習の損失(λ1, λ2 で重みづけ)" },
      { kind: "decision", title: "E > 閾値", detail: "通常データのパーセンタイルを閾値にする" },
    ];
  }
  if (model === "svm" && architecture.svm) {
    const kernel = String(parameters?.svm?.kernel ?? "rbf");
    const kernelDetail: Record<string, string> = {
      rbf: "exp(−γ‖x−x′‖²): 近いほど 1 に近い", linear: "xᵀx′: 内積", poly: "(γxᵀx′+r)^d", sigmoid: "tanh(γxᵀx′+r)",
    };
    return [
      { kind: "data", title: "入力の特徴量" },
      { kind: "activation", title: `カーネル ${kernel}`, detail: kernelDetail[kernel] },
      { kind: "calc", title: `サポートベクター ${architecture.svm.total_support_vectors}個`, detail: "境界に近い点だけが、判定に使われる" },
      { kind: "loss", title: "マージン最大化", detail: `学習: ½‖w‖² + C·Σξ(C=${String(parameters?.svm?.C ?? "")})` },
      { kind: "decision", title: "状態(クラス)", detail: "判定値 f(x) が最大のクラス" },
    ];
  }
  if (model === "clustering") {
    return Object.entries(architecture.clustering).flatMap(([label, info]) => [
      { kind: "calc" as StepKind, title: `${label}: ${info.method}`, detail: `${info.method} でサブタイプに分ける` },
      { kind: "decision" as StepKind, title: `${info.cluster_count}種類`, detail: "最も近い中心(クラスタ)の番号がサブタイプ" },
    ]);
  }
  return [];
}
