// フォーム作成モード: 「フォーム」「特徴量」「利用者」の一覧と、それぞれの編集画面
import { useEffect, useState } from "react";

import { createFeature, createForm, createUser, deleteFeature, deleteForm, exportForm, importFormTemplate, updateFeature, updateForm, updateUser } from "@/functions/api-client";
import type { Feature, FeatureInput, Form, FormInput, FormTemplate, User, UserCreateInput } from "@/functions/api-types";
import { SubTabs } from "../../2-Molecules/07-SubTabs/SubTabs";
import { FeatureEditor } from "../../3-Organisms/02-FeatureEditor/FeatureEditor";
import { FeatureList } from "../../3-Organisms/01-FeatureList/FeatureList";
import { FormEditor } from "../../3-Organisms/04-FormEditor/FormEditor";
import { FormList } from "../../3-Organisms/03-FormList/FormList";
import { SharedFormList } from "../../3-Organisms/17-SharedFormList/SharedFormList";
import { UserEditor } from "../../3-Organisms/16-UserEditor/UserEditor";
import { UserList } from "../../3-Organisms/15-UserList/UserList";
import type { Actions } from "./useActions";
import type { Navigation } from "./useNavigation";

interface BuildModeProps {
  features: Feature[];
  forms: Form[];
  users: User[];
  templates: FormTemplate[];                  // 共有されているフォーム
  reloadTemplates: () => Promise<void>;
  reload: () => Promise<void>;
  navigation: Navigation;
  actions: Actions;
}

export function BuildMode({ features, forms, users, templates, reloadTemplates, reload, navigation, actions }: BuildModeProps) {
  const { editing } = navigation;
  const { guard, notify, busy, fail } = actions;
  const [templateError, setTemplateError] = useState<string | null>(null);
  const [importing, setImporting] = useState<string | null>(null);

  // フォームの一覧を開いたとき、共有されているフォームを読み直す
  const showingForms = navigation.tab === "forms" && editing === null;
  useEffect(() => {
    if (showingForms) reloadTemplates().catch(fail);
  }, [showingForms, reloadTemplates, fail]);

  // 共有されているフォームを取り込む(失敗の理由は、その節の上に出す)
  const importTemplate = async (fileName: string) => {
    setTemplateError(null);
    setImporting(fileName);
    try {
      await importFormTemplate(fileName);
      await reload();
      notify("取り込みました");
    } catch (reason) {
      setTemplateError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setImporting(null);
      await reloadTemplates().catch(fail);          // 取り込めたか、状態が変わったかを、読み直す
    }
  };

  // フォームの定義を、共有用に書き出す
  const exportToFile = (formId: number) => guard(async () => {
    const result = await exportForm(formId);
    await reloadTemplates();
    notify(`${result.path} に書き出しました。git に追加して push すると、他の人が取り込めます`);
  });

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
        onSubmit={(input) => saveForm(editing.id, input)} onDelete={() => editing.id !== null && removeForm(editing.id)} onExport={() => editing.id !== null && exportToFile(editing.id)}
        onCreateFeature={(draft, section) => navigation.createFeatureForForm(editing.id, draft, section)} />
    );
  }
  return (
    <>
      <SubTabs value={navigation.tab} onChange={navigation.changeTab} tabs={[{ name: "forms", label: "フォーム" }, { name: "features", label: "特徴量" }, { name: "users", label: "利用者" }]} />
      {navigation.tab === "forms" && (
        <>
          <FormList forms={forms} onCreate={() => navigation.openForm(null)} onEdit={(form) => navigation.openForm(form.id)} />
          <SharedFormList templates={templates} error={templateError} importing={importing} onImport={importTemplate} />
        </>
      )}
      {navigation.tab === "features" && <FeatureList features={features} onCreate={() => navigation.openFeature(null)} onEdit={(feature) => navigation.openFeature(feature.id)} />}
      {navigation.tab === "users" && <UserList users={users} onCreate={() => navigation.openUser(null)} onEdit={(user) => navigation.openUser(user.user_id)} />}
    </>
  );
}
