// アンケート1つ分(開始前 / 終了後)の特徴量の編集: 入れた並び(上へ・下へ・外す)と、追加、新しく作る
import type { Feature } from "@/functions/api-types";
import { kindLabel } from "@/functions/feature-kinds";
import { Button } from "../../1-Atoms/01-Button/Button";
import { Chip } from "../../1-Atoms/03-Chip/Chip";
import { FeatureOrderRow } from "../../2-Molecules/12-FeatureOrderRow/FeatureOrderRow";
import styles from "./QuestionnaireSection.module.css";

interface QuestionnaireSectionProps {
  title: string;
  note: string;                       // 節の説明(いつ答えるか)
  features: Feature[];                // 作ってある特徴量の全部
  ids: number[];                      // この節に入れた特徴量のid(順)
  onChange: (ids: number[]) => void;
  onCreateFeature: () => void;
}

export function QuestionnaireSection({ title, note, features, ids, onChange, onCreateFeature }: QuestionnaireSectionProps) {
  const byId = new Map(features.map((feature) => [feature.id, feature]));
  const included = ids.map((id) => byId.get(id)).filter((feature): feature is Feature => feature !== undefined);
  const addable = features.filter((feature) => !ids.includes(feature.id));

  const move = (index: number, step: number) => {
    const next = [...ids];
    [next[index], next[index + step]] = [next[index + step], next[index]];
    onChange(next);
  };

  return (
    <section className={styles.section} aria-label={title}>
      <h3 className={styles.title}>{title}({ids.length}項目)</h3>
      <p className={styles.note}>{note}</p>
      {included.length === 0 ? <p className={styles.note}>まだ入っていません(空でもかまいません)。</p> : (
        <ol className={styles.list}>
          {included.map((feature, index) => (
            <FeatureOrderRow key={feature.id} name={feature.name} subtitle={kindLabel(feature.kind)}
              canMoveUp={index > 0} canMoveDown={index < included.length - 1}
              onMoveUp={() => move(index, -1)} onMoveDown={() => move(index, 1)}
              onRemove={() => onChange(ids.filter((id) => id !== feature.id))} />
          ))}
        </ol>
      )}
      <div className={styles.label}>特徴量を追加</div>
      {features.length === 0 && <p className={styles.note}>特徴量がまだありません。下のボタンで作ってください。</p>}
      {features.length > 0 && addable.length === 0 && <p className={styles.note}>すべての特徴量を入れました。</p>}
      <div className={styles.chips}>
        {addable.map((feature) => <Chip key={feature.id} onClick={() => onChange([...ids, feature.id])}>+ {feature.name}</Chip>)}
      </div>
      <Button variant="secondary" onClick={onCreateFeature}>+ 特徴量を新しく作る</Button>
    </section>
  );
}
