// 選択肢の入力: チップで1つ選ぶ
import { Chip } from "../../1-Atoms/03-Chip/Chip";
import styles from "./ChoiceInput.module.css";

interface ChoiceInputProps {
  options: string[];
  value: string | null;
  onChange: (value: string) => void;
}

export function ChoiceInput({ options, value, onChange }: ChoiceInputProps) {
  return (
    <div className={styles.row} role="group">
      {options.map((option) => <Chip key={option} on={value === option} onClick={() => onChange(option)}>{option}</Chip>)}
    </div>
  );
}
