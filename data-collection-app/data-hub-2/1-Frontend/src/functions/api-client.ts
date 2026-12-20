// ==========================================
// functions/api-client.ts
// バックエンド(2-Backend)のAPI呼び出し(描画に関係しない)
// APIのメソッドとパスは、3-Shared/api-list.json から、APIの名前で引く
// (フロントには /api/... を直接書かない)
// ==========================================

import apiList from "@shared/api-list.json";
import type {
  AnswerRecord, AnswerValues, Calibration, Detection, Environment, EnvironmentCalibrationRecord, EnvironmentInput, EnvironmentThreshold, EnvironmentTuning, EnvironmentUpdateInput, ExportResult, Feature, FeatureInput, Form, FormInput, FormTemplate, Session, User, UserCreateInput, UserUpdateInput,
} from "@/functions/api-types";

// APIの名前から、一覧の項目(メソッドとパス)を探す(なければ例外)
function findApi(apiName: string) {
  const api = apiList.apis.find((entry) => entry.name === apiName);
  if (!api) throw new Error(`APIが一覧にありません: ${apiName}`);
  return api;
}

// パスの {name} などを値で置き換える。query があれば、「?キー=値」を付ける
export function apiUrl(apiName: string, pathParams: Record<string, string | number> = {}, query: Record<string, string | number> = {}): string {
  const path = findApi(apiName).path.replace(/\{(\w+)\}/g, (_, key: string) => {
    if (!(key in pathParams)) throw new Error(`パスの値がありません: ${key}`);
    return encodeURIComponent(String(pathParams[key]));
  });
  const search = new URLSearchParams(Object.entries(query).map(([key, value]) => [key, String(value)])).toString();
  return search ? `${path}?${search}` : path;
}

// APIを名前で呼ぶ(例: callApi("get_features"))。失敗したら、バックエンドが返した理由を例外にする
export async function callApi<T>(
  apiName: string, pathParams: Record<string, string | number> = {}, body?: unknown, query: Record<string, string | number> = {},
): Promise<T> {
  // 1. 一覧のメソッドとパスで、リクエストを送る(本文があればJSONで送る)
  const response = await fetch(apiUrl(apiName, pathParams, query), {
    method: findApi(apiName).method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

  // 2. 失敗したら、バックエンドが返した理由を、エラーにして投げる
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({}))).detail;
    throw new Error(typeof detail === "string" ? detail : `通信に失敗しました(${response.status})`);
  }
  return response.json() as Promise<T>;
}

export const fetchHealth = () => callApi<{ status: string }>("get_health");

// 特徴量
export const fetchFeatures = () => callApi<Feature[]>("get_features");
export const createFeature = (input: FeatureInput) => callApi<Feature>("post_feature", {}, input);
export const updateFeature = (featureId: number, input: FeatureInput) => callApi<Feature>("put_feature", { feature_id: featureId }, input);
export const deleteFeature = (featureId: number) => callApi<{ deleted: number }>("delete_feature", { feature_id: featureId });

// 利用者(削除は無い)
export const fetchUsers = () => callApi<User[]>("get_users");
export const createUser = (input: UserCreateInput) => callApi<User>("post_user", {}, input);
export const updateUser = (userId: string, changes: UserUpdateInput) => callApi<User>("put_user", { user_id: userId }, changes);
export const fetchEnvironments = () => callApi<Environment[]>("get_environments");
export const fetchEnvironmentCalibrations = (id: number) => callApi<EnvironmentCalibrationRecord[]>("get_environment_calibrations", { environment_id: id }, undefined, { limit: 20 });
export const createEnvironment = (input: EnvironmentInput) => callApi<Environment>("post_environment", {}, input);
export const updateEnvironment = (id: number, changes: EnvironmentUpdateInput) => callApi<Environment>("put_environment", { environment_id: id }, changes);
// 環境の閾値: 閾値決めの寿司打 → 閾値を探す → 使う
export const fetchEnvironmentTuning = (id: number) => callApi<EnvironmentTuning>("get_environment_tuning", { environment_id: id });
export const startTuningSession = (id: number) => callApi<Session>("post_environment_tuning_session", { environment_id: id });
export const searchThreshold = (id: number) => callApi<EnvironmentThreshold>("post_environment_tuning_search", { environment_id: id });
export const applyThreshold = (id: number, thresholdId: number) => callApi<Environment>("post_environment_threshold_apply", { environment_id: id, threshold_id: thresholdId });

// フォーム
export const fetchForms = () => callApi<Form[]>("get_forms");
export const createForm = (input: FormInput) => callApi<Form>("post_form", {}, input);
export const updateForm = (formId: number, input: FormInput) => callApi<Form>("put_form", { form_id: formId }, input);
export const deleteForm = (formId: number) => callApi<{ deleted: number }>("delete_form", { form_id: formId });

// フォームの共有(git): 書き出し・共有ファイルの一覧・取り込み
export const exportForm = (formId: number) => callApi<ExportResult>("post_form_export", { form_id: formId });
export const fetchFormTemplates = () => callApi<FormTemplate[]>("get_form_templates");
export const importFormTemplate = (fileName: string) => callApi<Form>("post_form_template_import", { file_name: fileName });

// 作業(計測 → 作業終わり → 各項目の入力)
export const fetchActiveSession = () => callApi<Session | null>("get_active_session");
export const startSession = (formId: number, userId: string, beforeValues: AnswerValues, environmentId: number | null) =>
  callApi<Session>("post_session", {}, { form_id: formId, user_id: userId, before_values: beforeValues, environment_id: environmentId });
export const fetchCalibration = (sessionId: number) => callApi<Calibration>("get_calibration", { session_id: sessionId });
export const recalibrate = (sessionId: number) => callApi<Calibration>("post_recalibration", { session_id: sessionId });
export const endSession = (sessionId: number) => callApi<Session>("post_session_end", { session_id: sessionId });
export const cancelSession = (sessionId: number) => callApi("post_session_cancel", { session_id: sessionId });
export const submitAnswer = (sessionId: number, values: AnswerValues) => callApi("post_answer", { session_id: sessionId }, { values });
export const fetchAnswers = (formId: number, limit = 10) => callApi<AnswerRecord[]>("get_answers", { form_id: formId }, undefined, { limit });
export const fetchDetection = (sessionId: number) => callApi<Detection>("get_detection", { session_id: sessionId });
