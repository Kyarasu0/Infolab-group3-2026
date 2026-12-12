// 日時・時間・特徴量の答えの、画面に出す形(描画に関係しない)
import type { AnswerItem } from "@/functions/api-types";

// 日時の文字列を、時刻(ミリ秒)にする。タイムゾーンが付いていなければ、UTC とみなす(バックエンドは UTC で返す)
export function parseTime(iso: string): number {
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/.test(iso);
  return Date.parse(hasZone ? iso : `${iso}Z`);
}

export const formatDateTime = (iso: string): string =>
  new Date(parseTime(iso)).toLocaleString("ja-JP", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });

// 経過秒を「1:02:03」の形に(タイマー用)
export function formatClock(totalSeconds: number): string {
  const seconds = Math.max(0, Math.floor(totalSeconds));
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${Math.floor(seconds / 3600)}:${pad(Math.floor((seconds % 3600) / 60))}:${pad(seconds % 60)}`;
}

// 作業の長さを「12分30秒」の形に
export function formatDuration(totalSeconds: number): string {
  const seconds = Math.max(0, Math.round(totalSeconds));
  return seconds < 60 ? `${seconds}秒` : `${Math.floor(seconds / 60)}分${seconds % 60}秒`;
}

// 答え1つを「名前 値単位」の短い文字にする
export const formatAnswer = (item: AnswerItem): string =>
  `${item.name} ${item.value === "" ? "(空)" : item.value}${item.kind === "number" ? item.unit : ""}`;
