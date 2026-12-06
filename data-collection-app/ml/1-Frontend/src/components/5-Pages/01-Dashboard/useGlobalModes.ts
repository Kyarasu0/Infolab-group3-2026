// 全体用MLの3つのモード(検知・全体学習・個人学習)の状態。サーバーの mode(train / predict)と学習の対象(scope)から決める
import { useCallback, useEffect, useState } from "react";

import { changeDetection, changeMode, changeScope, fetchDetection, fetchScope, startLearning } from "@/functions/api-client";
import type { DetectionInfo, Mode } from "@/functions/api-types";

export type GlobalMode = "detect" | "global-train" | "personal-train";

interface Options {
  enabled: boolean;                       // 全体用MLを見ているときだけ動く
  mode: Mode;
  reload: () => Promise<unknown>;         // 対象を変えたら、シナリオの一覧を読み直す
  setMode: (mode: Mode) => void;
  startJob: (start: () => Promise<unknown>) => Promise<unknown>;
  setErrorMessage: (message: string | null) => void;
}

export function useGlobalModes({ enabled, mode, reload, setMode, startJob, setErrorMessage }: Options) {
  const [userId, setUserId] = useState<string | null>(null);
  const [users, setUsers] = useState<string[]>([]);
  const [detection, setDetection] = useState<DetectionInfo | null>(null);
  const [wantsPersonal, setWantsPersonal] = useState(false);

  const attempt = useCallback(async (action: () => Promise<unknown>) => {
    try {
      setErrorMessage(null);
      await action();
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : String(error));
    }
  }, [setErrorMessage]);

  const refresh = useCallback(() => attempt(async () => {
    const scope = await fetchScope();
    setUserId(scope.user_id);
    setUsers(scope.users);
    setWantsPersonal(scope.user_id !== null);
    setDetection(await fetchDetection());
  }), [attempt]);
  useEffect(() => { if (enabled) refresh(); }, [enabled, refresh]);

  const globalMode: GlobalMode = mode === "predict" ? "detect" : wantsPersonal ? "personal-train" : "global-train";

  const switchGlobalMode = (next: GlobalMode) => attempt(async () => {
    if (next === "detect") {
      setMode((await changeMode("predict")).mode);
      setDetection(await fetchDetection());
      return;
    }
    setMode((await changeMode("train")).mode);
    const target = next === "global-train" ? null : userId ?? users[0] ?? null;
    if (next === "personal-train" && target === null) throw new Error("個人学習できる利用者が、まだ data にいません");
    await changeScope(target);
    setUserId(target);
    setWantsPersonal(next === "personal-train");
    await reload();
  });

  const selectUser = (next: string) => attempt(async () => {
    await changeScope(next);
    setUserId(next);
    await reload();
  });

  const selectDetectionScenario = (scenario: string) => attempt(async () => {
    await changeDetection(scenario);
    setDetection(await fetchDetection());
  });

  const learn = (scenario: string) => startJob(() => startLearning(scenario));

  return { globalMode, userId, users, detection, switchGlobalMode, selectUser, selectDetectionScenario, learn, refresh };
}
