// フォームに入れた特徴量の1行: 名前と、上へ・下へ・外すボタン
import { IconButton } from "../../1-Atoms/04-IconButton/IconButton";
import styles from "./FeatureOrderRow.module.css";

interface FeatureOrderRowProps {
  name: string;
  subtitle: string;
  canMoveUp: boolean;
  canMoveDown: boolean;
  onMoveUp: () => void;
  onMoveDown: () => void;
  onRemove: () => void;
}

export function FeatureOrderRow({ name, subtitle, canMoveUp, canMoveDown, onMoveUp, onMoveDown, onRemove }: FeatureOrderRowProps) {
  return (
    <li className={styles.row}>
      <div className={styles.body}>
        <span className={styles.name}>{name}</span>
        <span className={styles.subtitle}>{subtitle}</span>
      </div>
      <IconButton icon="up" label={`${name}を上へ`} disabled={!canMoveUp} onClick={onMoveUp} />
      <IconButton icon="down" label={`${name}を下へ`} disabled={!canMoveDown} onClick={onMoveDown} />
      <IconButton icon="close" label={`${name}を外す`} onClick={onRemove} />
    </li>
  );
}
