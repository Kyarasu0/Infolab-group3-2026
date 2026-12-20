// スタート画面: フォームを1つ選び、開始前アンケートに答え、利用者と環境を選んで(初めての方は登録して)、スタートする
import type { Environment, Form, User } from "@/functions/api-types";
import { answerProblems, type AnswerDraft } from "@/functions/answer-draft";
import { TUNING_GAMES } from "@/functions/environment";
import { Banner } from "../../1-Atoms/06-Banner/Banner";
import { Button } from "../../1-Atoms/01-Button/Button";
import { Card } from "../../1-Atoms/02-Card/Card";
import { FieldBlock } from "../../2-Molecules/05-FieldBlock/FieldBlock";
import { ScreenHeader } from "../../2-Molecules/01-ScreenHeader/ScreenHeader";
import { BeforeSurvey } from "../12-BeforeSurvey/BeforeSurvey";
import { EnvironmentPicker } from "../21-EnvironmentPicker/EnvironmentPicker";
import { UserPicker } from "../13-UserPicker/UserPicker";
import { UserRegistration } from "../14-UserRegistration/UserRegistration";
import styles from "./StartPanel.module.css";

interface StartPanelProps {
  forms: Form[];
  selectedId: number | null;
  onSelect: (formId: number) => void;
  beforeDraft: AnswerDraft;
  onBeforeChange: (featureId: number, value: number | string) => void;
  environments: Environment[];
  selectedEnvironmentId: number | null;
  onSelectEnvironment: (environmentId: number | null) => void;
  users: User[];
  selectedUserId: string | null;
  onSelectUser: (userId: string) => void;
  onRegisterUser: (userId: string, displayName: string) => Promise<void>;
  onStart: () => void;
  onStartTuning: (environmentId: number) => void;      // 閾値決めの寿司打を始める(閾値がまだ決まっていない環境)
  busy: boolean;
}

export function StartPanel({ forms, selectedId, onSelect, beforeDraft, onBeforeChange, environments, selectedEnvironmentId, onSelectEnvironment, users, selectedUserId, onSelectUser, onRegisterUser, onStart, onStartTuning, busy }: StartPanelProps) {
  if (forms.length === 0) {
    return (
      <>
        <ScreenHeader title="スタート" />
        <Banner>フォーム作成モードで、フォームを作ってください。</Banner>
      </>
    );
  }
  const selected = forms.find((form) => form.id === selectedId) ?? null;
  const userSelected = users.some((user) => user.active && user.user_id === selectedUserId);
  const unanswered = selected ? answerProblems(selected.before_features, beforeDraft) : [];
  const environment = environments.find((entry) => entry.id === selectedEnvironmentId) ?? null;
  const needsTuning = environment !== null && environment.threshold === null;          // 閾値がまだ決まっていない環境: 先に閾値決め
  return (
    <>
      <ScreenHeader title="スタート" />
      <Card>
        <FieldBlock label="フォームを選ぶ">
          <ul className={styles.list}>
            {forms.map((form) => (
              <li key={form.id}>
                <button type="button" aria-pressed={form.id === selectedId} className={form.id === selectedId ? styles.on : styles.item} onClick={() => onSelect(form.id)}>
                  <span className={styles.name}>{form.name}</span>
                  <span className={styles.sub}>開始前 {form.before_features.length}項目 / 終了後 {form.after_features.length}項目</span>
                </button>
              </li>
            ))}
          </ul>
        </FieldBlock>
        {selected && (
          <>
            <p className={styles.info}>
              保存先: ml/data/{selected.data_folder}。終了後アンケートは、{selected.after_features.length > 0
                ? `作業終わりのあとに答えます(${selected.after_features.length}項目)。` : "ありません(作業終わりで、すぐ記録されます)。"}
            </p>
            <BeforeSurvey features={selected.before_features} draft={beforeDraft} onChange={onBeforeChange} />
          </>
        )}
        <FieldBlock label="利用者" hint="計測データは、この利用者のIDのフォルダに残ります">
          <UserPicker users={users} selectedId={selectedUserId} onSelect={onSelectUser} />
        </FieldBlock>
        <UserRegistration noUsers={users.length === 0} onRegister={onRegisterUser} />
        <FieldBlock label="環境" hint="閾値を決めた環境を選ぶと、準備は静止5秒だけです(30秒のタイピングはしません)。環境は、登録モードで登録します">
          <EnvironmentPicker environments={environments} selectedId={selectedEnvironmentId} onSelect={onSelectEnvironment} />
        </FieldBlock>
        {needsTuning ? (
          <div className={styles.tuning}>
            <p className={styles.tuningTitle}>この環境は、閾値がまだ決まっていません</p>
            <p className={styles.info}>
              閾値決めの寿司打を{TUNING_GAMES}回すると、自動で閾値が決まります(いま {Math.min(environment.tuning_games, TUNING_GAMES)}/{TUNING_GAMES}回)。
              1回ごとに、静止5秒のあと寿司打を1ゲームして、作業終わりのあと、寿司打に出た「正しく打ったキーの数」と「ミスタイプ数」を入力します。
              研究用のデータとは別に保存します(フォーム・利用者は選ばなくてよい)。
            </p>
            <Button variant="primary" block disabled={busy} onClick={() => onStartTuning(environment.id)}>
              閾値決めの寿司打を始める({Math.min(environment.tuning_games + 1, TUNING_GAMES)}/{TUNING_GAMES}回目)
            </Button>
          </div>
        ) : (
          <>
            {selected === null && <p className={styles.problem}>フォームを選んでください</p>}
            {selected && !userSelected && <p className={styles.problem}>利用者を選ぶと、スタートできます</p>}
            {selected && userSelected && unanswered.length > 0 && <p className={styles.problem}>開始前アンケートに、すべて答えると、スタートできます</p>}
            <Button variant="primary" block disabled={selected === null || !userSelected || unanswered.length > 0 || busy} onClick={onStart}>スタート</Button>
          </>
        )}
      </Card>
    </>
  );
}
