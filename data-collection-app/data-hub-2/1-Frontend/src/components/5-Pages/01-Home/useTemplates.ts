import { useCallback, useState } from "react";

import { fetchFormTemplates } from "@/functions/api-client";
import type { FormTemplate } from "@/functions/api-types";

// 共有されているフォーム(forms/*.json)の一覧。画面を開いたとき・取り込んだあと・書き出したあとに、読み直す
export function useTemplates() {
  const [templates, setTemplates] = useState<FormTemplate[]>([]);
  const reload = useCallback(async () => setTemplates(await fetchFormTemplates()), []);
  return { templates, reload };
}
