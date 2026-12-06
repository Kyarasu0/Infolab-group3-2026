"""個人用MLに入った、終了した作業のデータ(窓・作業・答え)を、全体用MLの取り込みAPIへ送る

送るもの(作業が終了したら、その作業ごとに、まとめて):
  POST {ML_GLOBAL_URL}/api/ingest/windows   その作業の間の窓
  POST {ML_GLOBAL_URL}/api/ingest/session   作業と、開始・休憩・終了の答え
送れなかった作業は、「送った」と覚えないので、次の見回りで、もう一度送る(全体用は、重ねて保存しない)。
モード(学習 / 予測)に関係なく、送る。

作業の番号(session_id)は、利用者ごとに 1 から始まるため、全員分を入れる全体用では重なる。
そのため、送るときに、利用者ごとに決まる大きな番号にする(元の番号は、番号を 1,000,000 で割った余り)。
"""
import json
import threading
import urllib.error
import urllib.request
import zlib
from datetime import datetime
from typing import Optional

from functions import data_store

SESSION_ID_BLOCK = 1_000_000
WINDOWS_PER_REQUEST = 200
TIMEOUT_SEC = 10


def global_session_id(user_id: str, session_id: int) -> int:
    """全体用で、利用者をまたいで重ならない作業の番号(同じ利用者・同じ作業なら、いつも同じ番号)"""
    if not 0 <= session_id < SESSION_ID_BLOCK:
        raise ValueError(f"作業の番号が大きすぎます: {session_id}")
    return zlib.crc32(user_id.encode("utf-8")) * SESSION_ID_BLOCK + session_id


class GlobalForwarder:
    def __init__(self, global_url: str, user_id: Optional[str] = None, interval_sec: float = 30):
        self.global_url, self.user_id, self.interval_sec = global_url.rstrip("/"), user_id, interval_sec
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_error: Optional[str] = None

    # ---------------- 起動と停止 ----------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="global-forwarder", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_sec):
            self.forward_once()

    # ---------------- 1回の見回り ----------------
    def forward_once(self) -> int:
        """まだ送っていない、終了した作業を、古い順に送る。送れた作業の数を返す(送れなければ、そこで止める)"""
        sent = 0
        for session in data_store.unforwarded_ended_sessions(self.user_id):
            try:
                self._send_session(session)
            except (urllib.error.URLError, OSError, ValueError) as error:
                self._last_error = f"{datetime.now().isoformat(timespec='seconds')} 作業 {session['id']}: {error}"
                print(f"[global_forward] 送れませんでした({self._last_error})", flush=True)
                break
            data_store.mark_forwarded(session["id"])
            sent += 1
        return sent

    def _send_session(self, session: dict) -> None:
        # 1. その作業の間の窓を、まとめて送る
        user_id = session["user_id"]
        windows = self._windows_of(session)
        for start in range(0, len(windows), WINDOWS_PER_REQUEST):
            self._post("/api/ingest/windows", {"user_id": user_id, "windows": windows[start:start + WINDOWS_PER_REQUEST]})

        # 2. 作業と答えを、全体用で重ならない番号にして送る
        payload = {key: session[key] for key in ("user_id", "task_type", "started_at_ms", "ended_at_ms", "status", "end_reason", "answers")}
        self._post("/api/ingest/session", {**payload, "id": global_session_id(user_id, session["id"])})

    def _windows_of(self, session: dict) -> list:
        """作業の最初の答えから、最後の答えまでの間に始まった窓(学習で使われる範囲)"""
        answered = [answer["answered_at_ms"] for answer in session["answers"]]
        if not answered:
            return []
        start_ms, end_ms = min(answered), max(answered)
        return [{key: value for key, value in window.items() if key != "user_id"}
                for window in data_store.list_windows(session["user_id"])
                if window.get("window_start") and start_ms <= _to_ms(window["window_start"]) <= end_ms]

    def _post(self, path: str, payload: dict) -> None:
        request = urllib.request.Request(
            self.global_url + path, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=TIMEOUT_SEC):
            pass

    def status(self) -> dict:
        return {"global_url": self.global_url, "interval_sec": self.interval_sec,
                "watching": bool(self._thread and self._thread.is_alive()), "last_error": self._last_error}


def _to_ms(iso_text: str) -> int:
    return int(datetime.fromisoformat(iso_text).timestamp() * 1000)
