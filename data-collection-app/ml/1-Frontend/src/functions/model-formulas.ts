// モデルごとの、計算の数式(KaTeX の書き方)。画面の「過程」に出す
// 実装(models/)に合わせて書く: AE は「全結合 + ReLU」で、最後の層だけ活性化なし。損失は MSE、最適化は Adam
import type { ParameterSet } from "@/functions/api-types";

export interface Formula { title: string; latex: string }

const AUTOENCODER_FORMULAS: Formula[] = [
  { title: "圧縮(エンコーダー)", latex: String.raw`\mathbf{z} = f_{\mathrm{enc}}(\mathbf{x}) = W_{L}\,\mathrm{ReLU}\!\left(\cdots \mathrm{ReLU}(W_{1}\mathbf{x}+\mathbf{b}_{1})\cdots\right)+\mathbf{b}_{L}` },
  { title: "復元(デコーダー)", latex: String.raw`\hat{\mathbf{x}} = f_{\mathrm{dec}}(\mathbf{z})` },
  { title: "学習の損失(MSE)", latex: String.raw`\mathcal{L} = \frac{1}{N}\sum_{n=1}^{N}\left\lVert \mathbf{x}_{n}-\hat{\mathbf{x}}_{n}\right\rVert^{2}` },
  { title: "乖離のスコア(再構成誤差)", latex: String.raw`e(\mathbf{x}) = \left\lVert \mathbf{x}-\hat{\mathbf{x}}\right\rVert^{2},\qquad e(\mathbf{x}) > \tau \Rightarrow \text{乖離あり}` },
  { title: "閾値 τ", latex: String.raw`\tau = \mathrm{Percentile}_{p}\left(\{e(\mathbf{x}_{n})\}_{n\in\text{通常}}\right)` },
];

const DAGMM_FORMULAS: Formula[] = [
  { title: "圧縮と復元(オートエンコーダー部分)", latex: String.raw`\mathbf{z}_{c} = f_{\mathrm{enc}}(\mathbf{x}),\qquad \hat{\mathbf{x}} = f_{\mathrm{dec}}(\mathbf{z}_{c})` },
  { title: "GMM に渡す値 z(圧縮 + 再構成の特徴)", latex: String.raw`\mathbf{z} = \left[\mathbf{z}_{c},\ \frac{\lVert\mathbf{x}-\hat{\mathbf{x}}\rVert}{\lVert\mathbf{x}\rVert},\ \cos(\mathbf{x},\hat{\mathbf{x}}),\ \log\!\left(1+\mathrm{MSE}\right)\right]` },
  { title: "所属の確率(推定ネットワーク)", latex: String.raw`\boldsymbol{\gamma} = \mathrm{softmax}\left(\mathrm{MLP}(\mathbf{z})\right)` },
  { title: "混合ガウス分布の重み・中心・共分散", latex: String.raw`\phi_{k}=\frac{1}{N}\sum_{n}\gamma_{nk},\quad \boldsymbol{\mu}_{k}=\frac{\sum_{n}\gamma_{nk}\mathbf{z}_{n}}{\sum_{n}\gamma_{nk}},\quad \Sigma_{k}=\frac{\sum_{n}\gamma_{nk}(\mathbf{z}_{n}-\boldsymbol{\mu}_{k})(\mathbf{z}_{n}-\boldsymbol{\mu}_{k})^{\top}}{\sum_{n}\gamma_{nk}}` },
  { title: "エネルギー(異常度。大きいほど異常)", latex: String.raw`E(\mathbf{z}) = -\log\sum_{k}\phi_{k}\,\mathcal{N}\!\left(\mathbf{z}\mid\boldsymbol{\mu}_{k},\Sigma_{k}\right)` },
  { title: "学習の損失", latex: String.raw`\mathcal{L} = \frac{1}{N}\sum_{n}\lVert\mathbf{x}_{n}-\hat{\mathbf{x}}_{n}\rVert^{2} + \lambda_{1}\frac{1}{N}\sum_{n}E(\mathbf{z}_{n}) + \lambda_{2}\sum_{k}\sum_{d}\frac{1}{(\Sigma_{k})_{dd}}` },
  { title: "閾値 τ", latex: String.raw`E(\mathbf{z}) > \tau \Rightarrow \text{乖離あり},\qquad \tau = \mathrm{Percentile}_{p}\left(\{E(\mathbf{z}_{n})\}_{n\in\text{通常}}\right)` },
];

const SVM_OBJECTIVE: Formula = {
  title: "学習(マージン最大化)",
  latex: String.raw`\min_{\mathbf{w},b,\xi}\ \frac{1}{2}\lVert\mathbf{w}\rVert^{2} + C\sum_{i}\xi_{i}\quad \text{s.t.}\ y_{i}\left(\mathbf{w}^{\top}\phi(\mathbf{x}_{i})+b\right)\ge 1-\xi_{i},\ \xi_{i}\ge 0`,
};
const SVM_DECISION: Formula = {
  title: "判定(サポートベクターの重み付き和)",
  latex: String.raw`f(\mathbf{x}) = \sum_{i\in \mathrm{SV}}\alpha_{i}y_{i}K(\mathbf{x}_{i},\mathbf{x})+b`,
};
const SVM_KERNELS: Record<string, Formula> = {
  rbf: { title: "カーネル(rbf)", latex: String.raw`K(\mathbf{x},\mathbf{x}') = \exp\!\left(-\gamma\left\lVert\mathbf{x}-\mathbf{x}'\right\rVert^{2}\right)` },
  linear: { title: "カーネル(linear)", latex: String.raw`K(\mathbf{x},\mathbf{x}') = \mathbf{x}^{\top}\mathbf{x}'` },
  poly: { title: "カーネル(poly)", latex: String.raw`K(\mathbf{x},\mathbf{x}') = \left(\gamma\,\mathbf{x}^{\top}\mathbf{x}'+r\right)^{d}` },
  sigmoid: { title: "カーネル(sigmoid)", latex: String.raw`K(\mathbf{x},\mathbf{x}') = \tanh\!\left(\gamma\,\mathbf{x}^{\top}\mathbf{x}'+r\right)` },
};

const CLUSTERING_FORMULAS: Record<string, Formula[]> = {
  ward: [
    { title: "ウォード法(併合のコスト)", latex: String.raw`\Delta(A,B) = \frac{|A|\,|B|}{|A|+|B|}\left\lVert\bar{\mathbf{x}}_{A}-\bar{\mathbf{x}}_{B}\right\rVert^{2}` },
    { title: "サブタイプの判定(最も近い中心)", latex: String.raw`k^{*} = \arg\min_{k}\left\lVert\mathbf{x}-\mathbf{c}_{k}\right\rVert^{2}` },
  ],
  kmeans: [
    { title: "KMeans(クラスタ内の二乗和を最小化)", latex: String.raw`\min_{\{\mathbf{c}_{k}\}}\sum_{k}\sum_{\mathbf{x}\in C_{k}}\left\lVert\mathbf{x}-\mathbf{c}_{k}\right\rVert^{2}` },
    { title: "サブタイプの判定(最も近い中心)", latex: String.raw`k^{*} = \arg\min_{k}\left\lVert\mathbf{x}-\mathbf{c}_{k}\right\rVert^{2}` },
  ],
  gmm: [
    { title: "GMM(混合ガウス分布)", latex: String.raw`p(\mathbf{x}) = \sum_{k}\pi_{k}\,\mathcal{N}\!\left(\mathbf{x}\mid\boldsymbol{\mu}_{k},\Sigma_{k}\right)` },
    { title: "サブタイプの判定(最も近い中心)", latex: String.raw`k^{*} = \arg\min_{k}\left\lVert\mathbf{x}-\boldsymbol{\mu}_{k}\right\rVert^{2}` },
  ],
};

// モデルとパラメータから、数式の一覧を返す(パラメータが無いときは、既定の式)
export function formulasOf(model: string, parameters: ParameterSet | null): Formula[] {
  if (model === "autoencoder") return AUTOENCODER_FORMULAS;
  if (model === "dagmm") return DAGMM_FORMULAS;
  if (model === "svm") {
    const kernel = String(parameters?.svm?.kernel ?? "rbf");
    return [SVM_OBJECTIVE, SVM_DECISION, SVM_KERNELS[kernel] ?? SVM_KERNELS.rbf];
  }
  if (model === "clustering") return CLUSTERING_FORMULAS[String(parameters?.clustering?.method ?? "ward")] ?? CLUSTERING_FORMULAS.ward;
  return [];
}
