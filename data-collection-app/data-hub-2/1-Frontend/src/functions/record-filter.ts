// 記録の絞り込み(描画に関係しない): 利用者・疲労の入力・ストレスの入力
import type { AnswerRecord } from "@/functions/api-types";

export type InputFilter = "all" | "yes" | "no";
export interface RecordFilter { userId: string; fatigue: InputFilter; stress: InputFilter }   // userId が空なら、全員
export const NO_FILTER: RecordFilter = { userId: "", fatigue: "all", stress: "all" };

// 特徴量の名前に word(疲労・ストレス)を含む項目に、空でない答えがあるか
export const hasInput = (record: AnswerRecord, word: string): boolean =>
  record.values.some((item) => item.base_name.includes(word) && String(item.value).trim() !== "");

const matchInput = (filter: InputFilter, has: boolean): boolean => filter === "all" || (filter === "yes") === has;

export const filterRecords = (records: AnswerRecord[], filter: RecordFilter): AnswerRecord[] =>
  records.filter((record) =>
    (filter.userId === "" || record.user_id === filter.userId)
    && matchInput(filter.fatigue, hasInput(record, "疲労"))
    && matchInput(filter.stress, hasInput(record, "ストレス")));

export const isFiltering = (filter: RecordFilter): boolean => filter.userId !== "" || filter.fatigue !== "all" || filter.stress !== "all";
