// モードの切り替え: 「入力」「フォーム作成」「登録」(作業中は、入力に印を出す)
import styles from "./ModeBar.module.css";

export type Mode = "input" | "build" | "register";

interface ModeBarProps {
  mode: Mode;
  onChange: (mode: Mode) => void;
  inputBusy: boolean;      // 作業の途中か
}

export function ModeBar({ mode, onChange, inputBusy }: ModeBarProps) {
  const items: { name: Mode; label: string }[] = [
    { name: "input", label: inputBusy ? "入力(作業中)" : "入力" },
    { name: "build", label: "フォーム作成" },
    { name: "register", label: "登録" },
  ];
  return (
    <nav className={styles.bar} aria-label="モード">
      {items.map((item) => (
        <button key={item.name} type="button" aria-current={mode === item.name} className={mode === item.name ? styles.on : ""} onClick={() => onChange(item.name)}>
          {item.label}
        </button>
      ))}
    </nav>
  );
}
