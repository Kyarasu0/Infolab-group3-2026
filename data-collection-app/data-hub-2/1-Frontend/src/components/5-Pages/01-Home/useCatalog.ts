import { useCallback, useEffect, useState } from "react";

import { fetchFeatures, fetchForms, fetchUsers } from "@/functions/api-client";
import type { Feature, Form, User } from "@/functions/api-types";

// 特徴量・フォーム・利用者の一覧(最初に読み、保存・削除のあとに読み直す)
export function useCatalog(onError: (reason: unknown) => void) {
  const [features, setFeatures] = useState<Feature[]>([]);
  const [forms, setForms] = useState<Form[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [loaded, setLoaded] = useState(false);

  const reload = useCallback(async () => {
    const [nextFeatures, nextForms, nextUsers] = await Promise.all([fetchFeatures(), fetchForms(), fetchUsers()]);
    setFeatures(nextFeatures);
    setForms(nextForms);
    setUsers(nextUsers);
  }, []);

  useEffect(() => {
    reload().catch(onError).finally(() => setLoaded(true));
  }, [reload, onError]);

  return { features, forms, users, loaded, reload };
}
