// これまでの記録: フォームごとの直近の記録(日時・作業の長さ・各項目の答え)と、記録の総数(total)
import type { AnswerRecord } from "@/functions/api-types";
import { formatAnswer, formatDateTime, formatDuration } from "@/functions/format";
import { formatUser } from "@/functions/user";
import { Card } from "../../1-Atoms/02-Card/Card";
import styles from "./RecordHistory.module.css";

export function RecordHistory({ records, total }: { records: AnswerRecord[]; total: number }) {
  return (
    <Card>
      <h3 className={styles.title}>
        これまでの記録
        <span className={styles.count}> {total}件{total > records.length && `(直近${records.length}件を表示)`}</span>
      </h3>
      {records.length === 0 ? <p className={styles.empty}>まだ記録がありません。</p> : (
        <ul className={styles.list}>
          {records.map((record) => (
            <li key={record.id} className={styles.item}>
              <div className={styles.head}>{formatDateTime(record.started_at)}({formatDuration(record.duration_sec)})<span className={styles.user}> {formatUser(record.user_id, record.user_display_name)}</span></div>
              <div className={styles.values}>{record.values.map(formatAnswer).join(" / ")}</div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
