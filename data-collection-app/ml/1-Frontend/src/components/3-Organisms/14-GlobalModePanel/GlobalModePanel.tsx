// 全体用MLの3つのモード(検知・全体学習・個人学習)を切り替える
import type { DetectionInfo, ScenarioSummary } from "@/functions/api-types";
import type { GlobalMode } from "../../5-Pages/01-Dashboard/useGlobalModes";
import { Button } from "../../1-Atoms/01-Button/Button";
import { Panel } from "../../1-Atoms/03-Panel/Panel";
import { StatusBadge } from "../../1-Atoms/02-StatusBadge/StatusBadge";
import styles from "./GlobalModePanel.module.css";

interface GlobalModePanelProps {
  globalMode: GlobalMode;
  onModeChange: (mode: GlobalMode) => void;
  scenarios: ScenarioSummary[];
  selectedName: string | null;
  users: string[];
  userId: string | null;
  onUserChange: (userId: string) => void;
  detection: DetectionInfo | null;
  onDetectionScenarioChange: (scenario: string) => void;
  onLearn: (scenario: string) => void;
  isBusy: boolean;
}

const MODES: { name: GlobalMode; label: string; description: string }[] = [
  { name: "detect", label: "検知", description: "指定した1つのシナリオで、届いたデータから検知する。結果は通知用バックエンドへ返す" },
  { name: "global-train", label: "全体学習", description: "シナリオを選び、全員のdataをまとめて学習する(ユーザーは指定しない)" },
  { name: "personal-train", label: "個人学習", description: "シナリオとユーザーを選び、ラズパイでやる学習を、サーバーでも試す(検知用のモデルは置き換えない)" },
];

export function GlobalModePanel(props: GlobalModePanelProps) {
  const { globalMode, scenarios, selectedName, users, userId, detection, isBusy } = props;
  const current = MODES.find((mode) => mode.name === globalMode)!;
  return (
    <Panel>
      <h2>全体用MLのモード</h2>
      <div className={styles.modes} role="group" aria-label="全体用MLのモード">
        {MODES.map((mode) => (
          <Button key={mode.name} primary={mode.name === globalMode} aria-pressed={mode.name === globalMode}
            disabled={isBusy} onClick={() => props.onModeChange(mode.name)}>{mode.label}</Button>
        ))}
      </div>
      <p className={styles.description}>{current.description}</p>

      {globalMode === "detect" && (
        <div className={styles.row}>
          <label className={styles.field}>
            <span>検知に使うシナリオ</span>
            <select value={detection?.scenario ?? ""} onChange={(event) => props.onDetectionScenarioChange(event.target.value)}>
              {scenarios.map((scenario) => <option key={scenario.name} value={scenario.name}>{scenario.name}</option>)}
            </select>
          </label>
          {detection && <StatusBadge text={detection.trained ? "学習済み" : "未学習(先に全体学習が必要)"} tone={detection.trained ? "success" : "danger"} />}
        </div>
      )}

      {globalMode !== "detect" && (
        <div className={styles.row}>
          {globalMode === "personal-train" && (
            <label className={styles.field}>
              <span>ユーザー</span>
              <select value={userId ?? ""} onChange={(event) => props.onUserChange(event.target.value)} disabled={isBusy}>
                {users.map((user) => <option key={user} value={user}>{user}</option>)}
              </select>
            </label>
          )}
          <Button primary disabled={isBusy || selectedName === null} onClick={() => selectedName && props.onLearn(selectedName)}>
            {selectedName ?? "シナリオ"} を、dataから学習する
          </Button>
        </div>
      )}
    </Panel>
  );
}
