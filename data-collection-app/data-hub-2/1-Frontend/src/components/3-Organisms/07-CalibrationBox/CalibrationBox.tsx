// 計測の準備(ノイズ設定)の合図: 触れない・打ってください・手を止めて、のカウントダウン
import type { Calibration } from "@/functions/api-types";
import { describeCalibration } from "@/functions/calibration-view";
import { Button } from "../../1-Atoms/01-Button/Button";
import styles from "./CalibrationBox.module.css";

interface CalibrationBoxProps {
  calibration: Calibration | null;
  onRecalibrate: () => void;
  busy: boolean;
}

export function CalibrationBox({ calibration, onRecalibrate, busy }: CalibrationBoxProps) {
  const view = calibration ? describeCalibration(calibration) : null;
  if (!view) return null;
  const mode = view.mode === "go" ? styles.go : view.mode === "warn" ? styles.warn : "";
  return (
    <div className={[styles.calib, mode].filter(Boolean).join(" ")} aria-live="polite">
      <div className={styles.title}>{view.title}</div>
      {view.count && <div className={styles.count}>{view.count}</div>}
      <div className={styles.message}>{view.message}</div>
      {view.retry && <Button variant="primary" block disabled={busy} onClick={onRecalibrate}>準備をやり直す</Button>}
    </div>
  );
}
