"""
計測の準備（キャリブレーション）の進み具合を、アンケートの画面に伝える

collect.py start は、計測を始める前に「静止5秒」と「普段どおりのタイピング30秒」で、ノイズ除去の基準を決める。
その合図（触れないで／打ってください）は collect のログ（collect/start_by_Kyarasu.log）にしか出ないので、
参加者は、いつ打てばよいか分からない。そこで、ログを読み取って、今どの段階かを画面に返す。

  GET  /api/v1/users/{user_id}/calibration      今の段階（画面が1秒ごとに読む）
  POST /api/v1/sessions/{session_id}/recalibrate 準備をやり直す（打鍵が少なくて、基準が決められなかったとき）

段階（phase）:
  none        計測を自動で動かしていない（センサのない PC で試すときなど）
  preparing   計測を始めているところ（collect.py の起動待ち）
  quiet       MacBook とセンサに触れない（静止の計測）
  typing_soon まもなく30秒のタイピング（3秒前）
  typing      30秒、普段どおりに打つ
  analyzing   打ち終わり。基準を計算している
  ok          準備ができた（events：基準に使った打鍵の数）
  low         打鍵が少なく、ノイズ除去の一部が使えない。やり直しをすすめる
  error       計測を始められなかった
"""

import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from db import SessionLocal, WorkSession

QUIET_SEC = 5          # collect.py の calib_sec
COUNTDOWN_SEC = 3      # 合図の前の 3… 2… 1…
TYPING_SEC = 30        # collect.py の calib_typing_sec
WATCH_LIMIT_SEC = 240  # これより長くログに変化がなければ、見張るのをやめる
FINAL = ("ok", "low", "error")
IN_PROGRESS_LIMIT_SEC = 300  # 準備は約40秒。これより長く途中のままなら、止まったとみなす

router = APIRouter()
_lock = threading.Lock()
_status: dict = {}     # user_id -> {"phase", "since", "events", "warning", "detail"}


def _set(user_id: str, phase: str, **extra) -> None:
    with _lock:
        cur = _status.get(user_id, {})
        if cur.get("phase") == phase and not extra:
            return
        new = {"phase": phase, "since": time.time(), "events": cur.get("events"),
               "warning": cur.get("warning"), "detail": None}
        if phase == "preparing":                     # 始め直すときは、前の結果を消す
            new.update(events=None, warning=None)
        new.update(extra)
        _status[user_id] = new


def mark_preparing(user_id: str) -> None:
    """計測を始めると決めた時点で呼ぶ（前回の結果が画面に残らないように）"""
    _set(user_id, "preparing")


def mark_error(user_id: str, detail: str) -> None:
    _set(user_id, "error", detail=detail)


def _number_before(line: str, word: str) -> Optional[int]:
    """「打鍵 51 回から…」「打鍵が 5 回しか…」の数を取り出す"""
    try:
        return int(line.split(word, 1)[1].split("回", 1)[0].strip())
    except (IndexError, ValueError):
        return None


def apply_line(user_id: str, line: str) -> Optional[str]:
    """ログの1行を読んで、段階を進める。終わりの段階になったら、その段階を返す"""
    if "キャリブレーション" in line:
        _set(user_id, "quiet")
    elif "ノイズが大きめ" in line:
        _set(user_id, _status.get(user_id, {}).get("phase", "quiet"),
             warning="静止時の揺れが大きめでした。机が揺れていないか確かめてください")
    elif "続けて、ノイズ除去の基準" in line:
        _set(user_id, "typing_soon")
    elif "打ってください" in line and "▶" in line:
        _set(user_id, "typing")
    elif "終了。手を止めて" in line:
        _set(user_id, "analyzing")
    elif "回から基準を決定" in line:
        _set(user_id, "ok", events=_number_before(line, "打鍵"))
    elif "しか検出できなかった" in line:
        _set(user_id, "low", events=_number_before(line, "打鍵が"))
    elif "すでに計測中です" in line:                # 前の計測が残っていて、準備をしなかった（このままでは、準備の結果が古い）
        mark_error(user_id, "前の計測が止まりきっていませんでした。「準備をやり直す」を押してください")
    elif "センサが見つかりません" in line or "計測の起動に失敗" in line or "Traceback" in line:
        mark_error(user_id, line.strip())
    elif "計測を始めました" in line:
        phase = _status.get(user_id, {}).get("phase")
        if phase not in FINAL:
            _set(user_id, "ok")
        return _status[user_id]["phase"]
    phase = _status.get(user_id, {}).get("phase")
    return phase if phase == "error" else None


def _watch(user_id: str, log_path: Path, offset: int, proc) -> None:
    """collect.py start のログを、書かれた分から読んで、段階を進める"""
    buf, last_change = "", time.time()
    try:
        with open(log_path, encoding="utf-8", errors="replace") as f:
            f.seek(offset)
            while True:
                chunk = f.read()
                if chunk:
                    last_change = time.time()
                    buf += chunk
                    *lines, buf = buf.split("\n")
                    for line in lines:
                        if apply_line(user_id, line):
                            return
                exited = proc is not None and proc.poll() is not None
                if exited and not chunk:
                    if buf and apply_line(user_id, buf):
                        return
                    if _status.get(user_id, {}).get("phase") not in FINAL:
                        mark_error(user_id, "計測のプログラムが途中で終わりました（collect/start_by_Kyarasu.log を確認）")
                    return
                if time.time() - last_change > WATCH_LIMIT_SEC:
                    return
                time.sleep(0.3)
    except OSError as error:
        mark_error(user_id, f"計測のログを読めません：{error}")


def watch(user_id: str, log_path: Path, offset: int, proc=None) -> None:
    """collect.py start を起動した直後に呼ぶ（裏で見張る）"""
    threading.Thread(target=_watch, args=(user_id, Path(log_path), offset, proc),
                     daemon=True, name=f"calib-{user_id}").start()


def last_seen(user_id: str) -> Optional[datetime]:
    """準備（キャリブレーション）から分かる、最後に人がいた時刻（UTC）。作業の自動終了の判定に使う。
    準備の途中なら「今」（休憩から再開した直後は、計測の開始時刻がまだ記録されていないため）。
    ただし、途中のまま IN_PROGRESS_LIMIT_SEC を過ぎたら、止まったとみなして、その段階に入った時刻を返す"""
    cur = _status.get(user_id)
    if cur is None:
        return None
    since = cur["since"]
    if cur["phase"] not in FINAL and time.time() - since < IN_PROGRESS_LIMIT_SEC:
        since = time.time()
    return datetime.fromtimestamp(since, timezone.utc).replace(tzinfo=None)


def status(user_id: str) -> dict:
    cur = _status.get(user_id)
    if cur is None:
        return {"phase": "none"}
    out = {k: cur[k] for k in ("phase", "events", "warning", "detail")}
    out["elapsed_sec"] = round(time.time() - cur["since"], 1)
    out["durations"] = {"quiet": QUIET_SEC, "countdown": COUNTDOWN_SEC, "typing": TYPING_SEC}
    return out


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@router.get("/api/v1/users/{user_id}/calibration")
def get_calibration(user_id: str):
    """計測の準備の段階（画面が、合図とカウントダウンを出すのに使う）"""
    return status(user_id.strip().lower())


@router.post("/api/v1/sessions/{session_id}/recalibrate")
def recalibrate(session_id: int, db: Session = Depends(get_db)):
    """計測の準備をやり直す（計測を止めて、始め直す。静止5秒＋タイピング30秒をもう一度）"""
    import collect_control_by_Kyarasu as control
    import rest_control_by_Kyarasu as rest
    s = db.get(WorkSession, session_id)
    if s is None or s.status != "active":
        raise HTTPException(status_code=404, detail="作業中の記録が見つかりません")
    if rest.is_resting_by_Kyarasu(session_id):
        raise HTTPException(status_code=409, detail="休憩中です。作業を再開してください")
    if not os.getenv("COLLECT_AUTOSTART", "0") == "1":
        raise HTTPException(status_code=409, detail="この PC では計測を自動で動かしていません")
    control.stop_collect_by_Kyarasu(s.user_id)
    control.start_collect_by_Kyarasu(s.user_id)       # 止まるのを待ってから始める（collect_control の中で待つ）
    return status(s.user_id)
