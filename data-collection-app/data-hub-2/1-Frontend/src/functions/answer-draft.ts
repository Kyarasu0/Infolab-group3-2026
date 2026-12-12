// 各項目の答えの、入力中の値と、送る形への変換・検査(描画に関係しない)
import type { AnswerValues, Feature } from "@/functions/api-types";

// 入力中の値(キーは特徴量のid): scale は数、それ以外は文字
export type AnswerDraft = Record<number, number | string>;

// その項目に、答えが入っているか(自由記述は、空でもよい)
function missingReason(feature: Feature, draft: AnswerDraft): string | null {
  const value = draft[feature.id];
  if (feature.kind === "text") return null;
  if (value === undefined || value === "") return `${feature.name}に答えてください`;
  if (feature.kind === "number") {
    const number = Number(value);
    if (!Number.isFinite(number)) return `${feature.name}は、数で入力してください`;
    if (feature.min_value !== null && number < feature.min_value) return `${feature.name}は ${feature.min_value} 以上にしてください`;
    if (feature.max_value !== null && number > feature.max_value) return `${feature.name}は ${feature.max_value} 以下にしてください`;
  }
  return null;
}

// 答えられていない理由の一覧(全部答えられていれば、空)
export const answerProblems = (features: Feature[], draft: AnswerDraft): string[] =>
  features.map((feature) => missingReason(feature, draft)).filter((reason): reason is string => reason !== null);

// 送る形にする(キーは特徴量のid。number は数に直す)
export function draftToAnswerValues(features: Feature[], draft: AnswerDraft): AnswerValues {
  const values: AnswerValues = {};
  for (const feature of features) {
    const value = draft[feature.id];
    if (feature.kind === "number") values[String(feature.id)] = Number(value);
    else if (feature.kind === "text") values[String(feature.id)] = String(value ?? "");
    else values[String(feature.id)] = value as number | string;
  }
  return values;
}
