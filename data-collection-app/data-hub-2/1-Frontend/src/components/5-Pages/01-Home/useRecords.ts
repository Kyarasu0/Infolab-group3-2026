import { useEffect, useState } from "react";

import { fetchAnswers } from "@/functions/api-client";
import type { AnswerRecord } from "@/functions/api-types";

// 選んだフォームの、これまでの記録(新しい順に、最大100件。絞り込みは画面で行う)。version が変わったら、読み直す
export function useRecords(formId: number | null, version: number, onError: (reason: unknown) => void) {
  const [records, setRecords] = useState<AnswerRecord[]>([]);

  useEffect(() => {
    setRecords([]);
    if (formId === null) return;
    fetchAnswers(formId, 100).then(setRecords).catch(onError);
  }, [formId, version, onError]);

  return records;
}
