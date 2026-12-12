// 「初めての方は登録」: IDと表示名を入れて登録する(エラーは、この欄に出す)。利用者が1人もいなければ、開いて出す
import { useEffect, useState } from "react";

import { isValidUserId, USER_ID_HINT } from "@/functions/user";
import { Banner } from "../../1-Atoms/06-Banner/Banner";
import { Button } from "../../1-Atoms/01-Button/Button";
import { TextField } from "../../1-Atoms/05-TextField/TextField";
import { FieldBlock } from "../../2-Molecules/05-FieldBlock/FieldBlock";
import styles from "./UserRegistration.module.css";

interface UserRegistrationProps {
  noUsers: boolean;                                                    // 登録された利用者が1人もいないか
  onRegister: (userId: string, displayName: string) => Promise<void>;  // 失敗したら、例外を投げる(理由を、この欄に出す)
}

export function UserRegistration({ noUsers, onRegister }: UserRegistrationProps) {
  const [open, setOpen] = useState(noUsers);
  const [userId, setUserId] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (noUsers) setOpen(true);
  }, [noUsers]);

  const register = async () => {
    setBusy(true);
    setError(null);
    try {
      await onRegister(userId.trim(), displayName.trim());
      setUserId("");
      setDisplayName("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  };

  return (
    <details className={styles.details} open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className={styles.summary}>初めての方は登録</summary>
      {noUsers && <Banner>利用者が登録されていません。登録してください。</Banner>}
      <FieldBlock label="ID" hint={USER_ID_HINT}>
        <TextField value={userId} maxLength={32} autoCapitalize="none" aria-label="ID" onChange={(event) => setUserId(event.target.value)} />
      </FieldBlock>
      <FieldBlock label="表示名(任意)">
        <TextField value={displayName} maxLength={40} aria-label="表示名" onChange={(event) => setDisplayName(event.target.value)} />
      </FieldBlock>
      {error && <Banner tone="warn">{error}</Banner>}
      <Button variant="secondary" block disabled={!isValidUserId(userId.trim()) || busy} onClick={register}>登録する</Button>
    </details>
  );
}
