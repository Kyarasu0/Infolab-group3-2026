// スタート画面: フォームを1つ選び、開始前アンケートに答え、利用者と環境を選んで(初めての方は登録して)、スタートする
import type { Environment, Form, User } from "@/functions/api-types";
import { calibrationText } from "@/functions/environment";
import { answerProblems, type AnswerDraft } from "@/functions/answer-draft";
import { Banner } from "../../1-Atoms/06-Banner/Banner";
import { Button } from "../../1-Atoms/01-Button/Button";
import { Card } from "../../1-Atoms/02-Card/Card";
import { SelectField } from "../../1-Atoms/07-SelectField/SelectField";
import { FieldBlock } from "../../2-Molecules/05-FieldBlock/FieldBlock";
import { ScreenHeader } from "../../2-Molecules/01-ScreenHeader/ScreenHeader";
import { BeforeSurvey } from "../12-BeforeSurvey/BeforeSurvey";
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
  busy: boolean;
}

export function StartPanel({ forms, selectedId, onSelect, beforeDraft, onBeforeChange, environments, selectedEnvironmentId, onSelectEnvironment, users, selectedUserId, onSelectUser, onRegisterUser, onStart, busy }: StartPanelProps) {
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
        <FieldBlock label="環境" hint="環境を選ぶと、計測の準備(静止・タイピング)の結果が、その環境にたまります。基準ができた環境では、30秒のタイピングを省き、静止5秒の確認だけで始めます(ノイズ・傾きが基準と違うときは、今までどおり30秒打ちます)。環境は、登録モードで登録します。">
          <SelectField value={selectedEnvironmentId === null ? "" : String(selectedEnvironmentId)} onChange={(value) => onSelectEnvironment(value === "" ? null : Number(value))}
            options={[{ value: "", label: "選ばない" }, ...environments.filter((environment) => environment.active).map((environment) => ({
              value: String(environment.id), label: `${environment.name}(${calibrationText(environment)})`,
            }))]} />
        </FieldBlock>
        <UserRegistration noUsers={users.length === 0} onRegister={onRegisterUser} />
        {selected === null && <p className={styles.problem}>フォームを選んでください</p>}
        {selected && !userSelected && <p className={styles.problem}>利用者を選ぶと、スタートできます</p>}
        {selected && userSelected && unanswered.length > 0 && <p className={styles.problem}>開始前アンケートに、すべて答えると、スタートできます</p>}
        <Button variant="primary" block disabled={selected === null || !userSelected || unanswered.length > 0 || busy} onClick={onStart}>スタート</Button>
      </Card>
    </>
  );
}
