// 環境: センサの表示名・選べるセンサ(描画に関係しない)
import type { Environment, SensorName } from "@/functions/api-types";

export const SENSORS: { name: SensorName; label: string }[] = [
  { name: "adxl345", label: "ADXL345" },
  { name: "adxl355", label: "ADXL355" },
];

export const sensorLabel = (sensor: SensorName): string => SENSORS.find((entry) => entry.name === sensor)?.label ?? sensor;

// 前回選んだ環境のid(記憶が使えなければ null)
const STORAGE_KEY = "data-hub-2:selected-environment-id";

export function loadSelectedEnvironmentId(): number | null {
  try {
    const value = Number(localStorage.getItem(STORAGE_KEY));
    return Number.isInteger(value) && value > 0 ? value : null;
  } catch {
    return null;
  }
}

export function saveSelectedEnvironmentId(environmentId: number | null): void {
  try {
    if (environmentId === null) localStorage.removeItem(STORAGE_KEY);
    else localStorage.setItem(STORAGE_KEY, String(environmentId));
  } catch {
    // 記憶できなくても、使うのに困らない
  }
}

// 準備の貯まり具合の説明(例: 基準あり(5回の中央値) / 準備 3/5回)
export function calibrationText(environment: Environment): string {
  if (environment.threshold) return `閾値 ${environment.threshold.threshold_mg.toFixed(1)} mg`;
  return `閾値決め ${Math.min(environment.tuning_games, TUNING_GAMES)}/${TUNING_GAMES}回`;
}

// 閾値決めの寿司打の回数(この回数たまったら、自動で閾値を決める。12/20 のデータで、1回だとほかの回が最大26%ずれ、3回なら14%)
export const TUNING_GAMES = 3;
