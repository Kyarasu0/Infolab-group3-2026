"""休憩のあいだ計測を止めて、「作業を再開する」ボタンで始め直す(Kyarasu が追加)

  休憩時のアンケートの答え  → begin_rest_by_Kyarasu : 計測を止めて、「休憩中」として覚える
  GET  /api/v1/sessions/{id}/rest   : 休憩中かどうか(画面が、再開ボタンを出すかの判断に使う)
  POST /api/v1/sessions/{id}/resume : 作業を再開する(計測を始め直す。始めるときの準備に、約40秒かかる)
「休憩中」の印は、ファイルに残す(サーバを止めても、消えない)。
"""

import json
import os
import threading
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import collect_control_by_Kyarasu as control
from db import SessionLocal, WorkSession

REST_FILE = Path(os.environ.get("REST_STATE_FILE", Path(__file__).with_name("rest_state_by_Kyarasu.json")))
router = APIRouter()
_lock = threading.Lock()


def _read() -> list:
    try:
        return json.loads(REST_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _write(ids: list) -> None:
    REST_FILE.write_text(json.dumps(ids), encoding="utf-8")


def begin_rest_by_Kyarasu(user_id: str, session_id: int) -> None:
    """休憩に入る: 計測を止めて、休憩中として覚える"""
    with _lock:
        ids = _read()
        if session_id not in ids:
            _write(ids + [session_id])
    control.stop_collect_by_Kyarasu(user_id)


def is_resting_by_Kyarasu(session_id: int) -> bool:
    return session_id in _read()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _active_session(db: Session, session_id: int) -> WorkSession:
    s = db.get(WorkSession, session_id)
    if s is None or s.status != "active":
        raise HTTPException(status_code=404, detail="作業中の記録が見つかりません")
    return s


@router.get("/api/v1/sessions/{session_id}/rest")
def get_rest_state(session_id: int, db: Session = Depends(get_db)):
    """休憩中か(作業中の作業だけ)"""
    s = db.get(WorkSession, session_id)
    return {"resting": bool(s and s.status == "active" and is_resting_by_Kyarasu(session_id))}


@router.post("/api/v1/sessions/{session_id}/resume")
def resume_work(session_id: int, db: Session = Depends(get_db)):
    """休憩から戻る: 計測を始め直して、休憩中の印を消す"""
    s = _active_session(db, session_id)
    with _lock:
        _write([i for i in _read() if i != session_id])
    control.start_collect_by_Kyarasu(s.user_id)
    return {"resting": False}
