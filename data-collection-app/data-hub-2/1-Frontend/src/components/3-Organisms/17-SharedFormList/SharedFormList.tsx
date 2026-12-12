// 「共有されているフォーム」: git で共有された forms/*.json の一覧と、取り込みボタン
import type { FormTemplate } from "@/functions/api-types";
import { Banner } from "../../1-Atoms/06-Banner/Banner";
import { Button } from "../../1-Atoms/01-Button/Button";
import { TemplateRow } from "../../2-Molecules/13-TemplateRow/TemplateRow";
import styles from "./SharedFormList.module.css";

interface SharedFormListProps {
  templates: FormTemplate[];
  error: string | null;               // 取り込みの失敗の理由(この節の上に出す)
  importing: string | null;           // 取り込み中のファイル名
  onImport: (fileName: string) => void;
}

const subtitle = (template: FormTemplate) =>
  `開始前 ${template.before_count}項目 / 終了後 ${template.after_count}項目 / 保存先 ml/data/${template.data_folder}`;

// status ごとの右側
function action(template: FormTemplate, importing: string | null, onImport: (fileName: string) => void) {
  if (template.status === "new") {
    return <Button variant="secondary" disabled={importing !== null} onClick={() => onImport(template.file)}>取り込む</Button>;
  }
  if (template.status === "imported") return <span>取り込み済み</span>;
  if (template.status === "conflict") return <span>取り込めません</span>;
  return <span>ファイルが正しくありません</span>;
}

export function SharedFormList({ templates, error, importing, onImport }: SharedFormListProps) {
  return (
    <section className={styles.section} aria-label="共有されているフォーム">
      <h2 className={styles.title}>共有されているフォーム</h2>
      <p className={styles.note}>他の人が書き出して git に入れたフォームを、pull したあと、ここから取り込めます。</p>
      {error && <Banner tone="warn">{error}</Banner>}
      {templates.length === 0 ? (
        <p className={styles.note}>共有されているフォームは、まだありません。フォームの編集画面の「共有用に書き出す」で、作れます。</p>
      ) : (
        <ul className={styles.list}>
          {templates.map((template) => (
            <TemplateRow key={template.file} title={template.name || template.file} subtitle={subtitle(template)}
              reason={template.status === "conflict" || template.status === "invalid" ? template.reason : null}>
              {action(template, importing, onImport)}
            </TemplateRow>
          ))}
        </ul>
      )}
    </section>
  );
}
