// これまでの記録: フォームごとの記録(日時・作業の長さ・各項目の答え。目のアイコンで、打鍵の検出数のモーダル)。総数(total)と、利用者・疲労の入力・ストレスの入力での絞り込みつき
import { type ReactNode, useState } from "react";

import type { AnswerRecord } from "@/functions/api-types";
import { formatAnswer, formatDateTime, formatDuration } from "@/functions/format";
import { type InputFilter, type RecordFilter, NO_FILTER, filterRecords, isFiltering } from "@/functions/record-filter";
import { formatUser } from "@/functions/user";
import { Card } from "../../1-Atoms/02-Card/Card";
import { IconButton } from "../../1-Atoms/04-IconButton/IconButton";
import { SelectField } from "../../1-Atoms/07-SelectField/SelectField";
import { DetectionModal } from "../22-DetectionModal/DetectionModal";
import styles from "./RecordHistory.module.css";

const INPUT_OPTIONS = [{ value: "all", label: "すべて" }, { value: "yes", label: "入力あり" }, { value: "no", label: "入力なし" }];

// 項目名を上に、プルダウンを下に置く
function Filter({ label, children }: { label: string; children: ReactNode }) {
  return <label className={styles.filter}><span className={styles.filterLabel}>{label}</span>{children}</label>;
}

// records は、新しい順に、全部渡す(一覧は、高さを超えたら、スクロールで見る)。total は、フォームの記録の総数
export function RecordHistory({ records, total }: { records: AnswerRecord[]; total: number }) {
  const [filter, setFilter] = useState<RecordFilter>(NO_FILTER);
  const [detailRecord, setDetailRecord] = useState<AnswerRecord | null>(null);          // 目のアイコンで開いた記録
  const users = [...new Map(records.map((record) => [record.user_id, formatUser(record.user_id, record.user_display_name)]))];
  const shown = filterRecords(records, filter);
  const filtering = isFiltering(filter);

  return (
    <Card>
      <h3 className={styles.title}>
        これまでの記録
        <span className={styles.count}> {filtering ? `${total}件中 ${shown.length}件が該当` : `${total}件`}</span>
      </h3>
      {records.length > 0 && (
        <div className={styles.filters}>
          <Filter label="利用者">
            <SelectField value={filter.userId} onChange={(userId) => setFilter({ ...filter, userId })}
              options={[{ value: "", label: "全員" }, ...users.map(([userId, name]) => ({ value: userId, label: name }))]} />
          </Filter>
          <Filter label="疲労">
            <SelectField value={filter.fatigue} onChange={(fatigue) => setFilter({ ...filter, fatigue: fatigue as InputFilter })} options={INPUT_OPTIONS} />
          </Filter>
          <Filter label="ストレス">
            <SelectField value={filter.stress} onChange={(stress) => setFilter({ ...filter, stress: stress as InputFilter })} options={INPUT_OPTIONS} />
          </Filter>
        </div>
      )}
      {shown.length === 0 ? <p className={styles.empty}>{records.length === 0 ? "まだ記録がありません。" : "該当する記録がありません。"}</p> : (
        <ul className={styles.list}>
          {shown.map((record) => (
            <li key={record.id} className={styles.item}>
              <div className={styles.body}>
                <div className={styles.head}>{formatDateTime(record.started_at)}({formatDuration(record.duration_sec)})<span className={styles.user}> {formatUser(record.user_id, record.user_display_name)}</span></div>
                <div className={styles.values}>{record.values.map(formatAnswer).join(" / ")}</div>
              </div>
              <IconButton icon="eye" label="打鍵の検出数を見る" onClick={() => setDetailRecord(record)} />
            </li>
          ))}
        </ul>
      )}
      {detailRecord && <DetectionModal record={detailRecord} onClose={() => setDetailRecord(null)} />}
    </Card>
  );
}
