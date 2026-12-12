// 小さなタブ: 「フォーム」「特徴量」の切り替え
import { Chip } from "../../1-Atoms/03-Chip/Chip";
import styles from "./SubTabs.module.css";

interface SubTabsProps<T extends string> {
  tabs: { name: T; label: string }[];
  value: T;
  onChange: (name: T) => void;
}

export function SubTabs<T extends string>({ tabs, value, onChange }: SubTabsProps<T>) {
  return (
    <div className={styles.row} role="tablist">
      {tabs.map((tab) => <Chip key={tab.name} role="tab" on={value === tab.name} onClick={() => onChange(tab.name)}>{tab.label}</Chip>)}
    </div>
  );
}
