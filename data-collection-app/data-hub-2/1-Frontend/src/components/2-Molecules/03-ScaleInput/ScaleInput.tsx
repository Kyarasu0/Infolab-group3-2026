// 5段階の入力: 1〜5のボタン(両端に「低い」「高い」)
import styles from "./ScaleInput.module.css";

interface ScaleInputProps {
  value: number | null;
  onChange: (value: number) => void;
}

const CAPTIONS: Record<number, string> = { 1: "低い", 5: "高い" };

export function ScaleInput({ value, onChange }: ScaleInputProps) {
  return (
    <div className={styles.scale} role="group">
      {[1, 2, 3, 4, 5].map((step) => (
        <button key={step} type="button" aria-pressed={value === step} className={value === step ? styles.on : ""} onClick={() => onChange(step)}>
          <b>{step}</b>
          <span>{CAPTIONS[step] ?? " "}</span>
        </button>
      ))}
    </div>
  );
}
