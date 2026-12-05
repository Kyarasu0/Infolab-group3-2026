"""
学習モード / 予測モードの切り替えと、予測モードのときの窓の送り先（林）

モードの本体は、個人用ML（川野）の GET/PUT /api/mode にある（ML_MODE で起動時のモードを決められる）。
data-hub は、それを読んで、動きを変える:

  学習モード: 今までどおり。窓は /api/ingest/windows に送るだけ（学習用にためる）
  予測モード: それに加えて、窓が届くたびに、個人用ML の POST /api/predict/windows に送る。
              ML が「疲れ・ストレスがある」と判定したら、ML が data-hub の POST /api/v1/notify を呼んで通知する

  GET /api/v1/mode   今のモード（アンケートの画面が表示に使う）
  PUT /api/v1/mode   モードを切り替える（個人用ML の PUT /api/mode に、そのまま伝える）

予測に送る中身（data-hub → 個人用ML、POST /api/predict/windows）:
  {"user_id": "hayashi", "session_id": 12,
   "windows": [ windows.csv の行（/api/ingest/windows と同じ形） ],
   "notify_url": "http://localhost:8000/api/v1/notify"}
予測は「今」の状態を知るためのものなので、送れなかった分は、ためて後から送り直さない（学習用の送信は、今までどおり送り直す）。
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import ml_forward_by_Kyarasu as ml_forward

MODES = ("train", "predict")
MODE_CACHE_SEC = float(os.getenv("MODE_CACHE_SEC", 10))     # ML にモードを聞き直す間隔
PREDICT_TIMEOUT_SEC = float(os.getenv("PREDICT_TIMEOUT_SEC", 20))
NOTIFY_URL = os.getenv("NOTIFY_URL", "http://localhost:8000/api/v1/notify")

router = APIRouter()
_lock = threading.Lock()
_cache = {"mode": None, "at": 0.0}


def _request(method: str, path: str, payload: Optional[dict] = None, timeout: float = 5):
    """個人用ML に送って、(状態コード, 中身) を返す。届かなければ (None, 理由)"""
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(ml_forward.ML_URL.rstrip("/") + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return res.status, json.loads(res.read().decode("utf-8") or "null")
    except urllib.error.HTTPError as error:
        try:
            body = json.loads(error.read().decode("utf-8"))
        except ValueError:
            body = None
        return error.code, body
    except (urllib.error.URLError, OSError, ValueError) as error:
        return None, str(error)


def current_mode(fresh: bool = False) -> Optional[str]:
    """今のモード（train / predict）。ML に届かないときは None（そのときは、予測には送らない）"""
    with _lock:
        if not fresh and _cache["mode"] and time.time() - _cache["at"] < MODE_CACHE_SEC:
            return _cache["mode"]
    code, body = _request("GET", "/api/mode")
    mode = body.get("mode") if code == 200 and isinstance(body, dict) else None
    with _lock:
        _cache.update(mode=mode, at=time.time())
    return mode


def _active_session_id(user_id: str) -> Optional[int]:
    """作業中（休憩中でない）なら、その作業の番号"""
    import rest_control_by_Kyarasu as rest
    from db import SessionLocal, WorkSession
    db = SessionLocal()
    try:
        s = (db.query(WorkSession).filter(WorkSession.user_id == user_id, WorkSession.status == "active")
             .order_by(WorkSession.started_at.desc()).first())
        if s is None or rest.is_resting_by_Kyarasu(s.id):
            return None
        return s.id
    finally:
        db.close()


def send_for_prediction(user_id: str, windows: list) -> Optional[dict]:
    """予測モードなら、新しく届いた窓を、個人用ML の予測に送る。送らなかった・送れなかったときは None"""
    if not windows or current_mode() != "predict":
        return None
    session_id = _active_session_id(user_id)
    if session_id is None:                                   # 作業中でなければ、通知しても意味がない
        return None
    payload = {"user_id": user_id, "session_id": session_id, "windows": windows, "notify_url": NOTIFY_URL}
    code, body = _request("POST", "/api/predict/windows", payload, timeout=PREDICT_TIMEOUT_SEC)
    if code != 200:
        print(f"[predict] {user_id}: 予測に送れませんでした({code}): {body}", flush=True)
        return None
    states = [r.get("state") for r in (body or {}).get("results", []) if isinstance(r, dict)]
    print(f"[predict] {user_id}: 予測 {len(windows)} 件 → {states}", flush=True)
    return body


class ModeIn(BaseModel):
    mode: str


@router.get("/api/v1/mode")
def get_mode():
    """今のモード。ml_reachable が false のときは、個人用ML が動いていない"""
    mode = current_mode(fresh=True)
    return {"mode": mode, "ml_reachable": mode is not None}


@router.put("/api/v1/mode")
def put_mode(body: ModeIn):
    """学習モード / 予測モードを切り替える（個人用ML のモードを変える）"""
    if body.mode not in MODES:
        raise HTTPException(status_code=422, detail=f"モードは {MODES} のどちらかです")
    code, res = _request("PUT", "/api/mode", {"mode": body.mode})
    if code is None:
        raise HTTPException(status_code=503, detail=f"個人用ML に届きません：{res}")
    if code != 200:
        detail = res.get("detail") if isinstance(res, dict) else res
        raise HTTPException(status_code=code, detail=detail or "個人用ML が切り替えを断りました")
    with _lock:
        _cache.update(mode=res.get("mode"), at=time.time())
    return {"mode": res.get("mode"), "ml_reachable": True}
