// 利用者を選ぶチップ(参加中の人だけ)。ラベルは「表示名（id）」
import type { User } from "@/functions/api-types";
import { formatUser } from "@/functions/user";
import { Chip } from "../../1-Atoms/03-Chip/Chip";
import styles from "./UserPicker.module.css";

interface UserPickerProps {
  users: User[];                       // 登録された利用者の全員(参加中でない人は、ここで除く)
  selectedId: string | null;
  onSelect: (userId: string) => void;
}

export function UserPicker({ users, selectedId, onSelect }: UserPickerProps) {
  const active = users.filter((user) => user.active);
  if (active.length === 0) {
    return <p className={styles.note}>{users.length === 0 ? "利用者が登録されていません。下で登録してください。" : "参加中の利用者がいません。登録するか、フォーム作成モードの「利用者」で、参加中に戻してください。"}</p>;
  }
  return (
    <div className={styles.row} role="group" aria-label="利用者">
      {active.map((user) => <Chip key={user.user_id} on={user.user_id === selectedId} onClick={() => onSelect(user.user_id)}>{formatUser(user.user_id, user.display_name)}</Chip>)}
    </div>
  );
}
