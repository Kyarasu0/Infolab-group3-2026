// プルダウン: 入力欄(TextField)と同じ見た目。選択肢は、値と表示名の組で渡す
import type { SelectHTMLAttributes } from "react";

import styles from "./SelectField.module.css";

interface SelectFieldProps extends Omit<SelectHTMLAttributes<HTMLSelectElement>, "onChange" | "value"> {
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
}

export function SelectField({ value, options, onChange, className, ...rest }: SelectFieldProps) {
  return (
    <span className={[styles.wrap, className ?? ""].filter(Boolean).join(" ")}>
      <select className={styles.select} value={value} onChange={(event) => onChange(event.target.value)} {...rest}>
        {options.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>
    </span>
  );
}
