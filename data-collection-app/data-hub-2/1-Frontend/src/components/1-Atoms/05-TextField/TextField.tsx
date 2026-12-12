// 入力欄: 1行(複数行にもできる)
import type { InputHTMLAttributes, TextareaHTMLAttributes } from "react";

import styles from "./TextField.module.css";

type TextFieldProps =
  | ({ multiline?: false } & InputHTMLAttributes<HTMLInputElement>)
  | ({ multiline: true } & TextareaHTMLAttributes<HTMLTextAreaElement>);

export function TextField(props: TextFieldProps) {
  if (props.multiline) {
    const { multiline: _multiline, className, ...rest } = props;
    return <textarea className={[styles.field, styles.multiline, className ?? ""].filter(Boolean).join(" ")} {...rest} />;
  }
  const { multiline: _multiline, className, ...rest } = props;
  return <input className={[styles.field, className ?? ""].filter(Boolean).join(" ")} {...rest} />;
}
