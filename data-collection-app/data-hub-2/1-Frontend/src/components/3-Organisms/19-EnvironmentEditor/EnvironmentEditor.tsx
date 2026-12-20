// 環境の編集画面: 名前・センサ・メモ・使っているか。削除は無い。新規は environment が null
import { useState } from "react";

import type { Environment, EnvironmentCalibrationRecord, EnvironmentInput, EnvironmentTuning as Tuning, SensorName } from "@/functions/api-types";
import { SENSORS } from "@/functions/environment";
import { Button } from "../../1-Atoms/01-Button/Button";
import { Card } from "../../1-Atoms/02-Card/Card";
import { Chip } from "../../1-Atoms/03-Chip/Chip";
import { TextField } from "../../1-Atoms/05-TextField/TextField";
import { FieldBlock } from "../../2-Molecules/05-FieldBlock/FieldBlock";
import { ScreenHeader } from "../../2-Molecules/01-ScreenHeader/ScreenHeader";
import { CalibrationRecords } from "../20-CalibrationRecords/CalibrationRecords";
import { EnvironmentTuning } from "../23-EnvironmentTuning/EnvironmentTuning";
import styles from "./EnvironmentEditor.module.css";

interface EnvironmentEditorProps {
  environment: Environment | null;
  calibrations: EnvironmentCalibrationRecord[];       // この環境の、準備の記録(新しい順)
  tuning: Tuning | null;                              // この環境の閾値(閾値決めの寿司打)
  searching: boolean;
  onStartTuningGame: () => void;
  onSearchThreshold: () => void;
  onApplyThreshold: (thresholdId: number) => void;
  busy: boolean;
  onSubmit: (input: EnvironmentInput) => void;
  onBack: () => void;
}

export function EnvironmentEditor({ environment, calibrations, tuning, searching, onStartTuningGame, onSearchThreshold, onApplyThreshold, busy, onSubmit, onBack }: EnvironmentEditorProps) {
  const [name, setName] = useState(environment?.name ?? "");
  const [sensor, setSensor] = useState<SensorName>(environment?.sensor ?? "adxl345");
  const [note, setNote] = useState(environment?.note ?? "");
  const [active, setActive] = useState(environment?.active ?? true);
  const nameProblem = name.trim() === "";

  return (
    <>
      <ScreenHeader title={environment ? "環境を編集" : "環境を登録"} onBack={onBack} />
      <Card>
        <FieldBlock label="名前" hint="例: 研究室の机(MacBook の左手前)。ほかの環境と重ならない名前にします。">
          <TextField value={name} maxLength={40} aria-label="名前" onChange={(event) => setName(event.target.value)} />
        </FieldBlock>
        <FieldBlock label="センサ">
          <div className={styles.chips}>
            {SENSORS.map((entry) => <Chip key={entry.name} on={sensor === entry.name} onClick={() => setSensor(entry.name)}>{entry.label}</Chip>)}
          </div>
        </FieldBlock>
        <FieldBlock label="メモ(任意)" hint="センサを貼った位置・机・PC など。貼り直したり、机を替えたりしたら、別の環境として登録します。">
          <TextField multiline value={note} maxLength={1000} onChange={(event) => setNote(event.target.value)} />
        </FieldBlock>
        <FieldBlock label="使用" hint="使わなくなった環境は、使っていないに切り替えます(削除はできません)。">
          <div className={styles.chips}>
            <Chip on={active} onClick={() => setActive(true)}>使っている</Chip>
            <Chip on={!active} onClick={() => setActive(false)}>使っていない</Chip>
          </div>
        </FieldBlock>
        {nameProblem && <p className={styles.problem}>名前を入力してください</p>}
        <Button variant="primary" block disabled={nameProblem || busy} onClick={() => onSubmit({ name: name.trim(), sensor, note: note.trim(), active })}>保存</Button>
      </Card>
      {environment && <EnvironmentTuning tuning={tuning} busy={busy} searching={searching} onStartGame={onStartTuningGame} onSearch={onSearchThreshold} onApply={onApplyThreshold} />}
      {environment && !environment.threshold && <CalibrationRecords calibration={environment.calibration} records={calibrations} />}
    </>
  );
}
