// 経過時間のタイマー: 開始の時刻から、1秒ごとに数える
import { useEffect, useState } from "react";

import { formatClock, parseTime } from "@/functions/format";
import styles from "./Timer.module.css";

export function Timer({ startedAt }: { startedAt: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return <div className={styles.timer} aria-label="経過時間">{formatClock((now - parseTime(startedAt)) / 1000)}</div>;
}
