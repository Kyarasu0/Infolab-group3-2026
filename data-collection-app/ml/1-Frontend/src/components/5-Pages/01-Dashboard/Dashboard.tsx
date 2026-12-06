// 画面全体(1枚の縦スクロール): ヘッダー → 選択バー(固定) → 実行状況 → シナリオ一覧 → 入力・過程・出力 → モデルの構成
//   → 調整用の値と評価(実験) → 結果(指標・学習曲線・散布図・誤差の分布) → 実験の記録 → データの概要
// どの ML(個人用 / 全体用)を見るかは、起動したサーバーで決まる(ML_ROLE。全体用のときだけ、3つのモードのパネルが出る)
import { useMemo } from "react";

import modes from "@shared/concept/modes.json";
import { setApiTarget, type MlTarget } from "@/functions/api-client";
import { bind } from "@/functions/cx";
import layout from "@/styles/layout.module.css";
import { Panel } from "../../1-Atoms/03-Panel/Panel";
import { LineChart } from "../../2-Molecules/02-LineChart/LineChart";
import { ArchitectureViewer } from "../../3-Organisms/02-ArchitectureViewer/ArchitectureViewer";
import { CompareChart } from "../../3-Organisms/07-CompareChart/CompareChart";
import { ExistingRecordNotice } from "../../3-Organisms/05-ExistingRecordNotice/ExistingRecordNotice";
import { ExperimentForm } from "../../3-Organisms/03-ExperimentForm/ExperimentForm";
import { RecordHistory } from "../../3-Organisms/04-RecordHistory/RecordHistory";
import { GlobalModePanel } from "../../3-Organisms/14-GlobalModePanel/GlobalModePanel";
import { RunStatus } from "../../3-Organisms/06-RunStatus/RunStatus";
import { MetricsPanel } from "../../3-Organisms/13-MetricsPanel/MetricsPanel";
import { FlowDiagram } from "../../3-Organisms/15-FlowDiagram/FlowDiagram";
import { PipelineView } from "../../3-Organisms/12-PipelineView/PipelineView";
import { SelectionBar } from "../../3-Organisms/11-SelectionBar/SelectionBar";
import { DataSummary } from "../../3-Organisms/10-DataSummary/DataSummary";
import { ErrorDistributionPanel } from "../../3-Organisms/09-ErrorDistributionPanel/ErrorDistributionPanel";
import { ScatterPanel } from "../../3-Organisms/08-ScatterPanel/ScatterPanel";
import { ScenarioPanel } from "../../3-Organisms/01-ScenarioPanel/ScenarioPanel";
import { AppHeader } from "../../4-Templates/01-AppHeader/AppHeader";
import styles from "./Dashboard.module.css";
import { useDashboard } from "./useDashboard";
import { useExperiments } from "./useExperiments";
import { useGlobalModes } from "./useGlobalModes";
import { useScenarioParameters } from "./useScenarioParameters";
import { useVisuals } from "./useVisuals";

const cx = bind(layout, styles);

const TARGET: MlTarget = __DEFAULT_ML_TARGET__;

export function Dashboard() {
  setApiTarget(TARGET);   // 子が最初にAPIを呼ぶ前に、見る ML を決めておく
  return <DashboardBody target={TARGET} />;
}

function DashboardBody({ target }: { target: MlTarget }) {
  const dashboard = useDashboard();
  const scenarioParameters = useScenarioParameters(dashboard.selectedName);
  const scenarioNames = useMemo(() => dashboard.scenarios.map((scenario) => scenario.name), [dashboard.scenarios]);
  const experiments = useExperiments(scenarioNames, dashboard.job, dashboard.refreshJob, dashboard.setErrorMessage);
  const visuals = useVisuals(dashboard.selectedName, dashboard.scenarios, dashboard.job);
  const isTrainMode = dashboard.mode === "train";
  const globalModes = useGlobalModes({
    enabled: target === "global", mode: dashboard.mode, reload: dashboard.reloadScenarios, setMode: dashboard.setMode,
    startJob: dashboard.startJob, setErrorMessage: dashboard.setErrorMessage,
  });

  // 学習中は進捗の損失、そうでなければ選んだシナリオの学習曲線を見せる
  const isTraining = dashboard.job.state === "running";
  const lossValues = isTraining ? dashboard.job.autoencoder_loss : dashboard.result?.history.autoencoder_loss ?? [];
  const lossTitle = isTraining ? `学習中: ${dashboard.job.scenario}` : `学習曲線: ${dashboard.selectedName ?? "シナリオ未選択"}`;

  return (
    <>
      <AppHeader
        modeLabel={modes.find((mode) => mode.name === dashboard.mode)?.label ?? dashboard.mode}
        isTrainMode={isTrainMode}
        canSwitch={!dashboard.isBusy && target !== "global"}
        showSwitch={target !== "global"}
        onSwitch={() => dashboard.switchMode(isTrainMode ? "predict" : "train")}
      />
      <SelectionBar scenarios={dashboard.scenarios}
        selectedName={dashboard.selectedName} onSelect={dashboard.select} />
      <main className={cx("page", "stack")}>
        {dashboard.errorMessage && <p className={cx("error")}>{target === "global" ? "全体用ML" : "個人用ML"}: {dashboard.errorMessage}</p>}
        {target === "global" && (
          <GlobalModePanel globalMode={globalModes.globalMode} onModeChange={globalModes.switchGlobalMode}
            scenarios={dashboard.scenarios} selectedName={dashboard.selectedName} users={globalModes.users}
            userId={globalModes.userId} onUserChange={globalModes.selectUser} detection={globalModes.detection}
            onDetectionScenarioChange={globalModes.selectDetectionScenario} onLearn={globalModes.learn} isBusy={dashboard.isBusy} />
        )}
        <RunStatus job={dashboard.job} />
        <FlowDiagram architecture={dashboard.architecture} perModel={dashboard.result?.per_model} scenarioName={dashboard.selectedName} />
        <ScenarioPanel scenarios={dashboard.scenarios} mode={dashboard.mode} isBusy={dashboard.isBusy}
          selectedName={dashboard.selectedName} onSelect={dashboard.select} onTrain={dashboard.train} onCompare={dashboard.compare} />
        <PipelineView architecture={dashboard.architecture} parameters={scenarioParameters} descriptions={experiments.descriptions} />
        <ArchitectureViewer architecture={dashboard.architecture} />
        <ExperimentForm
          scenarioNames={scenarioNames} scenarioName={experiments.scenarioName} onScenarioChange={experiments.setScenarioName}
          plans={experiments.plans} planName={experiments.planName} onPlanChange={experiments.setPlanName}
          descriptions={experiments.descriptions} parameterTexts={experiments.parameterTexts}
          onParameterChange={experiments.changeParameter} note={experiments.note} onNoteChange={experiments.setNote}
          canRun={isTrainMode && !dashboard.isBusy && experiments.scenarioName !== ""} onRun={experiments.runExperiment} />
        {experiments.existingRecord && (
          <ExistingRecordNotice record={experiments.existingRecord} onShowRecord={experiments.showExistingRecord}
            onRerun={experiments.rerunExperiment} onClose={experiments.closeNotice} />
        )}
        <MetricsPanel scenarioName={dashboard.selectedName} metrics={dashboard.result?.metrics ?? null} />
        <div className={cx("grid2")}>
          <Panel>
            <LineChart title={lossTitle} xLabel="エポック " format={(value) => value.toFixed(4)}
              series={[{ name: "損失", color: "var(--chart-1)", values: lossValues }]} />
          </Panel>
          <CompareChart records={experiments.records} planName={experiments.planName} />
        </div>
        <div className={cx("grid2")}>
          <ScatterPanel scenarioName={dashboard.selectedName} scatter={visuals.scatter.data} message={visuals.scatter.message} />
          <ErrorDistributionPanel scenarioName={dashboard.selectedName} distribution={visuals.errorDistribution.data}
            message={visuals.errorDistribution.message} />
        </div>
        <RecordHistory records={experiments.records} selectedId={experiments.selectedRecordId}
          onSelect={experiments.setSelectedRecordId} detail={experiments.recordDetail} />
        <DataSummary summary={visuals.dataSummary.data} message={visuals.dataSummary.message} />
      </main>
    </>
  );
}
