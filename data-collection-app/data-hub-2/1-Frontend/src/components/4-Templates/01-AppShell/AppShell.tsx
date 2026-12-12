// 画面の枠: 見出し・モードの切り替え・エラーと知らせ・中身(スマホ幅)
import type { ReactNode } from "react";

import { Banner } from "../../1-Atoms/06-Banner/Banner";
import { Button } from "../../1-Atoms/01-Button/Button";
import { ModeBar, type Mode } from "../../2-Molecules/06-ModeBar/ModeBar";
import { Toast } from "../../2-Molecules/08-Toast/Toast";
import styles from "./AppShell.module.css";

interface AppShellProps {
  mode: Mode;
  onModeChange: (mode: Mode) => void;
  inputBusy: boolean;
  error: string | null;
  onDismissError: () => void;
  toast: string | null;
  children: ReactNode;
}

export function AppShell({ mode, onModeChange, inputBusy, error, onDismissError, toast, children }: AppShellProps) {
  return (
    <main className={styles.main}>
      <h1 className={styles.title}>作業の記録</h1>
      <ModeBar mode={mode} onChange={onModeChange} inputBusy={inputBusy} />
      {error && (
        <Banner tone="warn">
          <div>{error}</div>
          <Button variant="text" onClick={onDismissError}>閉じる</Button>
        </Banner>
      )}
      <Toast message={toast} />
      {children}
    </main>
  );
}
