// 特徴量の一覧: 右上の + で新規作成、各行のペンで編集
import type { Feature } from "@/functions/api-types";
import { kindLabel } from "@/functions/feature-kinds";
import { IconButton } from "../../1-Atoms/04-IconButton/IconButton";
import { ListRow } from "../../2-Molecules/02-ListRow/ListRow";
import { ScreenHeader } from "../../2-Molecules/01-ScreenHeader/ScreenHeader";
import styles from "./FeatureList.module.css";

interface FeatureListProps {
  features: Feature[];
  onCreate: () => void;
  onEdit: (feature: Feature) => void;
}

export function FeatureList({ features, onCreate, onEdit }: FeatureListProps) {
  return (
    <>
      <ScreenHeader title="特徴量" action={<IconButton icon="plus" label="特徴量を新しく作る" filled onClick={onCreate} />} />
      {features.length === 0 ? (
        <p className={styles.empty}>特徴量がまだありません。右上の + で、「速さ」「強さ」のように、今回測りたい項目を作ってください。</p>
      ) : (
        <ul className={styles.list}>
          {features.map((feature) => (
            <ListRow key={feature.id} title={feature.name} onEdit={() => onEdit(feature)}
              subtitle={`${kindLabel(feature.kind)} / ${feature.form_count > 0 ? `${feature.form_count}個のフォームで使用` : "どのフォームにも未使用"}`} />
          ))}
        </ul>
      )}
    </>
  );
}
