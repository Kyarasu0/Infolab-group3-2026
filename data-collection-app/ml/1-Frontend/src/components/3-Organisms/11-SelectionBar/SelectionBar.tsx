// 選択バー(画面の上に固定): どの ML(個人用 / 全体用)の、どのシナリオを見るか
import type { MlTarget } from "@/functions/api-client";
import type { ScenarioSummary } from "@/functions/api-types";
import { Button } from "../../1-Atoms/01-Button/Button";
import styles from "./SelectionBar.module.css";

interface SelectionBarProps {
  target: MlTarget;
  onTargetChange: (target: MlTarget) => void;
  scenarios: ScenarioSummary[];
  selectedName: string | null;
  onSelect: (name: string) => void;
}

const TARGETS: { name: MlTarget; label: string }[] = [
  { name: "personal", label: "個人用ML" },
  { name: "global", label: "全体用ML" },
];

export function SelectionBar({ target, onTargetChange, scenarios, selectedName, onSelect }: SelectionBarProps) {
  return (
    <nav className={styles.bar} aria-label="表示する ML とシナリオ">
      <div className={styles.group}>
        <span className={styles.label}>ML</span>
        {TARGETS.map((entry) => (
          <Button key={entry.name} primary={entry.name === target} aria-pressed={entry.name === target}
            onClick={() => onTargetChange(entry.name)}>{entry.label}</Button>
        ))}
      </div>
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
