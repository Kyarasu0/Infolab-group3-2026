import { useCallback, useEffect, useState } from "react";

import { cancelSession, endSession, fetchActiveSession, startSession, submitAnswer } from "@/functions/api-client";
import type { AnswerValues, Session, SessionStatus } from "@/functions/api-types";

// いまの作業(計測中・入力待ち)。画面を開いたときに読み、操作のたびに、バックエンドの状態を読み直す
export function useSession(onError: (reason: unknown) => void) {
  const [session, setSession] = useState<Session | null>(null);
  const [loaded, setLoaded] = useState(false);

  const refresh = useCallback(async () => setSession(await fetchActiveSession()), []);

  useEffect(() => {
    refresh().catch(onError).finally(() => setLoaded(true));
  }, [refresh, onError]);

  return {
    session, loaded, refresh,
    start: async (formId: number, userId: string, beforeValues: AnswerValues, environmentId: number | null) => {
      await startSession(formId, userId, beforeValues, environmentId);
      await refresh();
    },
    // 作業終わり。終了後アンケートが無いフォームは、このまま done(記録した)になる。結果の status を返す
    end: async (sessionId: number): Promise<SessionStatus> => {
      const ended = await endSession(sessionId);
      await refresh();
      return ended.status;
    },
    cancel: async (sessionId: number) => { await cancelSession(sessionId); await refresh(); },
    submit: async (sessionId: number, values: AnswerValues) => { await submitAnswer(sessionId, values); await refresh(); },
  };
}
