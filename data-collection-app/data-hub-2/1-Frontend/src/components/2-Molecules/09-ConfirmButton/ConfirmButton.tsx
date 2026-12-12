// 2段階の確認つきのボタン: 1回目は確認の文を出し、「本当に〜」を押したときだけ実行する(window.confirm は使わない)
import { useState } from "react";

import { Banner } from "../../1-Atoms/06-Banner/Banner";
import { Button } from "../../1-Atoms/01-Button/Button";
import styles from "./ConfirmButton.module.css";

interface ConfirmButtonProps {
  label: string;             // 最初のボタン(例: 削除)
  confirmLabel: string;      // 2回目のボタン(例: 本当に削除)
  message: string;           // 確認の文
  onConfirm: () => void;
  disabled?: boolean;
}

export function ConfirmButton({ label, confirmLabel, message, onConfirm, disabled }: ConfirmButtonProps) {
  const [asking, setAsking] = useState(false);
  if (!asking) return <Button variant="danger" block disabled={disabled} onClick={() => setAsking(true)}>{label}</Button>;
  return (
    <Banner tone="warn">
      <p className={styles.message}>{message}</p>
      <div className={styles.buttons}>
        <Button variant="danger" onClick={() => { setAsking(false); onConfirm(); }}>{confirmLabel}</Button>
        <Button variant="text" onClick={() => setAsking(false)}>やめる</Button>
      </div>
    </Banner>
  );
}
