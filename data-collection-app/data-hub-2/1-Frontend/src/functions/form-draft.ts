// フォームの編集中の値(名前・保存先・2つのアンケート)と、送る形への変換・検査(描画に関係しない)
import type { Form, FormInput } from "@/functions/api-types";

// アンケートの区別: 開始前 / 終了後
export type Section = "before" | "after";

// 編集中の値(特徴量を新しく作りに行っても失わないように、画面の外でも持てる形)
export interface FormDraft { name: string; dataFolder: string; beforeIds: number[]; afterIds: number[] }

export const emptyFormDraft = (): FormDraft => ({ name: "", dataFolder: "", beforeIds: [], afterIds: [] });

export const draftFromForm = (form: Form): FormDraft => ({
  name: form.name,
  dataFolder: form.data_folder,
  beforeIds: form.before_features.map((feature) => feature.id),
  afterIds: form.after_features.map((feature) => feature.id),
});

// 保存先のフォルダ名: 英数字と - _、40文字まで(空は、自動 = form-<id>)
export const isValidDataFolder = (name: string): boolean => /^[A-Za-z0-9_-]{1,40}$/.test(name);

// 保存できない理由の一覧(保存できるなら空)。dataFolderLocked: 記録があって、保存先を変えられないとき
export function formProblems(draft: FormDraft, dataFolderLocked: boolean): string[] {
  const problems = [];
  if (draft.name.trim() === "") problems.push("名前を入力してください");
  if (draft.beforeIds.length === 0 && draft.afterIds.length === 0) problems.push("開始前・終了後のどちらかに、特徴量を1つ以上入れてください");
  if (!dataFolderLocked && draft.dataFolder !== "" && !isValidDataFolder(draft.dataFolder)) problems.push("保存先は、英数字と - _ だけで、40文字までにしてください");
  return problems;
}

// 送る形にする(保存先が空なら、送らない = 自動)
export const draftToFormInput = (draft: FormDraft): FormInput => ({
  name: draft.name.trim(),
  ...(draft.dataFolder === "" ? {} : { data_folder: draft.dataFolder }),
  before_feature_ids: draft.beforeIds,
  after_feature_ids: draft.afterIds,
});
