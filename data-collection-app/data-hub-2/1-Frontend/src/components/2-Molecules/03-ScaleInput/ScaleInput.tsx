// 5段階の入力: 1〜5のボタン(両端に「低い」「高い」)。数字ごとの目安(labels)があれば、ボタンの下に一覧で出す(選んだ数字を強調)
import styles from "./ScaleInput.module.css";

interface ScaleInputProps {
  value: number | null;
  onChange: (value: number) => void;
  labels?: string[];       // 数字ごとの目安(1〜5の順)。無ければ、出さない
}

const CAPTIONS: Record<number, string> = { 1: "低い", 5: "高い" };

export function ScaleInput({ value, onChange, labels }: ScaleInputProps) {
  const guide = labels !== undefined && labels.length === 5 ? labels : null;
  return (
    <>
    <div className={styles.scale} role="group">
      {[1, 2, 3, 4, 5].map((step) => (
        <button key={step} type="button" aria-pressed={value === step} className={value === step ? styles.on : ""} onClick={() => onChange(step)}>
          <b>{step}</b>
          <span>{CAPTIONS[step] ?? " "}</span>
        </button>
      ))}
    </div>
    {guide && (
      <ul className={styles.guide} aria-label="数字ごとの目安">
        {guide.map((label, index) => (
          <li key={index} className={value === index + 1 ? styles.guideOn : styles.guideItem}><b>{index + 1}</b><span>{label}</span></li>
        ))}
      </ul>
    )}
    </>
  );
}
