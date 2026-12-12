// ボタン: 主な操作(primary)・副の操作(secondary)・削除など(danger)・文字だけ(text)
import type { ButtonHTMLAttributes } from "react";

import styles from "./Button.module.css";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "danger" | "text";
  block?: boolean;     // 横幅いっぱいにする
}

export function Button({ variant = "secondary", block = false, className, ...rest }: ButtonProps) {
  const names = [styles.button, styles[variant], block ? styles.block : "", className ?? ""];
  return <button type="button" className={names.filter(Boolean).join(" ")} {...rest} />;
}
