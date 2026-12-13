// 環境を選ぶチップ(使っている環境だけ)。「選ばない」も1つ。ラベルは「名前(準備の貯まり具合)」
import type { Environment } from "@/functions/api-types";
import { calibrationText } from "@/functions/environment";
import { Chip } from "../../1-Atoms/03-Chip/Chip";
import styles from "./EnvironmentPicker.module.css";

interface EnvironmentPickerProps {
  environments: Environment[];         // 登録された環境の全部(使っていない環境は、ここで除く)
  selectedId: number | null;           // null = 選ばない
  onSelect: (environmentId: number | null) => void;
}

export function EnvironmentPicker({ environments, selectedId, onSelect }: EnvironmentPickerProps) {
  const active = environments.filter((environment) => environment.active);
  return (
    <>
      <div className={styles.row} role="group" aria-label="環境">
        <Chip on={selectedId === null} onClick={() => onSelect(null)}>選ばない</Chip>
        {active.map((environment) => (
          <Chip key={environment.id} on={environment.id === selectedId} onClick={() => onSelect(environment.id)}>{`${environment.name}(${calibrationText(environment)})`}</Chip>
        ))}
      </div>
      {active.length === 0 && <p className={styles.note}>{environments.length === 0 ? "環境が登録されていません。登録モードの「環境」で登録できます。" : "使っている環境がありません。登録モードの「環境」で、使っているに戻せます。"}</p>}
    </>
  );
}
