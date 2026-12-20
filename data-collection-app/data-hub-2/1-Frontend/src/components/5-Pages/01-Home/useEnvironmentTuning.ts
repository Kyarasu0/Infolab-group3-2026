import { useCallback, useEffect, useState } from "react";

import { fetchEnvironmentTuning } from "@/functions/api-client";
import type { EnvironmentTuning } from "@/functions/api-types";

// 環境の閾値の状態(閾値決めの寿司打の記録・使っている閾値・直近に探した結果)。環境を開いたときに読む。environmentId が null(新規)なら null
export function useEnvironmentTuning(environmentId: number | null, onError: (reason: unknown) => void) {
  const [tuning, setTuning] = useState<EnvironmentTuning | null>(null);

  const reload = useCallback(async () => {
    if (environmentId === null) { setTuning(null); return; }
    setTuning(await fetchEnvironmentTuning(environmentId));
  }, [environmentId]);

  useEffect(() => {
    setTuning(null);
    reload().catch(onError);
  }, [reload, onError]);

  return { tuning, reload };
}
