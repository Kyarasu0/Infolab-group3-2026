// フォームの編集画面: 名前・保存先のフォルダ・2つのアンケート(開始前 / 終了後)に、特徴量を入れていく。新規は form が null
import { useState } from "react";

import type { Feature, Form, FormInput } from "@/functions/api-types";
import { draftFromForm, draftToFormInput, emptyFormDraft, formProblems, type FormDraft, type Section } from "@/functions/form-draft";
import { Button } from "../../1-Atoms/01-Button/Button";
import { Card } from "../../1-Atoms/02-Card/Card";
import { TextField } from "../../1-Atoms/05-TextField/TextField";
import { ConfirmButton } from "../../2-Molecules/09-ConfirmButton/ConfirmButton";
import { FieldBlock } from "../../2-Molecules/05-FieldBlock/FieldBlock";
import { ScreenHeader } from "../../2-Molecules/01-ScreenHeader/ScreenHeader";
import { QuestionnaireSection } from "../11-QuestionnaireSection/QuestionnaireSection";
import styles from "./FormEditor.module.css";

interface FormEditorProps {
  form: Form | null;
  draft: FormDraft | null;           // あれば、form より優先する(特徴量を作りに行って、戻ってきたとき)
  features: Feature[];
  busy: boolean;
  onSubmit: (input: FormInput) => void;
  onDelete: () => void;
  onBack: () => void;
  onExport: () => void;              // 共有用に書き出す(保存済みの内容が書き出される)
  onCreateFeature: (draft: FormDraft, section: Section) => void;
}

export function FormEditor({ form, draft: initialDraft, features, busy, onSubmit, onDelete, onBack, onExport, onCreateFeature }: FormEditorProps) {
  const [draft, setDraft] = useState<FormDraft>(() => initialDraft ?? (form ? draftFromForm(form) : emptyFormDraft()));
  const change = (changes: Partial<FormDraft>) => setDraft((current) => ({ ...current, ...changes }));
  const locked = form !== null && form.record_count > 0;      // 記録があるフォームは、保存先を変えられない
  const problems = formProblems(draft, locked);
  const unsaved = form !== null && JSON.stringify(draft) !== JSON.stringify(draftFromForm(form));   // 書き出されるのは、保存済みの内容

  return (
    <>
      <ScreenHeader title={form ? "フォームを編集" : "フォームを作る"} onBack={onBack} />
      <Card>
        <FieldBlock label="フォームの名前">
          <TextField value={draft.name} maxLength={40} placeholder="例: 速さと強さ" onChange={(event) => change({ name: event.target.value })} />
        </FieldBlock>

        <FieldBlock label="保存先のフォルダ" hint={locked ? `記録が${form?.record_count}件あるので、変えられません。` : "空欄なら、自動で決まります(form-番号)。英数字と - _ で、40文字まで"}>
          <div className={styles.folder}>
            <span className={styles.prefix}>ml/data/</span>
            <TextField value={draft.dataFolder} readOnly={locked} maxLength={40} placeholder={form ? undefined : "自動"} aria-label="保存先のフォルダ"
              onChange={(event) => change({ dataFolder: event.target.value })} />
          </div>
        </FieldBlock>

        <QuestionnaireSection title="開始前アンケート" note="スタートを押す前に答えます。" features={features} ids={draft.beforeIds}
          onChange={(beforeIds) => change({ beforeIds })} onCreateFeature={() => onCreateFeature(draft, "before")} />
        <QuestionnaireSection title="終了後アンケート" note="作業終わりを押したあとに答えます。空なら、作業終わりですぐ記録されます。" features={features} ids={draft.afterIds}
          onChange={(afterIds) => change({ afterIds })} onCreateFeature={() => onCreateFeature(draft, "after")} />
        <p className={styles.note}>同じ特徴量を両方に入れると、「疲労(開始前)」「疲労(終了後)」のように、名前が付いて保存されます。</p>

        {problems.length > 0 && <p className={styles.problem}>{problems.join(" / ")}</p>}
        <Button variant="primary" block disabled={problems.length > 0 || busy} onClick={() => onSubmit(draftToFormInput(draft))}>保存</Button>
      </Card>
      {form && (
        <Card>
          <Button variant="secondary" block disabled={unsaved || busy} onClick={onExport}>共有用に書き出す</Button>
          <p className={styles.note}>{unsaved ? "先に保存してください(書き出されるのは、保存済みの内容です)。" : "data-hub-2/forms/ に書き出します。git に追加して push すると、他の人が取り込めます。"}</p>
        </Card>
      )}
      {form && (
        <ConfirmButton label="このフォームを削除" confirmLabel="本当に削除" disabled={busy}
          message={`「${form.name}」を削除します。このフォームの記録(${form.record_count}件)も消えます。`} onConfirm={onDelete} />
      )}
    </>
  );
}
