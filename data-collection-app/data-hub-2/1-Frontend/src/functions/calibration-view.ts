// 計測の準備(ノイズ設定)の段階から、画面に出す合図を決める(data-hub/app.html の renderCalib と同じ文言・段階)
import type { Calibration } from "@/functions/api-types";

export interface CalibrationView {
  title: string;
  count: string;            // 大きな数(カウントダウン)。無ければ空
  message: string;
  mode: "" | "go" | "warn"; // go: 打つ合図(色を反転)、warn: 注意
  retry: boolean;           // 「準備をやり直す」を出すか
}

// 準備の途中か(終わっていないか)
export const isCalibrating = (calibration: Calibration | null): boolean =>
  calibration !== null && ["preparing", "quiet", "typing_soon", "typing", "analyzing"].includes(calibration.phase);

// 読み続ける必要が無くなったか(none・low・error、または ok から10秒たった)
export const isCalibrationSettled = (calibration: Calibration): boolean =>
  ["none", "low", "error"].includes(calibration.phase) || (calibration.phase === "ok" && calibration.elapsed_sec > 10);

export function describeCalibration(calibration: Calibration): CalibrationView | null {
  const durations = calibration.durations ?? { quiet: 5, countdown: 3, typing: 30 };
  const left = (seconds: number) => Math.max(0, Math.ceil(seconds - (calibration.elapsed_sec || 0)));
  const view = (title: string, message: string, extra: Partial<CalibrationView> = {}): CalibrationView =>
    ({ title, count: "", message, mode: "", retry: false, ...extra });

  switch (calibration.phase) {
    case "preparing":
      return view("計測の準備中", "MacBook とセンサに触れずに、そのまま待ってください");
    case "quiet":
      return view("触れないでください", "MacBook とセンサから手を離して待ってください(静かな状態を測っています)",
        { count: String(Math.max(1, left(durations.countdown + durations.quiet))) });
    case "typing_soon":
      return view("まもなくタイピング", "テキストエディットなどをクリックして、文字を打てるようにしてください",
        { count: String(Math.max(1, left(durations.countdown))) });
    case "typing":
      if (left(durations.typing) > 0) {
        return view("打ってください", "普段どおりの速さで、文章を打ち続けてください(日本語でも英語でもよい)",
          { mode: "go", count: `${left(durations.typing)}秒` });
      }
      return view("手を止めてください", "基準を計算しています…");
    case "analyzing":
      return view("手を止めてください", "基準を計算しています…");
    case "ok": {
      if (calibration.elapsed_sec > 10) return null;
      const events = calibration.events ? `(基準の打鍵 ${calibration.events} 回)` : "";
      return view("準備ができました", `普段どおり作業してください${events}${calibration.warning ? `。${calibration.warning}` : ""}`);
    }
    case "low":
      return view("もう一度、準備をしてください",
        `30秒の間の打鍵が ${calibration.events ?? "?"} 回と少なく、ノイズ除去の一部が使えません。「準備をやり直す」を押し、合図のあと30秒しっかり打ってください`,
        { mode: "warn", retry: true });
    case "error":
      return view("計測を始められませんでした",
        `${calibration.detail ?? ""}　「準備をやり直す」を押してください。何度も出るときは、センサの配線を確かめてください`,
        { mode: "warn", retry: true });
    default:
      return null;
  }
}
