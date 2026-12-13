// 環境の「計測の準備の記録」: 基準ができているか(できていれば、その値)と、準備の記録の一覧
import type { EnvironmentCalibration, EnvironmentCalibrationRecord } from "@/functions/api-types";
import { formatDateTime } from "@/functions/format";
import { Card } from "../../1-Atoms/02-Card/Card";
import styles from "./CalibrationRecords.module.css";

interface CalibrationRecordsProps {
  calibration: EnvironmentCalibration;
  records: EnvironmentCalibrationRecord[];
}

export function CalibrationRecords({ calibration, records }: CalibrationRecordsProps) {
  const { ready, usable_count, required, reference } = calibration;
  return (
    <Card>
      <h3 className={styles.title}>計測の準備の記録</h3>
      {ready && reference ? (
        <>
          <p className={styles.state}>基準ができています(使える準備の直近{reference.based_on}回の中央値)</p>
          <p className={styles.values}>
            閾値 {(reference.threshold_g * 1000).toFixed(0)} mg / 静止時ノイズ {reference.noise_mg.toFixed(1)} mg / 大きさの上限 {(reference.amp_max_g * 1000).toFixed(0)} mg
            / 周波数の重心 {reference.centroid_lo_hz.toFixed(0)}〜{reference.centroid_hi_hz.toFixed(0)} Hz
          </p>
        </>
      ) : (
        <p className={styles.state}>基準は、まだありません(使える準備 {usable_count}/{required}回)。この環境を選んでスタートするたびに、準備の結果がたまります。</p>
      )}
      {records.length === 0 ? <p className={styles.empty}>準備の記録は、まだありません。</p> : (
        <ul className={styles.list}>
          {records.map((record) => (
            <li key={record.id} className={styles.item}>
              <div className={styles.head}>{formatDateTime(record.measured_at)}<span className={record.usable ? styles.ok : styles.ng}> {record.usable ? "基準に使える" : "基準に使えない"}</span></div>
              <div className={styles.values}>
                閾値 {record.threshold_mg.toFixed(0)} mg / ノイズ {record.noise_mg.toFixed(1)} mg / 基準の打鍵 {record.ref_events ?? "-"}回
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
