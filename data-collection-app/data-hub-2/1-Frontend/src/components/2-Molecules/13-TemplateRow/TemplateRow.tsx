// 共有されているフォームの1行: 左に名前と補足、右に操作(取り込むボタンや状態の文字)、下に理由(あれば)
import type { ReactNode } from "react";

import styles from "./TemplateRow.module.css";

interface TemplateRowProps {
  title: string;
  subtitle: string;
  reason?: string | null;
  children: ReactNode;      // 右側(ボタンや状態の文字)
}

export function TemplateRow({ title, subtitle, reason, children }: TemplateRowProps) {
  return (
    <li className={styles.row}>
      <div className={styles.main}>
        <div className={styles.body}>
          <span className={styles.title}>{title}</span>
          <span className={styles.subtitle}>{subtitle}</span>
        </div>
        <div className={styles.action}>{children}</div>
      </div>
      {reason && <p className={styles.reason}>{reason}</p>}
    </li>
  );
}
