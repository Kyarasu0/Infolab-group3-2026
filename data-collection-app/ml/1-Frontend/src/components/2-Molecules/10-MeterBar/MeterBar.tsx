// 成功率などを、1本のバーと数字で見せる(値が無いときは「-」)
import styles from "./MeterBar.module.css";

interface MeterBarProps {
  label: string;
  value: number | null | undefined;   // 0〜1(割合)
  hint?: string;                      // 見方(例: 低いほど良い)
  lowIsGood?: boolean;
  text?: string;                      // 数字の表示を、割合以外にしたいとき
}

export function MeterBar({ label, value, hint, lowIsGood = false, text }: MeterBarProps) {
  const ratio = value == null ? 0 : Math.min(1, Math.max(0, value));
  const good = value == null ? false : lowIsGood ? ratio <= 0.2 : ratio >= 0.7;
  return (
    <div className={styles.meter} title={hint}>
      <div className={styles.head}>
        <span>{label}</span>
        <strong>{text ?? (value == null ? "-" : `${Math.round(ratio * 100)}%`)}</strong>
      </div>
      <div className={styles.track}><span className={`${styles.fill} ${good ? styles.good : ""}`} style={{ width: `${ratio * 100}%` }} /></div>
      {hint && <span className={styles.hint}>{hint}</span>}
    </div>
  );
}
