import { useCallback, useRef, useState } from "react";

// 画面の操作の結果: エラー(画面の上に出す)・知らせ(数秒で消える)・実行中の印
export function useActions() {
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toastTimer = useRef<ReturnType<typeof setTimeout>>(undefined);

  const fail = useCallback((reason: unknown) => setError(reason instanceof Error ? reason.message : String(reason)), []);
  const notify = useCallback((message: string) => {
    setToast(message);
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 4000);
  }, []);

  // 操作を実行する(実行中は busy。失敗したら、理由をエラーに出す)。成功したら true
  const guard = useCallback(async (action: () => Promise<void>): Promise<boolean> => {
    setBusy(true);
    setError(null);
    try {
      await action();
      return true;
    } catch (reason) {
      fail(reason);
      return false;
    } finally {
      setBusy(false);
    }
  }, [fail]);

  return { error, toast, busy, fail, notify, guard, clearError: () => setError(null) };
}

export type Actions = ReturnType<typeof useActions>;
