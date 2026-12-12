// 利用者の編集画面: ID(新規のときだけ入力)・表示名・メモ・参加中。削除は無い。新規は user が null
import { useState } from "react";

import type { User, UserCreateInput } from "@/functions/api-types";
import { isValidUserId, USER_ID_HINT } from "@/functions/user";
import { Button } from "../../1-Atoms/01-Button/Button";
import { Card } from "../../1-Atoms/02-Card/Card";
import { Chip } from "../../1-Atoms/03-Chip/Chip";
import { TextField } from "../../1-Atoms/05-TextField/TextField";
import { FieldBlock } from "../../2-Molecules/05-FieldBlock/FieldBlock";
import { ScreenHeader } from "../../2-Molecules/01-ScreenHeader/ScreenHeader";
import styles from "./UserEditor.module.css";

interface UserEditorProps {
  user: User | null;
  busy: boolean;
  onSubmit: (input: UserCreateInput) => void;
  onBack: () => void;
}

export function UserEditor({ user, busy, onSubmit, onBack }: UserEditorProps) {
  const [userId, setUserId] = useState(user?.user_id ?? "");
  const [displayName, setDisplayName] = useState(user?.display_name ?? "");
  const [note, setNote] = useState(user?.note ?? "");
  const [active, setActive] = useState(user?.active ?? true);
  const idProblem = user === null && !isValidUserId(userId.trim());

  return (
    <>
      <ScreenHeader title={user ? "利用者を編集" : "利用者を登録"} onBack={onBack} />
      <Card>
        <FieldBlock label="ID" hint={user ? "登録したあとは、変えられません。" : USER_ID_HINT}>
          <TextField value={userId} readOnly={user !== null} maxLength={32} autoCapitalize="none" aria-label="ID" onChange={(event) => setUserId(event.target.value)} />
        </FieldBlock>
        <FieldBlock label="表示名(任意)">
          <TextField value={displayName} maxLength={40} onChange={(event) => setDisplayName(event.target.value)} />
        </FieldBlock>
        <FieldBlock label="メモ(任意)">
          <TextField multiline value={note} maxLength={500} onChange={(event) => setNote(event.target.value)} />
        </FieldBlock>
        <FieldBlock label="参加" hint="参加を終えた人は、参加中を切ると、スタートで選べなくなります。記録は残ります(削除はできません)。">
          <div className={styles.chips}>
            <Chip on={active} onClick={() => setActive(true)}>参加中</Chip>
            <Chip on={!active} onClick={() => setActive(false)}>参加を終了</Chip>
          </div>
        </FieldBlock>
        {idProblem && <p className={styles.problem}>IDを入力してください(英数字と - _ だけ)</p>}
        <Button variant="primary" block disabled={idProblem || busy}
          onClick={() => onSubmit({ user_id: userId.trim(), display_name: displayName.trim(), note: note.trim(), active })}>保存</Button>
      </Card>
    </>
  );
}
