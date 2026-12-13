// 計測中の画面: 準備の合図(最優先)・経過時間・「作業終わり」・中止
import type { Calibration, Session } from "@/functions/api-types";
import { isCalibrating } from "@/functions/calibration-view";
import { formatUser } from "@/functions/user";
import { Banner } from "../../1-Atoms/06-Banner/Banner";
import { Button } from "../../1-Atoms/01-Button/Button";
import { Card } from "../../1-Atoms/02-Card/Card";
import { ConfirmButton } from "../../2-Molecules/09-ConfirmButton/ConfirmButton";
import { ScreenHeader } from "../../2-Molecules/01-ScreenHeader/ScreenHeader";
import { Timer } from "../../2-Molecules/11-Timer/Timer";
import { CalibrationBox } from "../07-CalibrationBox/CalibrationBox";
import styles from "./MeasuringPanel.module.css";

interface MeasuringPanelProps {
  session: Session;
  calibration: Calibration | null;
  busy: boolean;
  onEnd: () => void;
  onCancel: () => void;
  onRecalibrate: () => void;
}

export function MeasuringPanel({ session, calibration, busy, onEnd, onCancel, onRecalibrate }: MeasuringPanelProps) {
  return (
    <>
      <ScreenHeader title={`計測中: ${session.form_name}`} />
      {session.collect_enabled
        ? <CalibrationBox calibration={calibration} busy={busy} onRecalibrate={onRecalibrate} />
        : <Banner>この PC では計測を動かしていません(試し用)。時間だけ数えます。</Banner>}
      <Card>
        <Timer startedAt={session.started_at} />
        <p className={styles.sub}>
          利用者: {formatUser(session.user_id, session.user_display_name)} / 保存先: ml/data/{session.data_folder}
          {session.environment_name && <> / 環境: {session.environment_name}</>}
          {session.sensor && <> / センサ: {session.sensor.toUpperCase()}</>}
        </p>
        {isCalibrating(calibration) && <p className={styles.sub}>まだ準備の途中です。終わるまで待つことをおすすめします(このまま終わることもできます)。</p>}
        <Button variant="primary" block disabled={busy} onClick={onEnd}>作業終わり</Button>
      </Card>
      <ConfirmButton label="中止する" confirmLabel="本当に中止" disabled={busy} message="この作業は記録されません。" onConfirm={onCancel} />
    </>
  );
}
