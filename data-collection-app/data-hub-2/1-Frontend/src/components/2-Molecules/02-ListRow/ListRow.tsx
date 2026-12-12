// 一覧の1行: 左に名前と補足、右に編集ボタン(ペン)。行を押しても編集に入れる
import { IconButton } from "../../1-Atoms/04-IconButton/IconButton";
import styles from "./ListRow.module.css";

interface ListRowProps {
  title: string;
  subtitle?: string;
  onEdit: () => void;
}

export function ListRow({ title, subtitle, onEdit }: ListRowProps) {
  return (
    <li className={styles.row}>
      <button type="button" className={styles.body} onClick={onEdit}>
        <span className={styles.title}>{title}</span>
        {subtitle && <span className={styles.subtitle}>{subtitle}</span>}
      </button>
      <IconButton icon="pen" label={`${title}を編集`} onClick={onEdit} />
    </li>
  );
}
