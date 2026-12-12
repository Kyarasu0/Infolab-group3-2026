// バックエンドAPIの入出力の型
export type Mode = "train" | "predict";

export interface Metrics {
  accuracy: number;
  macro_precision: number;
  macro_recall: number;
  macro_f1: number;
  anomaly_detection_rate: number;
  normal_false_alarm_rate: number;
  cluster_silhouette: number | null;
}

export interface ScenarioSummary {
  name: string;
  description: string;
  trained: boolean;
  metrics: Metrics | null;
}

export interface JobStatus {
  state: "idle" | "running" | "finished" | "failed";
  kind?: string;
  scenario?: string;
  epoch?: number;
  autoencoder_loss: number[];
  error?: string;
}

export interface LayerDescription {
  layer_number: number;
  part: string;
  type: string;
  parameter_count: number;
  in_features?: number;
  out_features?: number;
  weight?: { shape: number[]; mean: number; std: number; min: number; max: number };
}

// シナリオの md の [input | features:, labels:][output | ...](labels が null なら教師なし)
export interface StageIo { features: string[]; labels: string[] | null; outputs: string[] }
export interface PipelineStage { model: string; input?: string; io?: StageIo }

export interface Architecture {
  scenario: string;
  pipeline: PipelineStage[];
  input_dim: number;
  feature_dim?: number;
  autoencoder?: {
    input_dim: number;
    latent_dim: number;
    layer_sizes: number[];
    total_parameters: number;
    layers: LayerDescription[];
  };
  dagmm?: { input_dim: number; latent_dim: number; layer_sizes: number[]; gmm_input_dim: number; n_components: number; component_weights: number[]; total_parameters: number; anomaly_threshold: number };
  svm?: { total_support_vectors: number; support_vectors_per_class: Record<string, number> };
  clustering: Record<string, { method: string; cluster_count: number }>;
}

// 窓の件数(通常・異常。異常は状態ごと)
export interface DataCounts { windows: number; normal: number; abnormal: number; by_state: Record<string, number> }

// モデル単体の成功率(ほかのモデルの判定を通さずに測った値)
export interface PerModelMetrics {
  detector?: { model: "autoencoder" | "dagmm"; accuracy: number; balanced_accuracy: number; detection_rate: number; false_alarm_rate: number; roc_auc: number; n_abnormal: number; n_normal: number };
  svm?: { accuracy: number; macro_f1: number; n: number };
  clustering?: { per_state: Record<string, { silhouette: number | null; windows: number; clusters: number }> };
}

export interface ScenarioResult {
  history: { autoencoder_loss: number[] };
  metrics: Metrics;
  data?: { total: DataCounts; train: DataCounts; test: DataCounts };   // 学習に使ったデータの件数
  parameters?: ParameterSet;     // 学習に使った調整用の値
  per_model?: PerModelMetrics;   // 古い結果には無い(学習し直すと出る)
}

// シナリオの、使うデータ・評価方法(k分割交差検証)・分割ごとの学習と評価の件数
export interface ScenarioEvaluation {
  scenario: string;
  data: {
    dataset: string | null;          // null は、いつものDB
    high_score: number;              // 疲労かストレスのスコアが、この点以上を「高い」とみなす
    feature_names: string[];
    uses_answers: boolean;           // 答え(スコア)も、SVMの入力にするか
    total: DataCounts | null;        // 学習データが無いときは null
  };
  evaluation: {
    plan: string; description: string; method: string; k: number;
    effective_k: number;             // 作業の数が足りないとき、k を小さくした値
    stratified: boolean; seed: number;
  };
  folds: { fold: number; train: DataCounts; test: DataCounts }[];
  summary: { train_windows: number; test_windows: number; test_normal: number; test_abnormal: number;
             test_by_state: Record<string, number> } | null;
  message: string | null;            // 件数を出せない理由
}

// 評価計画(k交差検証など)
export interface EvaluationPlan {
  name: string;
  description: string;
  method: string;
}

// {モデル名: {パラメータ名: 値}}
export type ParameterSet = Record<string, Record<string, string | number | null>>;

export type MetricSummary = Record<string, { mean: number; std: number } | null>;

export interface RecordSummary {
  id: string;
  created_at: string;
  run_key: string;
  scenario: string;
  evaluation_plan: string;
  summary: MetricSummary;
  note: string;
}

export interface ExperimentRecord extends RecordSummary {
  parameters: ParameterSet;
  folds: { fold: number; metrics: Record<string, number | null> }[];
  seconds: number;
  git_commit: string | null;
}

export interface RunExperimentRequest {
  scenario: string;
  evaluation_plan: string;
  parameters?: ParameterSet;
  note?: string;
  force?: boolean;
}

export type RunExperimentResponse =
  | { status: "started" }
  | { status: "exists"; record: RecordSummary };

// パラメータの日本語名と説明(モデルごと)
export interface ParameterDescriptions {
  [model: string]: {
    model: { label: string; description: string };
    parameters: Record<string, { label: string; description: string }>;
  };
}

// グラフ用のデータ
export interface ScatterPoint { x: number; y: number; group: string; subtype: number | null }
export interface ScatterData {
  input: string;
  total_points: number;
  shown_points: number;
  points: ScatterPoint[];
  explained_variance_ratio: number[];
}
export interface ErrorDistribution {
  threshold: number;
  bin_edges: number[];
  ratios: Record<string, number[]>;
  counts: Record<string, number>;
}
export interface DataSummary {
  normal_count: number;
  labeled_count: number;
  feature_count: number;
  counts: Record<string, number>;
  features: Record<string, { mean: number[]; std: number[] }>;
}

// 全体用MLの、学習の対象(全員なら user_id は null)と、検知モードで使うシナリオ
export interface ScopeInfo { user_id: string | null; users: string[] }
export interface DetectionInfo { scenario: string; trained: boolean }
