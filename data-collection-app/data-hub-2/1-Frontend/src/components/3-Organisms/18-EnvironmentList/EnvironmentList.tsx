// 環境の一覧: 右上の + で新規登録、各行のペンで編集
import type { Environment } from "@/functions/api-types";
import { calibrationText, sensorLabel } from "@/functions/environment";
import { IconButton } from "../../1-Atoms/04-IconButton/IconButton";
import { ListRow } from "../../2-Molecules/02-ListRow/ListRow";
import { ScreenHeader } from "../../2-Molecules/01-ScreenHeader/ScreenHeader";
import styles from "./EnvironmentList.module.css";

interface EnvironmentListProps {
  environments: Environment[];
  onCreate: () => void;
  onEdit: (environment: Environment) => void;
}

export function EnvironmentList({ environments, onCreate, onEdit }: EnvironmentListProps) {
  return (
    <>
      <ScreenHeader title="環境" action={<IconButton icon="plus" label="環境を新しく登録する" filled onClick={onCreate} />} />
      {environments.length === 0 ? (
        <p className={styles.empty}>環境がまだ登録されていません。右上の + で登録してください。</p>
      ) : (
        <ul className={styles.list}>
          {environments.map((environment) => (
            <ListRow key={environment.id} title={environment.name} onEdit={() => onEdit(environment)}
              subtitle={`${sensorLabel(environment.sensor)} / ${environment.active ? "使っている" : "使っていない"} / ${calibrationText(environment)}${environment.note ? ` / ${environment.note}` : ""}`} />
          ))}
        </ul>
      )}
    </>
  );
}
