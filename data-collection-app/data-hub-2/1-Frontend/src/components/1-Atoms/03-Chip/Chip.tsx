// チップ: 選ぶ・追加するための、丸いボタン(選ばれているときは on)
import type { ButtonHTMLAttributes } from "react";

import styles from "./Chip.module.css";

interface ChipProps extends ButtonHTMLAttributes<HTMLButtonElement> { on?: boolean }

export function Chip({ on = false, className, ...rest }: ChipProps) {
  return <button type="button" aria-pressed={on} className={[styles.chip, on ? styles.on : "", className ?? ""].filter(Boolean).join(" ")} {...rest} />;
}
