import { useState } from "react";

import type { FormDraft, Section } from "@/functions/form-draft";
import type { Mode } from "../../2-Molecules/06-ModeBar/ModeBar";

export type BuildTab = "forms" | "features";
export type RegisterTab = "users" | "environments";      // 登録モードで、利用者の登録か、環境の登録かを選ぶ

// 編集画面を開いているか。特徴量の編集は、フォームの編集から「新しく作る」で来たとき、戻り先(フォームと編集中の値)を持つ
export type Editing =
  | null
  | { type: "feature"; id: number | null; returnTo: { formId: number | null; draft: FormDraft; section: Section } | null }
  | { type: "form"; id: number | null; draft: FormDraft | null }
  | { type: "user"; id: string | null }       // 利用者のidは文字
  | { type: "environment"; id: number | null };

// 画面の切り替え(モード・タブ・編集画面)。react-router は使わず、状態で持つ
export function useNavigation() {
  const [mode, setMode] = useState<Mode>("input");
  const [tab, setTab] = useState<BuildTab>("forms");
  const [registerTab, setRegisterTab] = useState<RegisterTab>("users");
  const [editing, setEditing] = useState<Editing>(null);

  return {
    mode, tab, registerTab, editing,
    changeMode: (next: Mode) => { setMode(next); setEditing(null); },
    changeTab: (next: BuildTab) => { setTab(next); setEditing(null); },
    changeRegisterTab: (next: RegisterTab) => { setRegisterTab(next); setEditing(null); },
    openFeature: (id: number | null) => setEditing({ type: "feature", id, returnTo: null }),
    openForm: (id: number | null) => setEditing({ type: "form", id, draft: null }),
    openUser: (id: string | null) => setEditing({ type: "user", id }),
    openEnvironment: (id: number | null) => setEditing({ type: "environment", id }),
    // フォームの編集中に、特徴量を新しく作りに行く(編集中の値と、どちらの節かを持っていく)
    createFeatureForForm: (formId: number | null, draft: FormDraft, section: Section) =>
      setEditing({ type: "feature", id: null, returnTo: { formId, draft, section } }),
    // 編集画面を閉じる(戻り先があれば、フォームの編集に戻る)
    close: () => setEditing((current) =>
      current?.type === "feature" && current.returnTo ? { type: "form", id: current.returnTo.formId, draft: current.returnTo.draft } : null),
    // 特徴量を保存したあと(新しく作ったなら、戻り先のフォームの、その節に入れた状態にする)
    finishFeature: (savedId: number, created: boolean) => setEditing((current) => {
      if (current?.type !== "feature" || !current.returnTo) return null;
      const { formId, draft, section } = current.returnTo;
      const key = section === "before" ? "beforeIds" : "afterIds";
      const ids = created && !draft[key].includes(savedId) ? [...draft[key], savedId] : draft[key];
      return { type: "form", id: formId, draft: { ...draft, [key]: ids } };
    }),
  };
}

export type Navigation = ReturnType<typeof useNavigation>;
