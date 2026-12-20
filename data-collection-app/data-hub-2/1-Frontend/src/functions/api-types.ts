// ==========================================
// functions/api-types.ts
// APIでやり取りするデータの型(3-Shared/README.md の「データの形」と同じ)
// ==========================================

// 特徴量の答え方(3-Shared/concept/feature-kinds.json の name)
export type FeatureKind = "scale" | "number" | "choice" | "text";

export interface Feature {
  id: number;
  name: string;
  description: string;
  kind: FeatureKind;
  options: string[];              // choice の選択肢
  min_value: number | null;       // number の最小・最大(決めなければ null)
  max_value: number | null;
  unit: string;
  form_count: number;             // 使われているフォームの数
  created_at: string;
  updated_at: string;
}

// 特徴量を作る・編集するときに送るもの
export interface FeatureInput {
  name: string;
  description: string;
  kind: FeatureKind;
  options: string[];
  min_value: number | null;
  max_value: number | null;
  unit: string;
}

// 共有されているフォーム(data-hub-2/forms/*.json)。status: new(取り込める) / imported(取り込み済み) / conflict(取り込めない) / invalid(ファイルの形がおかしい)
export type FormTemplateStatus = "new" | "imported" | "conflict" | "invalid";

export interface FormTemplate {
  file: string;                   // ファイル名(取り込むときに指定する)
  name: string;
  data_folder: string;
  before_count: number;
  after_count: number;
  status: FormTemplateStatus;
  reason: string | null;          // conflict・invalid の理由
}

// フォームの書き出しの結果(path は data-hub-2/forms/xxx.json)
export interface ExportResult { file: string; path: string; definition: unknown }

// 利用者(削除は無い。参加を終えた人は、active を false にする)
export interface User {
  user_id: string;                // 英小文字・数字・- _ の32文字まで。計測データのフォルダ名になる
  display_name: string;
  active: boolean;                // 参加中か(false の人は、スタートで選べない)
  note: string;
  record_count: number;
  created_at: string;
  updated_at: string;
}

// 登録するときに送るもの(display_name・note・active は省略できる)
export interface UserCreateInput { user_id: string; display_name?: string; note?: string; active?: boolean }
// 直すときに送るもの(送った項目だけ書き換わる)
export type UserUpdateInput = Partial<Pick<User, "display_name" | "note" | "active">>;

// 計測の環境(センサの貼り方・机・PC などのまとまり。削除は無い。使わなくなったものは、active を false にする)
export type SensorName = "adxl345" | "adxl355";
export interface Environment {
  id: number;
  name: string;                   // 重ならない
  sensor: SensorName;
  note: string;                   // 置き場所・机・PC などの説明
  active: boolean;                // 使っているか
  calibration: EnvironmentCalibration;
  threshold: EnvironmentThreshold | null;   // 閾値決めの寿司打から決めて、使っている閾値(なければ null)
  tuning_games: number;                     // 閾値決めの寿司打の記録の数
  created_at: string;
  updated_at: string;
}
// 環境の基準(使える準備の直近の回数ぶんの、項目ごとの中央値)。g は重力加速度の単位
export interface EnvironmentReference {
  threshold_g: number; noise_mg: number; floor_ref_g: number; effective_rate_hz: number;
  amp_max_g: number; centroid_lo_hz: number; centroid_hi_hz: number; peak_median_g: number;
  gravity: number[]; gravity_g: number;
  based_on: number;               // 何回ぶんの中央値か
}
// 環境ごとの、計測の準備の貯まり具合。ready が true なら、基準(reference)ができている
export interface EnvironmentCalibration { usable_count: number; required: number; ready: boolean; reference: EnvironmentReference | null }
// 準備の記録1件(基準に使えたかつき)
export interface EnvironmentCalibrationRecord {
  id: number; environment_id: number; session_id: number | null; measured_at: string; usable: boolean;
  threshold_mg: number; noise_mg: number; ref_events: number | null;
  amp_max_g: number | null; centroid_lo_hz: number | null; centroid_hi_hz: number | null;
}
// 環境の閾値(閾値決めの寿司打から collect.py tune で探した結果)
export interface ThresholdGameResult { id: number; answer: number; counted: number; ratio: number }    // ratio = 数えた数 ÷ 答え
export interface EnvironmentThreshold {
  id: number; created_at: string; applied: boolean;
  threshold_mg: number;
  within: boolean;                // 全部の回が、答えの ±tolerance に入ったか
  tolerance: number;              // 0.1 = ±10%
  games: ThresholdGameResult[];
  based_on: number;               // 何回の閾値決めの寿司打から探したか
}
// 閾値決めの寿司打の記録1件(answer = 正しく打ったキーの数 + ミスタイプ数)
export interface TuningGame { session_id: number; started_at: string; ended_at: string; answer: number }
export interface EnvironmentTuning {
  games: TuningGame[];            // 新しい順
  games_max: number;              // 閾値を探すのに使う、直近の回数
  applied: EnvironmentThreshold | null;
  latest: EnvironmentThreshold | null;
}
// 登録するときに送るもの(sensor・note・active は省略できる)
export interface EnvironmentInput { name: string; sensor?: SensorName; note?: string; active?: boolean }
// 直すときに送るもの(送った項目だけ書き換わる)
export type EnvironmentUpdateInput = Partial<EnvironmentInput>;

export interface Form {
  id: number;
  name: string;
  data_folder: string;            // ml/data/ の中の、保存先のフォルダ名
  before_features: Feature[];     // 開始前アンケート(入れた順)
  after_features: Feature[];      // 終了後アンケート(入れた順)。どちらかが空でもよい(両方空は不可)
  record_count: number;           // 記録の件数
  created_at: string;
  updated_at: string;
}

// フォームを作る・編集するときに送るもの(特徴量は、入れる順のid。data_folder は省略可 = form-<id>)
export interface FormInput { name: string; data_folder?: string; before_feature_ids: number[]; after_feature_ids: number[] }

// 作業の状態: 計測中 → 作業終わり(終了後アンケートの入力待ち) → 記録した / 中止(終了後アンケートが無いフォームは、作業終わりで done)
export type SessionStatus = "measuring" | "answering" | "done" | "cancelled";

export interface Session {
  id: number;
  form_id: number;
  form_name: string;
  data_folder: string;
  user_id: string;
  user_display_name: string;
  status: SessionStatus;
  started_at: string;
  ended_at: string | null;
  collect_enabled: boolean;       // false: この PC では計測を動かさない(試し用)
  sensor: string | null;          // 使うセンサ(adxl345 / adxl355。ラズパイの COLLECT_SENSOR)。計測しないときは null
  before_features: Feature[];     // スタートしたときの写し
  after_features: Feature[];      // 終了後アンケートで入力する項目(順番どおり)
  before_values: AnswerItem[];    // スタートのときに答えた、開始前アンケート
  environment_id: number | null;  // 選んだ環境(選ばなければ null)
  environment_name: string | null;
  tuning: boolean;                // 閾値決めの寿司打か
}

// 計測の準備(ノイズ設定)の段階
export type CalibrationPhase =
  "none" | "preparing" | "quiet" | "typing_soon" | "typing" | "analyzing" | "ok" | "low" | "error";

export interface Calibration {
  phase: CalibrationPhase;
  elapsed_sec: number;            // その段階に入ってからの秒数
  events: number | null;          // 基準に使った打鍵の数
  warning: string | null;
  detail: string | null;
  durations: { quiet: number; countdown: number; typing: number };
}

export type AnswerValue = number | string;
// 答え(キーは特徴量のid)
export type AnswerValues = Record<string, AnswerValue>;

// 記録の値1つ。name は、base_name に「(開始前)」「(終了後)」を付けたもの(例: 疲労(開始前))
export interface AnswerItem {
  feature_id: number; base_name: string; name: string; phase: "before" | "after"; kind: FeatureKind; unit: string; value: AnswerValue;
}

// フォームの記録1件(作業1回分)
export interface AnswerRecord {
  id: number;
  form_id: number;
  form_name: string;
  data_folder: string;
  user_id: string;
  user_display_name: string;
  started_at: string;
  ended_at: string;
  duration_sec: number;
  answered_at: string;
  values: AnswerItem[];           // 開始前 → 終了後の順
}

// 記録の打鍵の検出数。answer は答え(寿司打など)、sensor は計測。計測のデータが無いとき available は false
export interface Detection {
  session_id: number;
  answer: { items: { name: string; value: number; unit: string }[]; total: number | null };
  sensor: { available: boolean; kept: number | null; removed: number | null; total: number | null; removed_by: Record<string, number> };
}
