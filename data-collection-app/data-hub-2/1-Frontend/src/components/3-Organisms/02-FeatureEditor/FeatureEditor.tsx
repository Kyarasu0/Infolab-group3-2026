// 特徴量の編集画面: 名前・説明・種類(と、種類ごとの設定)。新規は feature が null
import { useState } from "react";

import type { Feature, FeatureInput } from "@/functions/api-types";
import { draftFromFeature, draftToInput, emptyFeatureDraft, MAX_OPTIONS, SCALE_LABEL_MAX, SCALE_LEVELS, validateDraft, type FeatureDraft } from "@/functions/feature-draft";
import { FEATURE_KINDS } from "@/functions/feature-kinds";
import { Button } from "../../1-Atoms/01-Button/Button";
import { Card } from "../../1-Atoms/02-Card/Card";
import { Chip } from "../../1-Atoms/03-Chip/Chip";
import { TextField } from "../../1-Atoms/05-TextField/TextField";
import { ConfirmButton } from "../../2-Molecules/09-ConfirmButton/ConfirmButton";
import { FieldBlock } from "../../2-Molecules/05-FieldBlock/FieldBlock";
import { OptionListEditor } from "../../2-Molecules/10-OptionListEditor/OptionListEditor";
import { ScreenHeader } from "../../2-Molecules/01-ScreenHeader/ScreenHeader";
import styles from "./FeatureEditor.module.css";

interface FeatureEditorProps {
  feature: Feature | null;
  busy: boolean;
  onSubmit: (input: FeatureInput) => void;
  onDelete: () => void;
  onBack: () => void;
}

export function FeatureEditor({ feature, busy, onSubmit, onDelete, onBack }: FeatureEditorProps) {
  const [draft, setDraft] = useState<FeatureDraft>(() => (feature ? draftFromFeature(feature) : emptyFeatureDraft()));
  const change = (changes: Partial<FeatureDraft>) => setDraft((current) => ({ ...current, ...changes }));
  const problem = validateDraft(draft);
  const kind = FEATURE_KINDS.find((entry) => entry.name === draft.kind);

  return (
    <>
      <ScreenHeader title={feature ? "特徴量を編集" : "特徴量を作る"} onBack={onBack} />
      <Card>
        <FieldBlock label="名前" hint="例: 速さ、強さ、集中できた度合い">
          <TextField value={draft.name} maxLength={40} placeholder="特徴量の名前" onChange={(event) => change({ name: event.target.value })} />
        </FieldBlock>
        <FieldBlock label="説明(任意)" hint="入力するときに、項目名の下に表示されます">
          <TextField multiline value={draft.description} maxLength={200} onChange={(event) => change({ description: event.target.value })} />
        </FieldBlock>
        <FieldBlock label="答え方" description={kind?.description}>
          <div className={styles.chips}>
            {FEATURE_KINDS.map((entry) => <Chip key={entry.name} on={draft.kind === entry.name} onClick={() => change({ kind: entry.name })}>{entry.label}</Chip>)}
          </div>
        </FieldBlock>

        {draft.kind === "scale" && (
          <FieldBlock label="数字ごとの目安(任意)" description="1〜5のボタンの下に、それぞれが、どのくらいかを一覧で出します。5つとも入力するか、全部空にします。">
            <div className={styles.levels}>
              {SCALE_LEVELS.map((level, index) => (
                <TextField key={level} placeholder={`${level} のとき(例: ${["休憩直後で絶好調", "少し疲れた", "普通", "かなり疲れた", "へとへと"][index]})`} aria-label={`${level}の目安`} maxLength={SCALE_LABEL_MAX}
                  value={draft.scaleLabels[index]} onChange={(event) => change({ scaleLabels: draft.scaleLabels.map((label, at) => (at === index ? event.target.value : label)) })} />
              ))}
            </div>
          </FieldBlock>
        )}
        {draft.kind === "choice" && (
          <FieldBlock label="選択肢" hint={`2〜${MAX_OPTIONS}個`}>
            <OptionListEditor options={draft.options} max={MAX_OPTIONS} onChange={(options) => change({ options })} />
          </FieldBlock>
        )}
        {draft.kind === "number" && (
          <FieldBlock label="範囲と単位(どれも任意)">
            <div className={styles.numbers}>
              <TextField type="number" inputMode="decimal" step="any" placeholder="最小" aria-label="最小" value={draft.minText} onChange={(event) => change({ minText: event.target.value })} />
              <TextField type="number" inputMode="decimal" step="any" placeholder="最大" aria-label="最大" value={draft.maxText} onChange={(event) => change({ maxText: event.target.value })} />
              <TextField placeholder="単位" aria-label="単位" maxLength={10} value={draft.unit} onChange={(event) => change({ unit: event.target.value })} />
            </div>
          </FieldBlock>
        )}

        {problem && <p className={styles.problem}>{problem}</p>}
        <Button variant="primary" block disabled={problem !== null || busy} onClick={() => onSubmit(draftToInput(draft))}>保存</Button>
      </Card>
      {feature && (
        <ConfirmButton label="この特徴量を削除" confirmLabel="本当に削除" disabled={busy}
          message={`「${feature.name}」を削除します。フォームで使われているときは、削除できません。`} onConfirm={onDelete} />
      )}
    </>
  );
}
