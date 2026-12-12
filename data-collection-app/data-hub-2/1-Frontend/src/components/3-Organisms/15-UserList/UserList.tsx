// 利用者の一覧: 右上の + で新規登録、各行のペンで編集
import type { User } from "@/functions/api-types";
import { formatUser } from "@/functions/user";
import { IconButton } from "../../1-Atoms/04-IconButton/IconButton";
import { ListRow } from "../../2-Molecules/02-ListRow/ListRow";
import { ScreenHeader } from "../../2-Molecules/01-ScreenHeader/ScreenHeader";
import styles from "./UserList.module.css";

interface UserListProps {
  users: User[];
  onCreate: () => void;
  onEdit: (user: User) => void;
}

export function UserList({ users, onCreate, onEdit }: UserListProps) {
  return (
    <>
      <ScreenHeader title="利用者" action={<IconButton icon="plus" label="利用者を新しく登録する" filled onClick={onCreate} />} />
      {users.length === 0 ? (
        <p className={styles.empty}>利用者がまだ登録されていません。右上の + で登録してください。</p>
      ) : (
        <ul className={styles.list}>
          {users.map((user) => (
            <ListRow key={user.user_id} title={formatUser(user.user_id, user.display_name)} onEdit={() => onEdit(user)}
              subtitle={`記録 ${user.record_count}件 / ${user.active ? "参加中" : "参加を終了"}`} />
          ))}
        </ul>
      )}
    </>
  );
}
