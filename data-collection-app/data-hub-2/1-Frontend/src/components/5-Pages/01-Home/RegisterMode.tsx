// 登録モード: 「利用者」と「環境」のどちらを登録するかを選び、一覧と編集画面を出す
import { useState } from "react";

import { applyThreshold, createEnvironment, createUser, searchThreshold, startTuningSession, updateEnvironment, updateUser } from "@/functions/api-client";
import type { Environment, EnvironmentInput, User, UserCreateInput } from "@/functions/api-types";
import { SubTabs } from "../../2-Molecules/07-SubTabs/SubTabs";
import { EnvironmentEditor } from "../../3-Organisms/19-EnvironmentEditor/EnvironmentEditor";
import { EnvironmentList } from "../../3-Organisms/18-EnvironmentList/EnvironmentList";
import { UserEditor } from "../../3-Organisms/16-UserEditor/UserEditor";
import { UserList } from "../../3-Organisms/15-UserList/UserList";
import type { Actions } from "./useActions";
import { useEnvironmentCalibrations } from "./useEnvironmentCalibrations";
import { useEnvironmentTuning } from "./useEnvironmentTuning";
import type { Navigation } from "./useNavigation";

interface RegisterModeProps {
  users: User[];
  environments: Environment[];
  reload: () => Promise<void>;
  navigation: Navigation;
  actions: Actions;
  onSessionStarted: () => Promise<void>;     // 閾値決めの寿司打を始めたあと(入力の画面に移る)
}

export function RegisterMode({ users, environments, reload, navigation, actions, onSessionStarted }: RegisterModeProps) {
  const { editing } = navigation;
  const { guard, notify, busy, fail } = actions;
  const environmentId = editing?.type === "environment" ? editing.id : null;
  const calibrations = useEnvironmentCalibrations(environmentId, fail);
  const tuningState = useEnvironmentTuning(environmentId, fail);
  const [searching, setSearching] = useState(false);

  // 環境の閾値: 閾値決めの寿司打を始める(入力の画面に移る)・閾値を探す(1分ほど)・探した閾値を使う
  const startTuningGame = (id: number) => guard(async () => {
    await startTuningSession(id);
    await onSessionStarted();
    notify("閾値決めの寿司打を始めました。合図に従って、静止5秒のあと、寿司打を1ゲームしてください");
  });
  const searchEnvironmentThreshold = (id: number) => guard(async () => {
    setSearching(true);
    try {
      const found = await searchThreshold(id);
      await tuningState.reload();
      notify(`閾値 ${found.threshold_mg.toFixed(2)} mg が見つかりました。よければ「この閾値を使う」を押してください`);
    } finally {
      setSearching(false);
    }
  });
  const applyEnvironmentThreshold = (id: number, thresholdId: number) => guard(async () => {
    await applyThreshold(id, thresholdId);
    await Promise.all([reload(), tuningState.reload()]);
    notify("この環境で、この閾値を使います");
  });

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
    const id = editing.id;
    return (
      <EnvironmentEditor key={id ?? "new"} environment={environment} calibrations={calibrations} busy={busy} onBack={navigation.close} onSubmit={(input) => saveEnvironment(id, input)}
        tuning={tuningState.tuning} searching={searching}
        onStartTuningGame={() => id !== null && startTuningGame(id)} onSearchThreshold={() => id !== null && searchEnvironmentThreshold(id)}
        onApplyThreshold={(thresholdId) => id !== null && applyEnvironmentThreshold(id, thresholdId)} />
    );
  }
  return (
    <>
      <SubTabs value={navigation.registerTab} onChange={navigation.changeRegisterTab} tabs={[{ name: "users", label: "利用者" }, { name: "environments", label: "環境" }]} />
      {navigation.registerTab === "users" && <UserList users={users} onCreate={() => navigation.openUser(null)} onEdit={(user) => navigation.openUser(user.user_id)} />}
      {navigation.registerTab === "environments" && <EnvironmentList environments={environments} onCreate={() => navigation.openEnvironment(null)} onEdit={(environment) => navigation.openEnvironment(environment.id)} />}
    </>
  );
}
