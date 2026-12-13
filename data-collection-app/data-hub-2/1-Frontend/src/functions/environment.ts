// 環境: センサの表示名・選べるセンサ(描画に関係しない)
import type { SensorName } from "@/functions/api-types";

export const SENSORS: { name: SensorName; label: string }[] = [
  { name: "adxl345", label: "ADXL345" },
  { name: "adxl355", label: "ADXL355" },
];

export const sensorLabel = (sensor: SensorName): string => SENSORS.find((entry) => entry.name === sensor)?.label ?? sensor;
