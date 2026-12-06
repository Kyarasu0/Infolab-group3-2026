// 選択バー(画面の上に固定): どのシナリオを見るか
import type { ScenarioSummary } from "@/functions/api-types";
import styles from "./SelectionBar.module.css";

interface SelectionBarProps {
  scenarios: ScenarioSummary[];
  selectedName: string | null;
  onSelect: (name: string) => void;
}

export function SelectionBar({ scenarios, selectedName, onSelect }: SelectionBarProps) {
  return (
    <nav className={styles.bar} aria-label="表示するシナリオ">
      <label className={styles.group}>
        <span className={styles.label}>シナリオ</span>
        <select value={selectedName ?? ""} onChange={(event) => onSelect(event.target.value)} disabled={scenarios.length === 0}>
          {selectedName === null && <option value="">(選んでください)</option>}
          {scenarios.map((scenario) => (
            <option key={scenario.name} value={scenario.name}>{scenario.name}{scenario.trained ? "" : "(未学習)"}</option>
          ))}
        </select>
      </label>
    </nav>
  );
}
