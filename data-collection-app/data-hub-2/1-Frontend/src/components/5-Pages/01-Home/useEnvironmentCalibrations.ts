import { useEffect, useState } from "react";

import { fetchEnvironmentCalibrations } from "@/functions/api-client";
import type { EnvironmentCalibrationRecord } from "@/functions/api-types";

// 環境の、準備の記録(新しい順)。環境を開いたときに読む。environmentId が null(新規)なら、空
export function useEnvironmentCalibrations(environmentId: number | null, onError: (reason: unknown) => void) {
  const [records, setRecords] = useState<EnvironmentCalibrationRecord[]>([]);

  useEffect(() => {
    setRecords([]);
    if (environmentId === null) return;
    fetchEnvironmentCalibrations(environmentId).then(setRecords).catch(onError);
  }, [environmentId, onError]);

  return records;
}
