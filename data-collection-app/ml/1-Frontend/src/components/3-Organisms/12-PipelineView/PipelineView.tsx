// 入力 → 過程 → 出力: シナリオのモデルを順に並べ、各モデルに入るもの・計算(数式とパラメータ)・出るものを見せる
import type { Architecture, ParameterDescriptions, ParameterSet, PipelineStage } from "@/functions/api-types";
import { chainOf } from "@/functions/model-chain";
import { formulasOf } from "@/functions/model-formulas";
import { Panel } from "../../1-Atoms/03-Panel/Panel";
import { FunctionChain } from "../../2-Molecules/11-FunctionChain/FunctionChain";
import { Button } from "../../1-Atoms/01-Button/Button";
import { ParameterField } from "../../2-Molecules/04-ParameterField/ParameterField";
import { Formula } from "../../2-Molecules/08-Formula/Formula";
import styles from "./PipelineView.module.css";

interface PipelineViewProps {
  architecture: Architecture | null;
  parameters: ParameterSet | null;       // 学習に使った値(関数の図に使う)
  descriptions: ParameterDescriptions | null;
  texts: Record<string, Record<string, string>>;   // 画面で直している値
  originalTexts: Record<string, Record<string, string>>;
  onChange: (model: string, key: string, text: string) => void;
  onReset: () => void;
  onLearn: () => void;
  changed: boolean;
  error: string | null;
  canLearn: boolean;
}

const INPUT_LABELS: Record<string, string> = {
  raw: "元の特徴量", latent: "圧縮後(latent)", decoded: "復元後(decoded)", residual: "残差(元 − 復元)", latent_and_residual: "圧縮後 + 残差",
};

// 入力の特徴量の次元数(答えの列があれば、後ろに足されている)
function inputDimension(input: string, architecture: Architecture): number {
  const answerColumns = architecture.input_dim - (architecture.feature_dim ?? architecture.input_dim);
  const autoencoder = architecture.autoencoder;
  if (input === "raw" || !autoencoder) return architecture.input_dim;
  const base = { latent: autoencoder.latent_dim, decoded: autoencoder.input_dim, residual: autoencoder.input_dim,
    latent_and_residual: autoencoder.latent_dim + autoencoder.input_dim }[input] ?? architecture.input_dim;
  return base + answerColumns;
}

// そのモデルから出るもの(次のモデルへ渡すもの・最終の判定)
function outputsOf(stage: PipelineStage, architecture: Architecture): string[] {
  const autoencoder = architecture.autoencoder;
  if (stage.model === "autoencoder" && autoencoder) {
    return [`圧縮後 latent(${autoencoder.latent_dim}次元)`, `復元後 decoded(${autoencoder.input_dim}次元)`,
      `残差 residual(${autoencoder.input_dim}次元)`, "乖離のスコア(再構成誤差)"];
  }
  if (stage.model === "dagmm" && architecture.dagmm) {
    return [`乖離のスコア(エネルギー。閾値 ${architecture.dagmm.anomaly_threshold.toFixed(2)})`,
      `ガウス分布 ${architecture.dagmm.n_components}個の重み(${architecture.dagmm.component_weights.map((w) => w.toFixed(2)).join(", ")})`];
  }
  if (stage.model === "svm" && architecture.svm) {
    return ["状態(normal / stress / fatigue など)", `サポートベクター ${architecture.svm.total_support_vectors}個(${
      Object.entries(architecture.svm.support_vectors_per_class).map(([label, count]) => `${label}: ${count}`).join(", ")})`];
  }
  if (stage.model === "clustering") {
    return Object.entries(architecture.clustering).map(([label, info]) => `${label} のサブタイプ(${info.cluster_count}種類)`);
  }
  return [];
}

function StageCard({ stage, index, ...context }: PipelineViewProps & { stage: PipelineStage; index: number; architecture: Architecture }) {
  const { architecture, parameters, descriptions } = context;
  const input = stage.input ?? "raw";
  const modelParameters = Object.entries(context.texts[stage.model] ?? {});
  return (
    <article className={styles.stage}>
      <h3 className={styles.stageTitle}>{index + 1}. {descriptions?.[stage.model]?.model.label ?? stage.model}</h3>
      <dl className={styles.io}>
        <dt>入力</dt>
        <dd>{["autoencoder", "dagmm"].includes(stage.model) ? `通常の特徴量(${architecture.autoencoder?.input_dim ?? architecture.dagmm?.input_dim ?? architecture.input_dim}次元)`
          : `${INPUT_LABELS[input] ?? input}(${inputDimension(input, architecture)}次元)`}</dd>
        {stage.io && (
          <>
            <dt>答え</dt>
            <dd>{stage.io.labels ? `${stage.io.labels.join("・")}(教師あり)` : "なし(教師なし)"}</dd>
          </>
        )}
        <dt>出力</dt>
        <dd>
          <ul>{outputsOf(stage, architecture).map((text) => <li key={text}>{text}</li>)}</ul>
          {stage.io && stage.io.outputs.length > 0 && <p className={styles.muted}>次のモデルへ渡す名前: {stage.io.outputs.join(", ")}</p>}
        </dd>
      </dl>
      <h4 className={styles.sub}>調整用の値(直接直せます。直した欄は色が変わります)</h4>
      <div className={styles.params}>
        {modelParameters.map(([name, text]) => (
          <div key={name} className={text !== context.originalTexts[stage.model]?.[name] ? styles.edited : undefined}>
            <ParameterField name={name} label={descriptions?.[stage.model]?.parameters[name]?.label ?? name}
              description={descriptions?.[stage.model]?.parameters[name]?.description} text={text}
              onChange={(next) => context.onChange(stage.model, name, next)} />
          </div>
        ))}
      </div>
      <h4 className={styles.sub}>過程(通る関数。マウスを乗せると説明)</h4>
      <FunctionChain steps={chainOf(stage.model, architecture, parameters)} />
      <details className={styles.details}>
        <summary>数式で見る</summary>
        <div className={styles.formulas}>
          {formulasOf(stage.model, parameters).map((formula) => <Formula key={formula.title} {...formula} />)}
        </div>
      </details>
    </article>
  );
}

export function PipelineView(props: PipelineViewProps) {
  const { architecture } = props;
  if (!architecture) {
    return <Panel><h2>入力・過程・出力</h2><p className={styles.muted}>学習済みのシナリオを選ぶと、モデルごとの入力・計算・出力を表示します</p></Panel>;
  }
  return (
    <Panel>
      <h2>入力・過程・出力({architecture.scenario})</h2>
      <p className={styles.muted}>モデルは、上から順に動きます。前のモデルの出力が、次のモデルの入力になります。</p>
      <div className={styles.actions}>
        <Button disabled={!props.canLearn || props.error !== null} onClick={props.onLearn}>
          {props.changed ? "直した値で学習する" : "この値で学習し直す"}
        </Button>
        {props.changed && <Button onClick={props.onReset}>直した値を戻す</Button>}
        {props.error && <span className={styles.errorText}>{props.error}</span>}
        <span className={styles.muted}>学習すると、このシナリオの学習済みモデルと、上の成功率が置き換わります(.md の値は変わりません)</span>
      </div>
      <div className={styles.flow}>
        {architecture.pipeline.map((stage, index) => (
          <StageCard key={`${stage.model}-${index}`} stage={stage} index={index} {...props} architecture={architecture} />
        ))}
      </div>
    </Panel>
  );
}
