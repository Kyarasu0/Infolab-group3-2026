// 選んだシナリオの全体図: モデルが動く順に左から右へ並べ、各モデルの入出力の次元・層の大きさ・単体の成功率を見せる
import type { Architecture, DataCounts, PerModelMetrics, ScenarioResult } from "@/functions/api-types";
import { Panel } from "../../1-Atoms/03-Panel/Panel";
import { LayerFunnel } from "../../2-Molecules/09-LayerFunnel/LayerFunnel";
import { MeterBar } from "../../2-Molecules/10-MeterBar/MeterBar";
import styles from "./FlowDiagram.module.css";

interface FlowDiagramProps {
  architecture: Architecture | null;
  perModel: PerModelMetrics | undefined;
  data: ScenarioResult["data"];
  scenarioName: string | null;
}

// 入力の窓が、どう選ばれるか(01_selection_layer.py の決まり)
const WINDOW_RULES = [
  "窓は5分。作業の開始・休憩・終了のアンケートの答えで区切った「連続作業」ごとに、窓を振り分ける",
  "休憩前・終了前の窓だけを外す、という決まりは無い。外すのは、打鍵が少ない窓(min_events 未満)と、回復した作業(高→低)",
  "低→低: 全部「通常」(AE・DAGMM の学習用)",
  "低→高: 最初の8割を「通常」、残りの2割(休憩前・終了前に当たる窓)を「異常」。異常の名前は、終了時の状態",
  "高→高: 全部「異常」",
  "「高い」は、疲労かストレスが 4 以上。値は process_settings.json で変えられます",
];

function Counts({ data }: { data: NonNullable<ScenarioResult["data"]> }) {
  const row = (label: string, counts: DataCounts) => (
    <tr key={label}><th>{label}</th><td>{counts.windows}</td><td>{counts.normal}</td><td>{counts.abnormal}</td>
      <td>{Object.entries(counts.by_state).map(([state, n]) => `${state} ${n}`).join(", ") || "-"}</td></tr>
  );
  return (
    <table className={styles.counts}>
      <thead><tr><th /><th>窓</th><th>通常</th><th>異常</th><th>異常の内訳</th></tr></thead>
      <tbody>{row("全体", data.total)}{row("学習用", data.train)}{row("評価用", data.test)}</tbody>
    </table>
  );
}

const NO_RESULT = "成功率: 学習し直すと表示されます";

function Arrow({ text }: { text: string }) {
  return <div className={styles.arrow}><span>{text}</span><b>→</b></div>;
}

function DetectorCard({ architecture, perModel, model }: { architecture: Architecture; perModel: PerModelMetrics | undefined; model: "autoencoder" | "dagmm" }) {
  const info = model === "autoencoder" ? architecture.autoencoder : architecture.dagmm;
  const m = perModel?.detector;
  return (
    <article className={styles.card}>
      <h3>{model === "autoencoder" ? "オートエンコーダー" : "DAGMM"}</h3>
      <p className={styles.role}>通常から外れているかを見る(教師なし)</p>
      {info && <>
        <p className={styles.dims}>{info.input_dim}次元 → <strong>{info.latent_dim}次元に圧縮</strong>{model === "dagmm" && architecture.dagmm ? ` (+3 = ${architecture.dagmm.gmm_input_dim}次元で混合ガウス ${architecture.dagmm.n_components}個)` : ""}</p>
        <LayerFunnel sizes={info.layer_sizes} decoder />
        <p className={styles.small}>{info.total_parameters.toLocaleString()} パラメータ</p>
      </>}
      <div className={styles.metrics}>
        <h4>単体の成功率</h4>
        {m ? <>
          <MeterBar label="正解率(通常/乖離の当たり)" value={m.accuracy} hint={`通常 ${m.n_normal}窓 + 乖離 ${m.n_abnormal}窓のうち、判定が合った割合`} />
          <MeterBar label="平均の正解率(balanced)" value={m.balanced_accuracy} hint="通常と乖離を、同じ重みにした正解率。偏りに強い" />
          <MeterBar label="見分ける力(ROC-AUC)" value={m.roc_auc} hint="1に近いほど、通常と乖離を分けられる" />
          <MeterBar label="乖離を見つけた割合" value={m.detection_rate} hint={`乖離 ${m.n_abnormal}窓のうち`} />
          <MeterBar label="通常を乖離と誤った割合" value={m.false_alarm_rate} lowIsGood hint={`通常 ${m.n_normal}窓のうち。低いほど良い`} />
        </> : <p className={styles.small}>{NO_RESULT}</p>}
      </div>
    </article>
  );
}

function SvmCard({ architecture, perModel }: { architecture: Architecture; perModel: PerModelMetrics | undefined }) {
  const svm = architecture.svm;
  const m = perModel?.svm;
  return (
    <article className={styles.card}>
      <h3>SVM</h3>
      <p className={styles.role}>乖離した窓が、どの状態か分ける(教師あり)</p>
      {svm && <>
        <div className={styles.chips}>
          {Object.entries(svm.support_vectors_per_class).map(([label, count]) => (
            <span key={label} className={styles.chip}>{label}<b>{count}</b></span>
          ))}
        </div>
        <p className={styles.small}>サポートベクター 計{svm.total_support_vectors}個(クラスごとの数)</p>
      </>}
      <div className={styles.metrics}>
        <h4>単体の成功率</h4>
        {m ? <>
          <MeterBar label="正解率" value={m.accuracy} hint={`乖離 ${m.n}窓での、状態の当たり率`} />
          <MeterBar label="macro F1" value={m.macro_f1} hint="クラスごとの当たり方の平均" />
        </> : <p className={styles.small}>{NO_RESULT}</p>}
      </div>
    </article>
  );
}

function ClusteringCard({ architecture, perModel }: { architecture: Architecture; perModel: PerModelMetrics | undefined }) {
  const per = perModel?.clustering?.per_state;
  return (
    <article className={styles.card}>
      <h3>クラスタリング</h3>
      <p className={styles.role}>状態の中で、サブタイプに分ける(教師なし)</p>
      <div className={styles.chips}>
        {Object.entries(architecture.clustering).map(([label, info]) => (
          <span key={label} className={styles.chip}>{label}<b>{info.cluster_count}種類</b></span>
        ))}
      </div>
      <div className={styles.metrics}>
        <h4>単体の成功率</h4>
        {per ? Object.entries(per).map(([label, v]) => (
          <MeterBar key={label} label={`${label} のまとまり(silhouette)`} value={v.silhouette == null ? null : (v.silhouette + 1) / 2}
            text={v.silhouette == null ? "-(窓が少ない)" : v.silhouette.toFixed(2)} hint={`${v.windows}窓 → ${v.clusters}群。-1〜1で、高いほど群が離れている`} />
        )) : <p className={styles.small}>{NO_RESULT}</p>}
      </div>
    </article>
  );
}

export function FlowDiagram({ architecture, perModel, data, scenarioName }: FlowDiagramProps) {
  if (!architecture) {
    return <Panel><h2>モデルの流れ</h2><p className={styles.small}>学習済みのシナリオを選ぶと、モデルが動く順の図を表示します</p></Panel>;
  }
  return (
    <Panel>
      <h2>モデルの流れ({scenarioName ?? architecture.scenario})</h2>
      <div className={styles.flow}>
        <article className={`${styles.card} ${styles.dataCard}`}>
          <h3>データ</h3>
          <p className={styles.dims}><strong>{architecture.feature_dim ?? architecture.input_dim}次元</strong>の特徴量</p>
          <p className={styles.small}>窓ごとの特徴量{architecture.input_dim !== (architecture.feature_dim ?? architecture.input_dim) ? ` + 答え${architecture.input_dim - (architecture.feature_dim ?? architecture.input_dim)}列` : ""}</p>
          {data && <p className={styles.small}>全体 {data.total.windows}窓(通常 {data.total.normal} / 異常 {data.total.abnormal})</p>}
        </article>
        {architecture.pipeline.map((stage, index) => (
          <div key={`${stage.model}-${index}`} className={styles.item}>
            <Arrow text={stage.input && stage.input !== "raw" ? stage.input : index === 0 ? "特徴量" : "判定"} />
            {stage.model === "autoencoder" && <DetectorCard architecture={architecture} perModel={perModel} model="autoencoder" />}
            {stage.model === "dagmm" && <DetectorCard architecture={architecture} perModel={perModel} model="dagmm" />}
            {stage.model === "svm" && <SvmCard architecture={architecture} perModel={perModel} />}
            {stage.model === "clustering" && <ClusteringCard architecture={architecture} perModel={perModel} />}
          </div>
        ))}
        <div className={styles.item}>
          <Arrow text="結果" />
          <article className={`${styles.card} ${styles.dataCard}`}>
            <h3>出力</h3>
            <p className={styles.small}>状態(normal / stress / fatigue)とサブタイプの番号</p>
          </article>
        </div>
      </div>
      <h3 className={styles.sectionTitle}>データの件数</h3>
      {data ? <Counts data={data} /> : <p className={styles.small}>{NO_RESULT.replace("成功率", "件数")}</p>}
      <details className={styles.rules}>
        <summary>入力の窓は、どう選ばれる?</summary>
        <ul>{WINDOW_RULES.map((rule) => <li key={rule}>{rule}</li>)}</ul>
      </details>
    </Panel>
  );
}
