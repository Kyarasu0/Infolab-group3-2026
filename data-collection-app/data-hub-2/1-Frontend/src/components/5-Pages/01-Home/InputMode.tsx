// 入力モード: スタート(開始前アンケート) → 計測中(準備の合図・作業終わり) → 終了後アンケート → 記録
import { useEffect, useState } from "react";

import { draftToAnswerValues, type AnswerDraft } from "@/functions/answer-draft";
import { applyThreshold, createUser, fetchEnvironmentTuning, searchThreshold, startTuningSession } from "@/functions/api-client";
import type { Environment, Form, User } from "@/functions/api-types";
import { loadSelectedEnvironmentId, saveSelectedEnvironmentId, TUNING_GAMES } from "@/functions/environment";
import { Banner } from "../../1-Atoms/06-Banner/Banner";
import { loadSelectedUserId, saveSelectedUserId } from "@/functions/user";
import { AnswerForm } from "../../3-Organisms/10-AnswerForm/AnswerForm";
import { MeasuringPanel } from "../../3-Organisms/08-MeasuringPanel/MeasuringPanel";
import { RecordHistory } from "../../3-Organisms/06-RecordHistory/RecordHistory";
import { StartPanel } from "../../3-Organisms/05-StartPanel/StartPanel";
import type { Actions } from "./useActions";
import type { useSession } from "./useSession";
import { useCalibration } from "./useCalibration";
import { useRecords } from "./useRecords";

interface InputModeProps {
  forms: Form[];
  users: User[];
  environments: Environment[];
  sessionState: ReturnType<typeof useSession>;
  reloadCatalog: () => Promise<void>;
  actions: Actions;
}

export function InputMode({ forms, users, environments, sessionState, reloadCatalog, actions }: InputModeProps) {
  const { session } = sessionState;
  const { guard, notify, busy, fail } = actions;
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [beforeDraft, setBeforeDraft] = useState<AnswerDraft>({});       // 開始前アンケートの答え(フォームを替えたら、空にする)
  const [selectedUserId, setSelectedUserId] = useState<string | null>(loadSelectedUserId);   // 前回選んだ利用者
  const [selectedEnvironmentId, setSelectedEnvironmentId] = useState<number | null>(loadSelectedEnvironmentId);   // 前回選んだ環境(選ばないなら null)
  const [recordsVersion, setRecordsVersion] = useState(0);
  const [deciding, setDeciding] = useState(false);       // 閾値決めの寿司打が3回たまり、閾値を探している(1分ほど)
  const { calibration, restart } = useCalibration(session);
  const records = useRecords(session === null ? selectedId : null, recordsVersion, fail);

  // 選んでいたフォームが消えたら、選びを外す。選んでいた利用者が、いなくなった(参加を終えた)ときも、外す
  useEffect(() => {
    if (selectedId !== null && !forms.some((form) => form.id === selectedId)) setSelectedId(null);
  }, [forms, selectedId]);
  useEffect(() => {
    if (selectedUserId !== null && !users.some((user) => user.active && user.user_id === selectedUserId)) setSelectedUserId(null);
  }, [users, selectedUserId]);

  useEffect(() => {      // 選んでいた環境が、使っていない設定になった(または無くなった)ときも、外す
    if (selectedEnvironmentId !== null && !environments.some((environment) => environment.active && environment.id === selectedEnvironmentId)) setSelectedEnvironmentId(null);
  }, [environments, selectedEnvironmentId]);

  const selectEnvironment = (environmentId: number | null) => {
    setSelectedEnvironmentId(environmentId);
    saveSelectedEnvironmentId(environmentId);
  };
  const selectUser = (userId: string) => {
    setSelectedUserId(userId);
    saveSelectedUserId(userId);
  };
  // 初めての方の登録(失敗したら、例外のまま、登録の欄に理由を出す)。登録したら、その人を選ぶ
  const registerUser = async (userId: string, displayName: string) => {
    const user = await createUser({ user_id: userId, display_name: displayName });
    await reloadCatalog();
    selectUser(user.user_id);
  };

  const selectForm = (formId: number) => {
    setSelectedId(formId);
    setBeforeDraft({});
  };
  const finished = async () => {
    await reloadCatalog();                       // フォームの記録の件数が増える
    setRecordsVersion((version) => version + 1);
    notify("記録しました");
  };
  const start = () => {
    const form = forms.find((entry) => entry.id === selectedId);
    return form && selectedUserId !== null && guard(async () => {
      await sessionState.start(form.id, selectedUserId, draftToAnswerValues(form.before_features, beforeDraft), selectedEnvironmentId);
      setBeforeDraft({});
    });
  };
  // 閾値決めの寿司打を始める(フォーム・利用者は要らない)
  const startTuning = (environmentId: number) => guard(async () => {
    await startTuningSession(environmentId);
    await sessionState.refresh();
  });
  // 閾値決めの寿司打の記録のあと: まだ閾値が無く、TUNING_GAMES 回たまったら、閾値を探して、そのまま使う
  const decideThresholdIfReady = async (environmentId: number) => {
    const tuning = await fetchEnvironmentTuning(environmentId);
    if (tuning.applied !== null || tuning.games.length < TUNING_GAMES) {
      notify(`閾値決めの寿司打を記録しました(${Math.min(tuning.games.length, TUNING_GAMES)}/${TUNING_GAMES}回)`);
      return;
    }
    setDeciding(true);
    try {
      const found = await searchThreshold(environmentId);
      await applyThreshold(environmentId, found.id);
      await reloadCatalog();
      const ratios = found.games.map((game) => Math.round(game.ratio * 100));
      notify(`閾値を ${found.threshold_mg.toFixed(2)} mg に決めました(各回 ${Math.min(...ratios)}〜${Math.max(...ratios)}%)。この環境で、スタートできます`
        + (found.within ? "" : "。±10% に入らない回があったので、登録モードの環境から、寿司打を足して決め直せます"));
    } finally {
      setDeciding(false);
    }
  };
  const cancel = (sessionId: number) => guard(async () => {
    await sessionState.cancel(sessionId);
    notify("作業を中止しました");
  });

  if (session?.status === "measuring") {
    return (
      <MeasuringPanel session={session} calibration={calibration} busy={busy} onCancel={() => cancel(session.id)}
        onEnd={() => guard(async () => {
          // 終了後アンケートが無いフォームは、ここで記録まで終わる(入力画面を通らない)
          if (await sessionState.end(session.id) === "done") await finished();
        })} onRecalibrate={() => guard(restart)} />
    );
  }
  if (session?.status === "answering") {
    return (
      <AnswerForm key={session.id} session={session} busy={busy} onCancel={() => cancel(session.id)}
        onSubmit={(values) => guard(async () => {
          await sessionState.submit(session.id, values);
          if (session.tuning && session.environment_id !== null) {
            await reloadCatalog();
            await decideThresholdIfReady(session.environment_id);
          } else {
            await finished();
          }
        })} />
    );
  }
  return (
    <>
      {deciding && <Banner>閾値決めの寿司打が{TUNING_GAMES}回たまったので、閾値を計算しています(1分ほど)。この画面のまま、お待ちください。</Banner>}
      <StartPanel forms={forms} selectedId={selectedId} onSelect={selectForm} users={users} selectedUserId={selectedUserId}
        environments={environments} selectedEnvironmentId={selectedEnvironmentId} onSelectEnvironment={selectEnvironment}
        onSelectUser={selectUser} onRegisterUser={registerUser} beforeDraft={beforeDraft} onBeforeChange={(featureId, value) => setBeforeDraft((current) => ({ ...current, [featureId]: value }))}
        onStart={start} onStartTuning={startTuning} busy={busy || deciding} />
      {selectedId !== null && <RecordHistory records={records} total={forms.find((form) => form.id === selectedId)?.record_count ?? records.length} />}
    </>
  );
}
