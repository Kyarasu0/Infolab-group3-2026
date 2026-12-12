// データと評価: 使うデータ・評価方法(k分割交差検証)・分割ごとの学習と評価の件数(評価の中の通常と異常も)
import type { DataCounts, ScenarioEvaluation } from "@/functions/api-types";
import { groupLabel } from "@/functions/group-style";
import { Panel } from "../../1-Atoms/03-Panel/Panel";
import styles from "./DataEvaluationPanel.module.css";

interface DataEvaluationPanelProps {
  scenarioName: string | null;
  evaluation: ScenarioEvaluation | null;
  message: string | null;   // 表示できない理由(シナリオ未選択など)
}

// 件数: 整数ならそのまま、平均で小数なら小数第1位まで
const count = (value: number) => (Number.isInteger(value) ? String(value) : value.toFixed(1));

// 「a : b」を、b を 1 にそろえて書く(b が 0 なら「-」)
const ratio = (a: number, b: number) => (b === 0 ? "-" : `${(a / b).toFixed(1)} : 1`);

const byState = (counts: DataCounts) => Object.entries(counts.by_state).map(([state, value]) => `${groupLabel(state)} ${count(value)}`).join(" / ");

export function DataEvaluationPanel({ scenarioName, evaluation, message }: DataEvaluationPanelProps) {
  if (!evaluation) {
    return <Panel><h2>データと評価</h2><p className={styles.muted}>{message ?? "シナリオを選ぶと、使うデータと評価方法を表示します"}</p></Panel>;
  }
  const { data, evaluation: plan, folds, summary } = evaluation;
  return (
    <Panel>
      <h2>データと評価: {scenarioName}</h2>

      <h3>使うデータ</h3>
      <ul className={styles.list}>
        <li>データセット: {data.dataset ?? "いつものデータベース(取り込み済みの窓)"}</li>
        <li>高いとみなす点: 疲労かストレスのスコアが {data.high_score} 以上</li>
        <li>特徴量: {data.feature_names.length}個({data.feature_names.join(", ")})</li>
        <li>答え(疲労・ストレスのスコア)をSVMの入力に{data.uses_answers ? "する" : "しない"}</li>
        {data.total && (
          <li>全体: {data.total.windows}窓(通常 {data.total.normal} / 異常 {data.total.abnormal}: {byState(data.total)})</li>
        )}
      </ul>

      <h3>評価方法</h3>
      <ul className={styles.list}>
        <li>k分割交差検証(k = {plan.k}、{plan.stratified ? "状態の比率をそろえて分ける" : "ランダムに分ける"}、乱数の種 {plan.seed})</li>
        <li>データを k 個に分け、1個を評価、残りを学習に使う。これを k 回、評価に使う1個を替えて繰り返す(評価計画: {plan.plan})</li>
        {plan.effective_k !== plan.k && <li>作業の数が少ないので、実際は k = {plan.effective_k} で分けます</li>}
      </ul>

      <h3>学習と評価の件数(窓)</h3>
      {folds.length === 0 ? (
        <p className={styles.muted}>{evaluation.message}</p>
      ) : (
        <>
          <table>
            <thead>
              <tr><th>分割</th><th>学習</th><th>評価</th><th>評価の通常</th><th>評価の異常</th><th>異常の内訳(評価)</th></tr>
            </thead>
            <tbody>
              {folds.map((fold) => (
                <tr key={fold.fold}>
                  <td>{fold.fold}</td><td>{fold.train.windows}</td><td>{fold.test.windows}</td>
                  <td>{fold.test.normal}</td><td>{fold.test.abnormal}</td><td>{byState(fold.test)}</td>
                </tr>
              ))}
              {summary && (
                <tr className={styles.average}>
                  <td>平均</td><td>{count(summary.train_windows)}</td><td>{count(summary.test_windows)}</td>
                  <td>{count(summary.test_normal)}</td><td>{count(summary.test_abnormal)}</td>
                  <td>{Object.entries(summary.test_by_state).map(([state, value]) => `${groupLabel(state)} ${count(value)}`).join(" / ")}</td>
                </tr>
              )}
            </tbody>
          </table>
          {summary && (
            <p className={styles.ratio}>
              学習 : 評価 = {ratio(summary.train_windows, summary.test_windows)} / 評価の中の 通常 : 異常 = {ratio(summary.test_normal, summary.test_abnormal)}
            </p>
          )}
        </>
      )}
    </Panel>
  );
}
