"""個人用ML へデータを送る(Kyarasu が追加。人のコードからは、ここの関数を呼ぶだけ)

  ・窓(5分の特徴量)と、作業のアンケートの答えを、個人用ML の取り込み API へ送る
  ・送れなかったもの(ML が止まっているなど)は、ファイル(送信待ち)に残して、次の機会にもう一度送る
  ・順番を守るため、先頭が送れなかったら、後ろは送らずに待つ

  POST {ML_PERSONAL_URL}/api/ingest/windows   窓
  POST {ML_PERSONAL_URL}/api/ingest/session   作業と、開始・休憩・終了の答え
"""

import json
import os
import threading
import urllib.error
import urllib.request
from pathlib import Path

ML_URL = os.getenv("ML_PERSONAL_URL", "http://localhost:8001")
OUTBOX_FILE = Path(os.environ.get("ML_OUTBOX_FILE", Path(__file__).with_name("ml_outbox_by_Kyarasu.json")))
TIMEOUT_SEC = 5
_lock = threading.Lock()


def _read_outbox() -> list:
    try:
        return json.loads(OUTBOX_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _write_outbox(items: list) -> None:
    OUTBOX_FILE.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")


def _post(path: str, payload: dict) -> bool:
    """1件を送る。成功なら True(ML が止まっている・拒否されたときは False)"""
    request = urllib.request.Request(
        ML_URL.rstrip("/") + path, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SEC):
            return True
    except (urllib.error.URLError, OSError, ValueError) as error:
        print(f"[ml_forward] 送れませんでした({path}): {error}", flush=True)
        return False


def flush_by_Kyarasu() -> int:
    """送信待ちを、古い順に送る。送れた件数を返す(先頭が送れなければ、そこで止める)"""
    with _lock:
        items = _read_outbox()
        sent = 0
        while items and _post(items[0]["path"], items[0]["payload"]):
            items.pop(0)
            sent += 1
        _write_outbox(items)
        return sent


def enqueue_by_Kyarasu(path: str, payload: dict) -> None:
    """送信待ちに足して、すぐ送ってみる"""
    with _lock:
        items = _read_outbox()
        items.append({"path": path, "payload": payload})
        _write_outbox(items)
    flush_by_Kyarasu()


def enqueue_windows_by_Kyarasu(user_id: str, windows: list) -> None:
    """窓(windows.csv の行)を、個人用ML へ送る"""
    enqueue_by_Kyarasu("/api/ingest/windows", {"user_id": user_id, "windows": windows})


def sync_session_by_Kyarasu(db, work_session) -> None:
    """作業と、そこまでの答えを、まとめて個人用ML へ送る(何度送っても、ML 側で重ならない)"""
    try:
        import survey                                     # 循環 import を避けるため、ここで読む
        enqueue_by_Kyarasu("/api/ingest/session", survey._session_dict(db, work_session))
    except Exception as error:                            # 送れなくても、アンケートの動作は止めない
        print(f"[ml_forward] 作業の送信に失敗: {error}", flush=True)
