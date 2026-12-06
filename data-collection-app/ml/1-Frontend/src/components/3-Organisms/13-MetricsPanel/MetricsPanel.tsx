// 結果: 評価の指標(適合率・再現率・F1 など)と、その求め方
import metricDefinitions from "@shared/concept/metrics.json";
import type { Metrics } from "@/functions/api-types";
import { formatValue } from "@/functions/format-metrics";
import { Panel } from "../../1-Atoms/03-Panel/Panel";
import { Formula } from "../../2-Molecules/08-Formula/Formula";
import styles from "./MetricsPanel.module.css";

const METRIC_FORMULAS = [
  { title: "適合率(状態ごとに求めて平均)", latex: String.raw`\mathrm{Precision} = \frac{TP}{TP+FP}` },
  { title: "再現率(状態ごとに求めて平均)", latex: String.raw`\mathrm{Recall} = \frac{TP}{TP+FN}` },
  { title: "F1(適合率と再現率の調和平均)", latex: String.raw`F_{1} = \frac{2\,\mathrm{Precision}\cdot\mathrm{Recall}}{\mathrm{Precision}+\mathrm{Recall}}` },
];

interface MetricsPanelProps { scenarioName: string | null; metrics: Metrics | null }

export function MetricsPanel({ scenarioName, metrics }: MetricsPanelProps) {
  return (
    <Panel>
      <h2>結果{scenarioName ? `(${scenarioName})` : ""}</h2>
      <p className={styles.muted}>評価の方法: データの7割で学習し、残りの3割(学習に使っていないデータ)で評価した値です。「normal」と判定されたものは、不正解として数えます。</p>
      {metrics ? (
        <div className={styles.cards}>
          {metricDefinitions.map((definition) => (
            <div key={definition.name} className={styles.card}>
              <span className={styles.metricLabel}>{definition.label}</span>
              <strong className={styles.metricValue}>{formatValue(metrics[definition.name as keyof Metrics])}</strong>
            </div>
          ))}
        </div>
      ) : <p className={styles.muted}>学習済みのシナリオを選ぶと、指標を表示します</p>}
      <div className={styles.formulas}>
        {METRIC_FORMULAS.map((formula) => <Formula key={formula.title} {...formula} />)}
      </div>
    </Panel>
  );
}
