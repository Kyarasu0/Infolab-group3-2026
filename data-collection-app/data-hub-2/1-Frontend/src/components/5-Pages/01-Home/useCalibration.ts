import { useEffect, useState } from "react";

import { fetchCalibration, recalibrate } from "@/functions/api-client";
import type { Calibration, Session } from "@/functions/api-types";
import { isCalibrationSettled } from "@/functions/calibration-view";

// 計測の準備(ノイズ設定)の段階。計測中で、計測を動かしているときだけ、1秒ごとに読む(終わったら、読むのをやめる)
export function useCalibration(session: Session | null) {
  const [calibration, setCalibration] = useState<Calibration | null>(null);
  const [round, setRound] = useState(0);        // やり直したら増やして、読み始めに戻す
  const sessionId = session?.id ?? null;
  const active = session !== null && session.status === "measuring" && session.collect_enabled;

  useEffect(() => {
    if (!active || sessionId === null) {
      setCalibration(null);
      return;
    }
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      try {
        const next = await fetchCalibration(sessionId);
        if (stopped) return;
        setCalibration(next);
        if (isCalibrationSettled(next)) return;
      } catch {
        // 読めなかったときは、次の1秒でもう一度読む
      }
      if (!stopped) timer = setTimeout(tick, 1000);
    };
    tick();
    return () => { stopped = true; clearTimeout(timer); };
  }, [active, sessionId, round]);

  // 準備をやり直す(バックエンドが返した段階を、すぐ出して、読み始めに戻す)
  const restart = async () => {
    if (sessionId === null) return;
    setCalibration(await recalibrate(sessionId));
    setRound((current) => current + 1);
  };

  return { calibration, restart };
}
