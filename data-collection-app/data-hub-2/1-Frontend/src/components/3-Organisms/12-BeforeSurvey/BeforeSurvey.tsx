// 開始前アンケート: スタートの前に、選んだフォームの before_features に答える(種類ごとの入力)
import type { Feature } from "@/functions/api-types";
import type { AnswerDraft } from "@/functions/answer-draft";
import { AnswerField } from "../09-AnswerField/AnswerField";
import styles from "./BeforeSurvey.module.css";

interface BeforeSurveyProps {
  features: Feature[];
  draft: AnswerDraft;
  onChange: (featureId: number, value: number | string) => void;
}

export function BeforeSurvey({ features, draft, onChange }: BeforeSurveyProps) {
  if (features.length === 0) return null;
  return (
    <section className={styles.section} aria-label="開始前アンケート">
      <h3 className={styles.title}>開始前アンケート({features.length}項目)</h3>
      {features.map((feature) => <AnswerField key={feature.id} feature={feature} value={draft[feature.id]} onChange={(value) => onChange(feature.id, value)} />)}
    </section>
  );
}
