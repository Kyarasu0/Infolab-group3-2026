// 選んだシナリオの全体図: モデルが動く順に左から右へ並べ、各モデルの入出力の次元・層の大きさ・単体の成功率を見せる
import type { Architecture, PerModelMetrics } from "@/functions/api-types";
import { Panel } from "../../1-Atoms/03-Panel/Panel";
import { LayerFunnel } from "../../2-Molecules/09-LayerFunnel/LayerFunnel";
import { MeterBar } from "../../2-Molecules/10-MeterBar/MeterBar";
import styles from "./FlowDiagram.module.css";

interface FlowDiagramProps {
  architecture: Architecture | null;
  perModel: PerModelMetrics | undefined;
  scenarioName: string | null;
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

export function FlowDiagram({ architecture, perModel, scenarioName }: FlowDiagramProps) {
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
    </Panel>
  );
}
