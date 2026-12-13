// 特徴量の編集中の値(画面の入力のまま持つ)と、送る形への変換・検査(描画に関係しない)
import type { Feature, FeatureInput, FeatureKind } from "@/functions/api-types";

export const MIN_OPTIONS = 2;
export const MAX_OPTIONS = 10;
export const SCALE_LEVELS = [1, 2, 3, 4, 5];       // 5段階の、数字ごとの目安(任意)の数字
export const SCALE_LABEL_MAX = 80;

export interface FeatureDraft {
  name: string;
  description: string;
  kind: FeatureKind;
  options: string[];
  scaleLabels: string[];   // 5段階の、数字ごとの目安(1〜5の順。全部空なら、使わない)
  minText: string;      // 数値の最小・最大は、入力のまま(空なら決めない)
  maxText: string;
  unit: string;
}

export const emptyFeatureDraft = (): FeatureDraft => ({
  name: "", description: "", kind: "scale", options: ["", ""], scaleLabels: SCALE_LEVELS.map(() => ""), minText: "", maxText: "", unit: "",
});

export const draftFromFeature = (feature: Feature): FeatureDraft => ({
  name: feature.name,
  description: feature.description,
  kind: feature.kind,
  options: feature.kind === "choice" && feature.options.length > 0 ? feature.options : ["", ""],
  scaleLabels: feature.kind === "scale" && feature.options.length === SCALE_LEVELS.length ? feature.options : SCALE_LEVELS.map(() => ""),
  minText: feature.min_value === null ? "" : String(feature.min_value),
  maxText: feature.max_value === null ? "" : String(feature.max_value),
  unit: feature.unit,
});

const toNumber = (text: string): number | null => (text.trim() === "" ? null : Number(text));

// 送る形にする(種類に関係しない値は、空にする)
export function draftToInput(draft: FeatureDraft): FeatureInput {
  return {
    name: draft.name.trim(),
    description: draft.description.trim(),
    kind: draft.kind,
    options: draft.kind === "choice" ? draft.options.map((option) => option.trim())
      : draft.kind === "scale" && draft.scaleLabels.some((label) => label.trim() !== "") ? draft.scaleLabels.map((label) => label.trim()) : [],
    min_value: draft.kind === "number" ? toNumber(draft.minText) : null,
    max_value: draft.kind === "number" ? toNumber(draft.maxText) : null,
    unit: draft.kind === "number" ? draft.unit.trim() : "",
  };
}

// 保存できない理由(保存できるなら null)
export function validateDraft(draft: FeatureDraft): string | null {
  if (draft.name.trim() === "") return "名前を入力してください";
  if (draft.kind === "choice") {
    const options = draft.options.map((option) => option.trim());
    if (options.some((option) => option === "")) return "空の選択肢があります。入力するか、消してください";
    if (options.length < MIN_OPTIONS) return `選択肢は ${MIN_OPTIONS}個以上にしてください`;
    if (new Set(options).size !== options.length) return "同じ選択肢が2つあります";
  }
  if (draft.kind === "scale") {
    const filled = draft.scaleLabels.filter((label) => label.trim() !== "").length;
    if (filled > 0 && filled < SCALE_LEVELS.length) return "数字ごとの目安は、1〜5の5つとも入力するか、全部空にしてください";
  }
  if (draft.kind === "number") {
    const [min, max] = [toNumber(draft.minText), toNumber(draft.maxText)];
    if ((min !== null && !Number.isFinite(min)) || (max !== null && !Number.isFinite(max))) return "最小・最大は、数で入力してください";
    if (min !== null && max !== null && min > max) return "最小は、最大以下にしてください";
  }
  return null;
}
