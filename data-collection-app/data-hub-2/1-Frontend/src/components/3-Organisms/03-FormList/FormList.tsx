// フォームの一覧: 右上の + で新規作成、各行のペンで編集
import type { Form } from "@/functions/api-types";
import { IconButton } from "../../1-Atoms/04-IconButton/IconButton";
import { ListRow } from "../../2-Molecules/02-ListRow/ListRow";
import { ScreenHeader } from "../../2-Molecules/01-ScreenHeader/ScreenHeader";
import styles from "./FormList.module.css";

interface FormListProps {
  forms: Form[];
  onCreate: () => void;
  onEdit: (form: Form) => void;
}

const summarize = (form: Form) =>
  `開始前 ${form.before_features.length}項目 / 終了後 ${form.after_features.length}項目 / 保存先 ml/data/${form.data_folder} / 記録 ${form.record_count}件`;

export function FormList({ forms, onCreate, onEdit }: FormListProps) {
  return (
    <>
      <ScreenHeader title="フォーム" action={<IconButton icon="plus" label="フォームを新しく作る" filled onClick={onCreate} />} />
      {forms.length === 0 ? (
        <p className={styles.empty}>フォームがまだありません。右上の + で作ってください(名前をつけて、開始前・終了後のアンケートに特徴量を入れていくだけです)。</p>
      ) : (
        <ul className={styles.list}>
          {forms.map((form) => <ListRow key={form.id} title={form.name} subtitle={summarize(form)} onEdit={() => onEdit(form)} />)}
        </ul>
      )}
    </>
  );
}
