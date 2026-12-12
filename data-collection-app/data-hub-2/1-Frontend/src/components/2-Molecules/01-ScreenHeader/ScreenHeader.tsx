// 画面の見出し: 左に(戻るボタンと)見出し、右に操作(右上の + ボタンなど)
import type { ReactNode } from "react";

import { IconButton } from "../../1-Atoms/04-IconButton/IconButton";
import styles from "./ScreenHeader.module.css";

interface ScreenHeaderProps {
  title: string;
  onBack?: () => void;       // あれば、左に戻るボタンを出す
  action?: ReactNode;        // 右に置くもの
}

export function ScreenHeader({ title, onBack, action }: ScreenHeaderProps) {
  return (
    <header className={styles.header}>
      {onBack && <IconButton icon="back" label="戻る" onClick={onBack} />}
      <h2 className={styles.title}>{title}</h2>
      {action}
    </header>
  );
}
