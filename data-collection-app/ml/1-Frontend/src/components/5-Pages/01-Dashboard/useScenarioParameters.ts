import { useEffect, useState } from "react";

import { fetchParameters } from "@/functions/api-client";
import type { ParameterSet } from "@/functions/api-types";

// 選んだシナリオで使われる全パラメータ(既定値 + シナリオの上書き)。取れなければ null
export function useScenarioParameters(scenarioName: string | null): ParameterSet | null {
  const [parameters, setParameters] = useState<ParameterSet | null>(null);
  useEffect(() => {
    setParameters(null);
    if (!scenarioName) return;
    fetchParameters(scenarioName).then(setParameters).catch(() => setParameters(null));
  }, [scenarioName]);
  return parameters;
}
