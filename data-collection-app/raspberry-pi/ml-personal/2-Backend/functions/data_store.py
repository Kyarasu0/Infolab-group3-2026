"""取り込んだデータ(窓・作業・答え)を、SQLite に保存して、取り出す

  windows : 5分の窓(collect.py の特徴量)。同じ人・同じ開始時刻は、1件だけ
  sessions: 作業(アンケート側の番号)。何度送られても、上書きする
  answers : 開始・休憩・終了の答え(疲労・ストレスの 1〜5 など)。同じものは、1件だけ
個人用ML は、user_id で絞って使う。全体用ML は、絞らずに全員分を使う。
"""
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Optional

from functions import backend_settings

_lock = threading.Lock()
SCHEMA = """
CREATE TABLE IF NOT EXISTS windows (
    user_id TEXT NOT NULL, window_start TEXT NOT NULL, window_end TEXT, values_json TEXT NOT NULL, received_at TEXT,
    PRIMARY KEY (user_id, window_start));
CREATE TABLE IF NOT EXISTS sessions (
    session_id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, task_type TEXT, started_at_ms INTEGER, ended_at_ms INTEGER,
    status TEXT, end_reason TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS answers (
    session_id INTEGER NOT NULL, phase TEXT NOT NULL, answered_at_ms INTEGER NOT NULL, fatigue INTEGER, stress INTEGER,
    extras_json TEXT, PRIMARY KEY (session_id, phase, answered_at_ms));
CREATE INDEX IF NOT EXISTS ix_sessions_user ON sessions (user_id);
"""
ANSWER_KEYS = ("phase", "answered_at_ms", "fatigue", "stress")


@contextmanager
def _connect():
    path = backend_settings.DATA_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        connection = sqlite3.connect(path)
        try:
            connection.executescript(SCHEMA)
            yield connection
            connection.commit()
        finally:
            connection.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_windows(user_id: str, windows: list) -> dict:
    """窓を保存する。同じ窓は、重ねて保存しない"""
    added = duplicates = 0
    with _connect() as db:
        for window in windows:
            if not window.get("window_start"):
                continue
            cursor = db.execute(
                "INSERT OR IGNORE INTO windows (user_id, window_start, window_end, values_json, received_at) VALUES (?,?,?,?,?)",
                (user_id, window["window_start"], window.get("window_end"), json.dumps(window, ensure_ascii=False), _now()))
            added, duplicates = added + cursor.rowcount, duplicates + (1 - cursor.rowcount)
    return {"added": added, "duplicates": duplicates}


def save_session(session: dict) -> dict:
    """作業と、その答えを保存する(作業は上書き、答えは、同じものを重ねない)"""
    answers_added = 0
    with _connect() as db:
        db.execute(
            "INSERT INTO sessions (session_id, user_id, task_type, started_at_ms, ended_at_ms, status, end_reason, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(session_id) DO UPDATE SET task_type=excluded.task_type,"
            " started_at_ms=excluded.started_at_ms, ended_at_ms=excluded.ended_at_ms, status=excluded.status,"
            " end_reason=excluded.end_reason, updated_at=excluded.updated_at",
            (session["id"], session["user_id"], session.get("task_type"), session.get("started_at_ms"),
             session.get("ended_at_ms"), session.get("status"), session.get("end_reason"), _now()))
        for answer in session.get("answers", []):
            extras = {k: v for k, v in answer.items() if k not in ANSWER_KEYS}
            cursor = db.execute(
                "INSERT OR IGNORE INTO answers (session_id, phase, answered_at_ms, fatigue, stress, extras_json) VALUES (?,?,?,?,?,?)",
                (session["id"], answer["phase"], answer["answered_at_ms"], answer.get("fatigue"), answer.get("stress"),
                 json.dumps(extras, ensure_ascii=False)))
            answers_added += cursor.rowcount
    return {"answers_added": answers_added}


def summary() -> dict:
    """人ごとの、窓・作業・答えの件数"""
    with _connect() as db:
        users: dict = {}
        for user_id, count in db.execute("SELECT user_id, COUNT(*) FROM windows GROUP BY user_id"):
            users.setdefault(user_id, {})["windows"] = count
        for user_id, count, ended in db.execute(
                "SELECT user_id, COUNT(*), SUM(status = 'ended') FROM sessions GROUP BY user_id"):
            users.setdefault(user_id, {}).update({"sessions": count, "ended_sessions": ended or 0})
        for user_id, count in db.execute(
                "SELECT s.user_id, COUNT(*) FROM answers a JOIN sessions s USING (session_id) GROUP BY s.user_id"):
            users.setdefault(user_id, {})["answers"] = count
    return {"users": [{"user_id": u, "windows": 0, "sessions": 0, "ended_sessions": 0, "answers": 0, **v}
                      for u, v in sorted(users.items())]}


def list_windows(user_id: Optional[str] = None) -> list:
    """窓を古い順に返す(user_id を省くと、全員分)"""
    query, args = "SELECT user_id, values_json FROM windows", ()
    if user_id:
        query, args = query + " WHERE user_id = ?", (user_id,)
    with _connect() as db:
        return [{"user_id": u, **json.loads(v)} for u, v in db.execute(query + " ORDER BY window_start", args)]
