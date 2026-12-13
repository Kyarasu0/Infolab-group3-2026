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
  created_at: string;
  updated_at: string;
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
