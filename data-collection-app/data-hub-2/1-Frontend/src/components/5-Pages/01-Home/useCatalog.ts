import { useCallback, useEffect, useState } from "react";

import { fetchEnvironments, fetchFeatures, fetchForms, fetchUsers } from "@/functions/api-client";
import type { Environment, Feature, Form, User } from "@/functions/api-types";

// 特徴量・フォーム・利用者・環境の一覧(最初に読み、保存・削除のあとに読み直す)
export function useCatalog(onError: (reason: unknown) => void) {
  const [features, setFeatures] = useState<Feature[]>([]);
  const [forms, setForms] = useState<Form[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [environments, setEnvironments] = useState<Environment[]>([]);
  const [loaded, setLoaded] = useState(false);

  const reload = useCallback(async () => {
    const [nextFeatures, nextForms, nextUsers, nextEnvironments] = await Promise.all([fetchFeatures(), fetchForms(), fetchUsers(), fetchEnvironments()]);
    setFeatures(nextFeatures);
    setForms(nextForms);
    setUsers(nextUsers);
    setEnvironments(nextEnvironments);
  }, []);

  useEffect(() => {
    reload().catch(onError).finally(() => setLoaded(true));
  }, [reload, onError]);

  return { features, forms, users, environments, loaded, reload };
}
