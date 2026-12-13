// 登録モード: 「利用者」と「環境」のどちらを登録するかを選び、一覧と編集画面を出す
import { createEnvironment, createUser, updateEnvironment, updateUser } from "@/functions/api-client";
import type { Environment, EnvironmentInput, User, UserCreateInput } from "@/functions/api-types";
import { SubTabs } from "../../2-Molecules/07-SubTabs/SubTabs";
import { EnvironmentEditor } from "../../3-Organisms/19-EnvironmentEditor/EnvironmentEditor";
import { EnvironmentList } from "../../3-Organisms/18-EnvironmentList/EnvironmentList";
import { UserEditor } from "../../3-Organisms/16-UserEditor/UserEditor";
import { UserList } from "../../3-Organisms/15-UserList/UserList";
import type { Actions } from "./useActions";
import { useEnvironmentCalibrations } from "./useEnvironmentCalibrations";
import type { Navigation } from "./useNavigation";

interface RegisterModeProps {
  users: User[];
  environments: Environment[];
  reload: () => Promise<void>;
  navigation: Navigation;
  actions: Actions;
}

export function RegisterMode({ users, environments, reload, navigation, actions }: RegisterModeProps) {
  const { editing } = navigation;
  const { guard, notify, busy, fail } = actions;
  const calibrations = useEnvironmentCalibrations(editing?.type === "environment" ? editing.id : null, fail);

  // 利用者の登録・保存(削除は無い。直すときは、画面の値をそのまま送る)
  const saveUser = (id: string | null, input: UserCreateInput) => guard(async () => {
    if (id === null) await createUser(input);
    else await updateUser(id, { display_name: input.display_name, note: input.note, active: input.active });
    await reload();
    navigation.close();
    notify(id === null ? "利用者を登録しました" : "利用者を保存しました");
  });

  // 環境の登録・保存(削除は無い。使わなくなったものは、使っていないにする)
  const saveEnvironment = (id: number | null, input: EnvironmentInput) => guard(async () => {
    if (id === null) await createEnvironment(input);
    else await updateEnvironment(id, input);
    await reload();
    navigation.close();
    notify(id === null ? "環境を登録しました" : "環境を保存しました");
  });

  if (editing?.type === "user") {
    const user = users.find((entry) => entry.user_id === editing.id) ?? null;
    return <UserEditor key={editing.id ?? "new"} user={user} busy={busy} onBack={navigation.close} onSubmit={(input) => saveUser(editing.id, input)} />;
  }
  if (editing?.type === "environment") {
    const environment = environments.find((entry) => entry.id === editing.id) ?? null;
    return <EnvironmentEditor key={editing.id ?? "new"} environment={environment} calibrations={calibrations} busy={busy} onBack={navigation.close} onSubmit={(input) => saveEnvironment(editing.id, input)} />;
  }
  return (
    <>
      <SubTabs value={navigation.registerTab} onChange={navigation.changeRegisterTab} tabs={[{ name: "users", label: "利用者" }, { name: "environments", label: "環境" }]} />
      {navigation.registerTab === "users" && <UserList users={users} onCreate={() => navigation.openUser(null)} onEdit={(user) => navigation.openUser(user.user_id)} />}
      {navigation.registerTab === "environments" && <EnvironmentList environments={environments} onCreate={() => navigation.openEnvironment(null)} onEdit={(environment) => navigation.openEnvironment(environment.id)} />}
    </>
  );
}
