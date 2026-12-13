// これまでの記録: フォームごとの記録(日時・作業の長さ・各項目の答え)。総数(total)と、利用者・疲労の入力・ストレスの入力での絞り込みつき
import { useState } from "react";

import type { AnswerRecord } from "@/functions/api-types";
import { formatAnswer, formatDateTime, formatDuration } from "@/functions/format";
import { type InputFilter, type RecordFilter, NO_FILTER, filterRecords, isFiltering } from "@/functions/record-filter";
import { formatUser } from "@/functions/user";
import { Card } from "../../1-Atoms/02-Card/Card";
import styles from "./RecordHistory.module.css";

const SHOW_MAX = 10;     // 一覧に出す件数(新しい順)

function InputSelect({ label, value, onChange }: { label: string; value: InputFilter; onChange: (value: InputFilter) => void }) {
  return (
    <label className={styles.filter}>{label}
      <select className={styles.select} value={value} onChange={(event) => onChange(event.target.value as InputFilter)}>
        <option value="all">すべて</option>
        <option value="yes">入力あり</option>
        <option value="no">入力なし</option>
      </select>
    </label>
  );
}

// records は、新しい順に、多めに(最大100件)渡す。total は、フォームの記録の総数
export function RecordHistory({ records, total }: { records: AnswerRecord[]; total: number }) {
  const [filter, setFilter] = useState<RecordFilter>(NO_FILTER);
  const users = [...new Map(records.map((record) => [record.user_id, formatUser(record.user_id, record.user_display_name)]))];
  const shown = filterRecords(records, filter);
  const filtering = isFiltering(filter);

  return (
    <Card>
      <h3 className={styles.title}>
        これまでの記録
        <span className={styles.count}> {filtering ? `${total}件中 ${shown.length}件が該当` : `${total}件`}{shown.length > SHOW_MAX && `(直近${SHOW_MAX}件を表示)`}</span>
      </h3>
      {records.length > 0 && (
        <div className={styles.filters}>
          <label className={styles.filter}>利用者
            <select className={styles.select} value={filter.userId} onChange={(event) => setFilter({ ...filter, userId: event.target.value })}>
              <option value="">全員</option>
              {users.map(([userId, name]) => <option key={userId} value={userId}>{name}</option>)}
            </select>
          </label>
          <InputSelect label="疲労" value={filter.fatigue} onChange={(fatigue) => setFilter({ ...filter, fatigue })} />
          <InputSelect label="ストレス" value={filter.stress} onChange={(stress) => setFilter({ ...filter, stress })} />
        </div>
      )}
      {shown.length === 0 ? <p className={styles.empty}>{records.length === 0 ? "まだ記録がありません。" : "該当する記録がありません。"}</p> : (
        <ul className={styles.list}>
          {shown.slice(0, SHOW_MAX).map((record) => (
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
