// 環境の「閾値(寿司打で決める)」: 閾値決めの寿司打を始める → 閾値を探す → 使う
// 閾値決めの寿司打は、研究用のデータとは別に保存する。探した閾値を使うと、この環境の計測は、静止5秒だけで始まり、その閾値で数える
import type { EnvironmentThreshold, EnvironmentTuning as Tuning } from "@/functions/api-types";
import { TUNING_GAMES } from "@/functions/environment";
import { formatDateTime } from "@/functions/format";
import { Button } from "../../1-Atoms/01-Button/Button";
import { Card } from "../../1-Atoms/02-Card/Card";
import styles from "./EnvironmentTuning.module.css";

interface EnvironmentTuningProps {
  tuning: Tuning | null;
  busy: boolean;
  searching: boolean;                      // 閾値を探している最中(1分ほどかかる)
  onStartGame: () => void;
  onSearch: () => void;
  onApply: (thresholdId: number) => void;
}

const percent = (ratio: number) => `${Math.round(ratio * 100)}%`;

function ThresholdResult({ threshold }: { threshold: EnvironmentThreshold }) {
  return (
    <>
      <p className={styles.values}>
        閾値 <b>{threshold.threshold_mg.toFixed(2)} mg</b>(閾値決めの寿司打 {threshold.based_on}回から。{formatDateTime(threshold.created_at)})
      </p>
      <ul className={styles.games}>
        {threshold.games.map((game) => (
          <li key={game.id} className={Math.abs(game.ratio - 1) <= threshold.tolerance ? styles.ok : styles.ng}>
            答え {game.answer}回 → 数えた {game.counted}回({percent(game.ratio)})
          </li>
        ))}
      </ul>
      <p className={threshold.within ? styles.ok : styles.ng}>
        {threshold.within
          ? `全部の回が、答えの ±${Math.round(threshold.tolerance * 100)}% に入りました`
          : `±${Math.round(threshold.tolerance * 100)}% に入らない回があります。閾値決めの寿司打を足してから、探し直すとよくなることがあります`}
      </p>
    </>
  );
}

export function EnvironmentTuning({ tuning, busy, searching, onStartGame, onSearch, onApply }: EnvironmentTuningProps) {
  if (tuning === null) return null;
  const { games, games_max, applied, latest } = tuning;
  const candidate = latest && (!applied || latest.id !== applied.id) ? latest : null;
  return (
    <Card>
      <h3 className={styles.title}>閾値(寿司打で決める)</h3>
      {applied ? (
        <>
          <p className={styles.state}>この閾値を使っています。この環境を選んだ計測は、静止5秒だけで始まります(30秒のタイピングはしません)。</p>
          <ThresholdResult threshold={applied} />
        </>
      ) : (
        <p className={styles.state}>まだ決めていません。閾値決めの寿司打を{TUNING_GAMES}回すると、自動で決まります(いま {Math.min(games.length, TUNING_GAMES)}/{TUNING_GAMES}回)。入力モードで、この環境を選ぶと始められます。</p>
      )}
      <ol className={styles.steps}>
        <li>「閾値決めの寿司打を始める」を押すと、入力の画面に移ります。静止5秒のあと、寿司打を1ゲームします。</li>
        <li>終わったら「作業終わり」を押し、寿司打に出た「正しく打ったキーの数」と「ミスタイプ数」を入力します。</li>
        <li>{TUNING_GAMES}回たまると、自動で閾値を決めます。決め直すときは、寿司打を足してから「閾値を決める」を押します(直近{games_max}回の生データを数え直して、答えに一番合う閾値を探します。1分ほど)。</li>
      </ol>
      <div className={styles.buttons}>
        <Button disabled={busy} onClick={onStartGame}>閾値決めの寿司打を始める</Button>
        <Button variant="primary" disabled={busy || games.length === 0} onClick={onSearch}>
          {searching ? "数え直しています(1分ほど)…" : `閾値を決める(直近${Math.min(games.length, games_max)}回)`}
        </Button>
      </div>
      {candidate && (
        <div className={styles.candidate}>
          <h4 className={styles.subtitle}>探した結果</h4>
          <ThresholdResult threshold={candidate} />
          <Button variant="primary" block disabled={busy} onClick={() => onApply(candidate.id)}>この閾値を使う</Button>
        </div>
      )}
      <h4 className={styles.subtitle}>閾値決めの寿司打の記録</h4>
      {games.length === 0 ? <p className={styles.empty}>まだありません。</p> : (
        <ul className={styles.list}>
          {games.map((game, index) => (
            <li key={game.session_id} className={styles.item}>
              {formatDateTime(game.started_at)} 答え {game.answer}回{index < games_max ? "" : "(古いので使わない)"}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
