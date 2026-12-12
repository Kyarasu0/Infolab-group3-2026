// 項目のまとまり: 項目名・説明(任意)・入力のもの
import type { ReactNode } from "react";

import styles from "./FieldBlock.module.css";

interface FieldBlockProps {
  label: string;
  description?: string;
  hint?: string;           // 入力のすぐ下に出す補足(範囲・単位など)
  children: ReactNode;
}

export function FieldBlock({ label, description, hint, children }: FieldBlockProps) {
  return (
    <div className={styles.block}>
      <div className={styles.label}>{label}</div>
      {description && <div className={styles.description}>{description}</div>}
      {children}
      {hint && <div className={styles.description}>{hint}</div>}
    </div>
  );
}
