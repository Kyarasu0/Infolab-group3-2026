// 知らせ(トースト): 「記録しました」など、短い結果の表示
import styles from "./Toast.module.css";

export function Toast({ message }: { message: string | null }) {
  return message ? <div role="status" className={styles.toast}>{message}</div> : null;
}
