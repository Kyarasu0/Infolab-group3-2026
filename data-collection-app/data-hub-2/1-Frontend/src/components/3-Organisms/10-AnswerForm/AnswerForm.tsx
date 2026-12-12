// 終了後アンケートの入力画面(作業終わりのあと): after_features を順に答えて、記録する
import { useState } from "react";

import type { AnswerValues, Session } from "@/functions/api-types";
import { answerProblems, draftToAnswerValues, type AnswerDraft } from "@/functions/answer-draft";
import { formatDuration, parseTime } from "@/functions/format";
import { formatUser } from "@/functions/user";
import { Banner } from "../../1-Atoms/06-Banner/Banner";
import { Button } from "../../1-Atoms/01-Button/Button";
import { Card } from "../../1-Atoms/02-Card/Card";
import { ConfirmButton } from "../../2-Molecules/09-ConfirmButton/ConfirmButton";
import { ScreenHeader } from "../../2-Molecules/01-ScreenHeader/ScreenHeader";
import { AnswerField } from "../09-AnswerField/AnswerField";
import styles from "./AnswerForm.module.css";

interface AnswerFormProps {
  session: Session;
  busy: boolean;
  onSubmit: (values: AnswerValues) => void;
  onCancel: () => void;
}

export function AnswerForm({ session, busy, onSubmit, onCancel }: AnswerFormProps) {
  const [draft, setDraft] = useState<AnswerDraft>({});
  const problems = answerProblems(session.after_features, draft);
  const seconds = session.ended_at ? (parseTime(session.ended_at) - parseTime(session.started_at)) / 1000 : null;

  return (
    <>
      <ScreenHeader title={`終了後アンケート: ${session.form_name}`} />
      <Banner>{formatUser(session.user_id, session.user_display_name)}さん、作業おつかれさまでした{seconds !== null ? `(${formatDuration(seconds)})` : ""}。終了後アンケートに答えてください。</Banner>
      <Card>
        {session.after_features.map((feature) => (
          <AnswerField key={feature.id} feature={feature} value={draft[feature.id]} onChange={(value) => setDraft({ ...draft, [feature.id]: value })} />
        ))}
        {problems.length > 0 && <p className={styles.problem}>{problems.join(" / ")}</p>}
        <Button variant="primary" block disabled={problems.length > 0 || busy} onClick={() => onSubmit(draftToAnswerValues(session.after_features, draft))}>記録する</Button>
      </Card>
      <ConfirmButton label="記録せずにやめる" confirmLabel="本当にやめる" disabled={busy} message="この作業は記録されません。" onConfirm={onCancel} />
    </>
  );
}
