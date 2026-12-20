"""計測の準備(ノイズ設定)の進み具合を、画面に伝える(data-hub/calibration.py と同じ読み取り方)

collect.py start は、計測を始める前に「静止5秒」と「普段どおりのタイピング30秒」で、ノイズ除去の基準を決める。
その合図(触れないで / 打ってください)は、collect のログにしか出ないので、ログを読み取って、今どの段階かを画面に返す。

段階(phase):
  none        計測を動かしていない(センサのない PC で試すときなど)
  preparing   計測を始めているところ(collect.py の起動待ち)
  quiet       MacBook とセンサに触れない(静止の計測)
  typing_soon まもなく30秒のタイピング(3秒前)
  typing      30秒、普段どおりに打つ
  analyzing   打ち終わり。基準を計算している
  ok          準備ができた(events: 基準に使った打鍵の数。環境の基準を使ったときは、events は無く、warning に、そのことを書く)
  low         打鍵が少なく、ノイズ除去の一部が使えない。やり直しをすすめる
  error       計測を始められなかった
状態は、作業(session)の番号ごとに、メモリに持つ(サーバーを止めると消える)。
"""
import threading
import time
from pathlib import Path
from typing import Optional

QUIET_SEC = 5          # collect.py の calib_sec
COUNTDOWN_SEC = 3      # 合図の前の 3… 2… 1…
TYPING_SEC = 30        # collect.py の calib_typing_sec
WATCH_LIMIT_SEC = 240  # これより長くログに変化がなければ、見張るのをやめる
FINAL = ("ok", "low", "error")

_lock = threading.Lock()
_status: dict = {}     # 作業の番号 -> {"phase", "since", "events", "warning", "detail"}


def _set(key: int, phase: str, **extra) -> None:
    with _lock:
        current = _status.get(key, {})
        if current.get("phase") == phase and not extra:
            return
        new = {"phase": phase, "since": time.time(), "events": current.get("events"),
               "warning": current.get("warning"), "detail": None}
        if phase == "preparing":                     # 始め直すときは、前の結果を消す
            new.update(events=None, warning=None)
        new.update(extra)
        _status[key] = new


def mark_preparing(key: int) -> None:
    """計測を始めると決めた時点で呼ぶ(前回の結果が、画面に残らないように)"""
    _set(key, "preparing")


def mark_error(key: int, detail: str) -> None:
    _set(key, "error", detail=detail)


def _number_before(line: str, word: str) -> Optional[int]:
    """「打鍵 51 回から…」「打鍵が 5 回しか…」の数を取り出す"""
    try:
        return int(line.split(word, 1)[1].split("回", 1)[0].strip())
    except (IndexError, ValueError):
        return None


def apply_line(key: int, line: str) -> Optional[str]:
    """ログの1行を読んで、段階を進める。見張りを終えてよい段階(ok・low・error)になったら、その段階を返す"""
    if "キャリブレーション" in line:
        _set(key, "quiet")
    elif "ノイズが大きめ" in line:
        _set(key, _status.get(key, {}).get("phase", "quiet"), warning="静止時の揺れが大きめでした。机が揺れていないか確かめてください")
    elif "環境の基準と違います" in line:               # 基準に近くなかった: 従来どおり、タイピングの準備をする(理由を、最後まで出す)
        reason = line.split("環境の基準と違います（", 1)[-1].split("）。今回", 1)[0].strip()
        _set(key, _status.get(key, {}).get("phase", "quiet"), warning=f"環境の基準と違ったため、30秒のタイピングで基準を取り直しました({reason})")
    elif "前の版の数え方" in line:                     # 基準が前の版(0.3)の数え方で作られていた: 使わずに、タイピングの準備をする
        _set(key, _status.get(key, {}).get("phase", "quiet"), warning="環境の基準が前の版の数え方で作られていたため、30秒のタイピングで基準を取り直しました")
    elif "閾値決めの計測です" in line:                 # 閾値決めの寿司打: タイピングの準備はしない
        _set(key, "ok", events=None, warning="閾値決めの計測です。寿司打を1ゲームして、作業終わりを押してください(30秒のタイピングは省きました)")
    elif "閾値を決めたときと違います" in line:         # 閾値を決めた環境で、静止の確認がずれていた(閾値は、そのまま使う)
        reason = line.split("閾値を決めたときと違います（", 1)[-1].split("）。センサ", 1)[0].strip()
        _set(key, _status.get(key, {}).get("phase", "quiet"), warning=f"閾値を決めたときと違いました({reason})。センサを貼り直した・机を替えたときは、閾値を決め直してください")
    elif "環境の閾値を使います" in line:               # 閾値を決めた環境: 30秒のタイピングを省いた
        before = _status.get(key, {}).get("warning")
        mg = line.split("、", 1)[-1].split("）", 1)[0].strip() if "mg" in line else ""
        _set(key, "ok", events=None, warning=" / ".join(w for w in (before, f"環境の閾値({mg})を使いました(30秒のタイピングは省きました)") if w))
    elif "環境の基準を使います" in line:               # 基準に近かった: 30秒のタイピングを省いた
        _set(key, "ok", events=None, warning="環境の基準を使いました(30秒のタイピングは省きました)")
    elif "続けて、ノイズ除去の基準" in line:
        _set(key, "typing_soon")
    elif "打ってください" in line and "▶" in line:
        _set(key, "typing")
    elif "終了。手を止めて" in line:
        _set(key, "analyzing")
    elif "回から基準を決定" in line:
        _set(key, "ok", events=_number_before(line, "打鍵"))
    elif "しか検出できなかった" in line:
        _set(key, "low", events=_number_before(line, "打鍵が"))
    elif "すでに計測中です" in line:                 # 前の計測が残っていて、準備をしなかった(準備の結果が古い)
        mark_error(key, "前の計測が止まりきっていませんでした。「準備をやり直す」を押してください")
    elif "センサが見つかりません" in line or "計測の起動に失敗" in line or "Traceback" in line:
        mark_error(key, line.strip())
    elif "計測を始めました" in line:
        if _status.get(key, {}).get("phase") not in FINAL:
            _set(key, "ok")
        return _status[key]["phase"]
    phase = _status.get(key, {}).get("phase")
    return phase if phase in FINAL else None


def _watch(key: int, log_path: Path, offset: int, process, on_done=None) -> None:
    """collect.py start のログを、書かれた分から読んで、段階を進める。準備が終わったら(ok・low・error)、on_done(段階)を1回呼ぶ"""
    buffer, last_change = "", time.time()
    done = []

    def finish(phase) -> bool:
        if phase and on_done is not None and not done:
            done.append(phase)
            try:
                on_done(phase)
            except Exception as error:                 # 後始末の失敗で、見張りを止めない
                print(f"[calibration] 準備の後始末に失敗しました: {error}", flush=True)
        return bool(phase)

    try:
        with open(log_path, encoding="utf-8", errors="replace") as log:
            log.seek(offset)
            while True:
                chunk = log.read()
                if chunk:
                    last_change = time.time()
                    buffer += chunk
                    *lines, buffer = buffer.split("\n")
                    for line in lines:
                        if finish(apply_line(key, line)):
                            return
                exited = process is not None and process.poll() is not None
                if exited and not chunk:
                    if buffer and finish(apply_line(key, buffer)):
                        return
                    if _status.get(key, {}).get("phase") not in FINAL:
                        mark_error(key, "計測のプログラムが途中で終わりました(collect のログを確認してください)")
                    finish(_status.get(key, {}).get("phase"))
                    return
                if time.time() - last_change > WATCH_LIMIT_SEC:
                    return
                time.sleep(0.3)
    except OSError as error:
        mark_error(key, f"計測のログを読めません: {error}")


def watch(key: int, log_path: Path, offset: int, process=None, on_done=None) -> None:
    """collect.py start を起動した直後に呼ぶ(裏で見張る)。準備が終わったら、on_done(段階)を呼ぶ"""
    threading.Thread(target=_watch, args=(key, Path(log_path), offset, process, on_done), daemon=True, name=f"calibration-{key}").start()


def forget(key: int) -> None:
    with _lock:
        _status.pop(key, None)


def status(key: int, enabled: bool = True) -> dict:
    """画面に返す準備の状態。計測を動かしていないとき(enabled=False)は、phase = none"""
    durations = {"quiet": QUIET_SEC, "countdown": COUNTDOWN_SEC, "typing": TYPING_SEC}
    current = _status.get(key)
    if not enabled or current is None:
        return {"phase": "none", "elapsed_sec": 0, "events": None, "warning": None, "detail": None, "durations": durations}
    return {"phase": current["phase"], "elapsed_sec": round(time.time() - current["since"], 1), "events": current["events"],
            "warning": current["warning"], "detail": current["detail"], "durations": durations}
