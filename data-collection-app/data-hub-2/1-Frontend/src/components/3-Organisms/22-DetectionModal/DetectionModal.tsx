// 記録の打鍵の検出数のモーダル: 答え(寿司打など)の打鍵数と、計測が検出した打鍵数(残した分・弾いた分も入れた分)を並べ、差を出す
import { useEffect, useState } from "react";

import { fetchDetection } from "@/functions/api-client";
import type { AnswerRecord, Detection } from "@/functions/api-types";
import { formatDateTime } from "@/functions/format";
import { formatUser } from "@/functions/user";
import { IconButton } from "../../1-Atoms/04-IconButton/IconButton";
import styles from "./DetectionModal.module.css";

// 弾いた理由の、画面に出す言葉(collect-2 の removed_by)
const REASON_LABELS: Record<string, string> = {
  loud: "周りの揺れで上げた閾値に届かない(loud)",
  frequency: "周波数の重心が範囲外(frequency)",
  release: "キーを離したときの振動(release)",
  amplitude: "大きさの上限を超えた(amplitude)",
};

// 答えとの差を「+12(+3%)」の形に
function formatDiff(count: number, answer: number): string {
  const diff = count - answer;
  const percent = answer === 0 ? "" : `(${diff >= 0 ? "+" : ""}${Math.round((diff / answer) * 100)}%)`;
  return `${diff >= 0 ? "+" : ""}${diff}${percent}`;
}

// 正答率 = 残した分 ÷ 答えの打鍵数(%)。答えが0回のときは出せない。1打ごとの正誤ではなく、数の比
const formatRate = (kept: number, answer: number): string => `${Math.round((kept / answer) * 100)}%`;

function CountRow({ label, count, answer, note }: { label: string; count: number; answer: number | null; note?: string }) {
  return (
    <tr>
      <th scope="row" className={styles.label}>{label}{note && <span className={styles.note}>{note}</span>}</th>
      <td className={styles.count}>{count}回</td>
      <td className={styles.diff}>{answer === null ? "" : formatDiff(count, answer)}</td>
    </tr>
  );
}

export function DetectionModal({ record, onClose }: { record: AnswerRecord; onClose: () => void }) {
  const [detection, setDetection] = useState<Detection | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchDetection(record.id).then(setDetection).catch((reason: unknown) => setError(reason instanceof Error ? reason.message : String(reason)));
  }, [record.id]);

  const answer = detection?.answer.total ?? null;
  const sensor = detection?.sensor;
  return (
    <div className={styles.backdrop} onClick={onClose}>
      <div className={styles.dialog} role="dialog" aria-modal="true" aria-label="打鍵の検出数" onClick={(event) => event.stopPropagation()}>
        <div className={styles.header}>
          <h3 className={styles.title}>打鍵の検出数</h3>
          <IconButton icon="close" label="閉じる" onClick={onClose} />
        </div>
        <p className={styles.sub}>{formatDateTime(record.started_at)} {formatUser(record.user_id, record.user_display_name)}</p>
        {answer !== null && answer > 0 && sensor?.available && (
          <div className={styles.rate}>
            <span className={styles.rateValue}>{formatRate(sensor.kept ?? 0, answer)}</span>
            <span className={styles.rateLabel}>正答率(残した分 {sensor.kept}回 ÷ 答え {answer}回。1打ごとの正誤ではなく、数の比)</span>
          </div>
        )}
        {error && <p className={styles.warn}>{error}</p>}
        {!detection && !error && <p className={styles.sub}>読み込み中…</p>}
        {detection && (
          <>
            <table className={styles.table}>
              <tbody>
                {answer === null
                  ? <tr><th scope="row" className={styles.label}>答え</th><td colSpan={2} className={styles.sub}>単位が「回」の数値の答えがありません</td></tr>
                  : <tr className={styles.answerRow}><th scope="row" className={styles.label}>答え(寿司打など)<span className={styles.note}>
                    {detection.answer.items.map((item) => `${item.name.replace(/\(終了後\)$/, "")} ${item.value}`).join(" + ")}</span></th><td className={styles.count}>{answer}回</td><td /></tr>}
                {sensor?.available
                  ? <>
                    <CountRow label="計測(残した分)" note="打鍵として採用した数" count={sensor.kept ?? 0} answer={answer} />
                    <CountRow label="計測(弾いた分も入れた)" note="検出した振動の総数" count={sensor.total ?? 0} answer={answer} />
                  </>
                  : <tr><th scope="row" className={styles.label}>計測</th><td colSpan={2} className={styles.sub}>この記録の計測のデータが見つかりません</td></tr>}
              </tbody>
            </table>
            {sensor?.available && (
              <>
                <h4 className={styles.subtitle}>弾いた {sensor.removed}回の理由(1つの振動が複数に当てはまることがある)</h4>
                <ul className={styles.reasons}>
                  {Object.entries(sensor.removed_by).map(([reason, count]) => <li key={reason}>{REASON_LABELS[reason] ?? reason}: {count}回</li>)}
                </ul>
              </>
            )}
          </>
        )}
      </div>
    </div>
  );
}
