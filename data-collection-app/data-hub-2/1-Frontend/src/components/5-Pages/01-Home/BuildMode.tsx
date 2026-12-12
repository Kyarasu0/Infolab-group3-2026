// フォーム作成モード: 「フォーム」「特徴量」「利用者」の一覧と、それぞれの編集画面
import { createFeature, createForm, createUser, deleteFeature, deleteForm, updateFeature, updateForm, updateUser } from "@/functions/api-client";
import type { Feature, FeatureInput, Form, FormInput, User, UserCreateInput } from "@/functions/api-types";
import { SubTabs } from "../../2-Molecules/07-SubTabs/SubTabs";
import { FeatureEditor } from "../../3-Organisms/02-FeatureEditor/FeatureEditor";
import { FeatureList } from "../../3-Organisms/01-FeatureList/FeatureList";
import { FormEditor } from "../../3-Organisms/04-FormEditor/FormEditor";
import { FormList } from "../../3-Organisms/03-FormList/FormList";
import { UserEditor } from "../../3-Organisms/16-UserEditor/UserEditor";
import { UserList } from "../../3-Organisms/15-UserList/UserList";
import type { Actions } from "./useActions";
import type { Navigation } from "./useNavigation";

interface BuildModeProps {
  features: Feature[];
  forms: Form[];
  users: User[];
  reload: () => Promise<void>;
  navigation: Navigation;
  actions: Actions;
}

export function BuildMode({ features, forms, users, reload, navigation, actions }: BuildModeProps) {
  const { editing } = navigation;
  const { guard, notify, busy } = actions;

  // 特徴量の保存・削除
  const saveFeature = (id: number | null, input: FeatureInput) => guard(async () => {
    const saved = id === null ? await createFeature(input) : await updateFeature(id, input);
    await reload();
    navigation.finishFeature(saved.id, id === null);
    notify(id === null ? "特徴量を作りました" : "特徴量を保存しました");
  });
  const removeFeature = (id: number) => guard(async () => {
    await deleteFeature(id);
    await reload();
    navigation.close();
    notify("特徴量を削除しました");
  });

  // フォームの保存・削除
  const saveForm = (id: number | null, input: FormInput) => guard(async () => {
    if (id === null) await createForm(input);
    else await updateForm(id, input);
    await reload();
    navigation.close();
    notify(id === null ? "フォームを作りました" : "フォームを保存しました");
  });
  const removeForm = (id: number) => guard(async () => {
    await deleteForm(id);
    await reload();
    navigation.close();
    notify("フォームを削除しました");
  });

  // 利用者の登録・保存(削除は無い。直すときは、画面の値をそのまま送る)
  const saveUser = (id: string | null, input: UserCreateInput) => guard(async () => {
    if (id === null) await createUser(input);
    else await updateUser(id, { display_name: input.display_name, note: input.note, active: input.active });
    await reload();
    navigation.close();
    notify(id === null ? "利用者を登録しました" : "利用者を保存しました");
  });

  if (editing?.type === "user") {
    const user = users.find((entry) => entry.user_id === editing.id) ?? null;
    return <UserEditor key={editing.id ?? "new"} user={user} busy={busy} onBack={navigation.close} onSubmit={(input) => saveUser(editing.id, input)} />;
  }
  if (editing?.type === "feature") {
    const feature = features.find((entry) => entry.id === editing.id) ?? null;
    return (
      <FeatureEditor key={editing.id ?? "new"} feature={feature} busy={busy} onBack={navigation.close}
        onSubmit={(input) => saveFeature(editing.id, input)} onDelete={() => editing.id !== null && removeFeature(editing.id)} />
    );
  }
  if (editing?.type === "form") {
    const form = forms.find((entry) => entry.id === editing.id) ?? null;
    return (
      <FormEditor key={editing.id ?? "new"} form={form} draft={editing.draft} features={features} busy={busy} onBack={navigation.close}
        onSubmit={(input) => saveForm(editing.id, input)} onDelete={() => editing.id !== null && removeForm(editing.id)}
        onCreateFeature={(draft, section) => navigation.createFeatureForForm(editing.id, draft, section)} />
    );
  }
  return (
    <>
      <SubTabs value={navigation.tab} onChange={navigation.changeTab} tabs={[{ name: "forms", label: "フォーム" }, { name: "features", label: "特徴量" }, { name: "users", label: "利用者" }]} />
      {navigation.tab === "forms" && <FormList forms={forms} onCreate={() => navigation.openForm(null)} onEdit={(form) => navigation.openForm(form.id)} />}
      {navigation.tab === "features" && <FeatureList features={features} onCreate={() => navigation.openFeature(null)} onEdit={(feature) => navigation.openFeature(feature.id)} />}
      {navigation.tab === "users" && <UserList users={users} onCreate={() => navigation.openUser(null)} onEdit={(user) => navigation.openUser(user.user_id)} />}
    </>
  );
}
