// アイコンのボタン: ペン(編集)・プラス・ゴミ箱・上・下・戻る・閉じる・目(詳しく見る)(インラインSVG)
import type { ButtonHTMLAttributes } from "react";

import styles from "./IconButton.module.css";

export type IconName = "pen" | "plus" | "trash" | "up" | "down" | "back" | "close" | "eye";

// 24 × 24 の線のパス
const PATHS: Record<IconName, string> = {
  pen: "M12 20h9 M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z",
  plus: "M12 5v14 M5 12h14",
  trash: "M3 6h18 M8 6V4h8v2 M6 6l1 14h10l1-14",
  up: "M6 15l6-6 6 6",
  down: "M6 9l6 6 6-6",
  back: "M15 5l-7 7 7 7",
  close: "M6 6l12 12 M18 6L6 18",
  eye: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7-10-7-10-7z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
};

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  icon: IconName;
  label: string;                    // 読み上げ用の名前(画面には出ない)
  filled?: boolean;                 // 塗りつぶし(右上の + ボタンなど、目立たせるとき)
}

export function IconButton({ icon, label, filled = false, className, ...rest }: IconButtonProps) {
  return (
    <button type="button" aria-label={label} title={label}
      className={[styles.button, filled ? styles.filled : "", className ?? ""].filter(Boolean).join(" ")} {...rest}>
      <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d={PATHS[icon]} />
      </svg>
    </button>
  );
}
