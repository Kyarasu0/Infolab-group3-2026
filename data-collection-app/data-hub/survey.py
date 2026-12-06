"""
学習用アンケート（作業の記録）の API

教師あり学習の「答え」（本人が答えた疲労・ストレス）を、作業1回ごとに集める。
答えは、作業の開始時・休憩時・終了時に聞く（作業中の定期的な質問はしない）。
作業の時刻の範囲で、打鍵の集計値（問題）と結び付けて、AI担当が取り出せるようにする。

  POST /api/v1/sessions                      作業開始（開始時のアンケートと一緒に）
  GET  /api/v1/users/{user_id}/sessions/active  今の作業（なければ null）
  POST /api/v1/sessions/{id}/break           休憩時のアンケート（通知のリンクから答えたら、その通知に「休憩した」も記録）
  POST /api/v1/sessions/{id}/end             作業終了（終了時のアンケートと一緒に）
  GET  /api/v1/users/{user_id}/sessions      作業とアンケートの一覧
  GET  /api/v1/training/sessions             学習用データ（作業1回＝1件、問題と答えのセット。問題は collect.py の5分の窓から）
  GET  /api/v1/training/summary              人ごとの件数

作業終了を押し忘れたときは、AUTO_END_MIN（初期値30分）打鍵がなければ自動で終了扱いにする（end_reason = auto_idle）。
"""

import os
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

import collect_control_by_Kyarasu   # 追加理由: 作業の開始・終了のボタンで、collect.py の計測を動かすため
import calibration                # 追加理由(林): 準備の途中を「作業している」とみなすため
import collect_import
import ml_forward_by_Kyarasu      # 追加理由: 作業と答えを、個人用ML へ送るため
import notifier
import rest_control_by_Kyarasu    # 追加理由: 休憩のあいだ計測を止め、再開ボタンで始め直すため
from db import (Break, CollectWindow, Notification, NotificationOutcome, SessionLocal, SurveyResponse, TypingWindow, User,
                WorkSession, utcnow)

AUTO_END_MIN = float(os.getenv("SURVEY_AUTO_END_MIN", 30))
REANSWER_MIN = 2      # 休憩時の質問に、この分数以内に続けて答えたら上書きする

TASK_TYPES = ["文章を書く", "プログラミング", "チャット・メール", "資料を読む", "その他"]
PLANNED = ["30分未満", "30〜60分", "1〜2時間", "2時間以上"]
REASONS = ["時間がなく焦った", "作業が難しかった", "他人と比べられた・競わされた", "何度も中断された",
           "周りがうるさかった", "体の不調（肩・目など）", "眠かった"]
TLX_KEYS = ["mental", "physical", "temporal", "performance", "effort", "frustration"]

router = APIRouter()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ms(dt: Optional[datetime]) -> Optional[int]:
    return None if dt is None else int(dt.replace(tzinfo=timezone.utc).timestamp() * 1000)


def _device(request: Request) -> str:
    ua = request.headers.get("user-agent", "")
    return "phone" if any(k in ua for k in ("iPhone", "Android", "Mobile")) else "pc"


# ---------------- 入力の形 ----------------
class Scales(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fatigue: int = Field(ge=1, le=5, description="疲労 1（まったくない）〜5（非常にある）")
    stress: int = Field(ge=1, le=5, description="ストレス 1〜5")


class StartIn(Scales):
    user_id: str = Field(min_length=1, max_length=32)
    task_type: str = Field(description=f"作業の種類：{TASK_TYPES}")
    planned: Optional[str] = Field(default=None, description=f"予定の作業時間：{PLANNED}")
    sleepiness: Optional[int] = Field(default=None, ge=1, le=9, description="眠気 KSS 1〜9（任意）")
    sleep_hours: Optional[float] = Field(default=None, ge=0, le=24, description="前の晩の睡眠時間（任意）")

    @field_validator("user_id")
    @classmethod
    def lower(cls, v: str) -> str:
        return v.strip().lower()


class BreakIn(Scales):
    notification_id: Optional[int] = Field(default=None, description="通知のリンクから答えたときの通知の番号")


class EndIn(Scales):
    sleepiness: Optional[int] = Field(default=None, ge=1, le=9)
    reasons: list[str] = Field(default_factory=list, description=f"理由（複数）：{REASONS}")
    reason_other: Optional[str] = Field(default=None, max_length=1000)
    self_break_count: Optional[int] = Field(default=None, ge=0, le=100)
    self_break_minutes: Optional[float] = Field(default=None, ge=0, le=1440)
    nasa_tlx: Optional[dict[str, int]] = Field(default=None, description=f"作業負担（任意）：{TLX_KEYS} を各0〜10")
    memo: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("nasa_tlx")
    @classmethod
    def tlx(cls, v):
        if v is None:
            return v
        bad = [k for k in v if k not in TLX_KEYS or not 0 <= v[k] <= 10]
        if bad:
            raise ValueError(f"NASA-TLX の項目か値が違います：{bad}")
        return v


# ---------------- 表示用 ----------------
def _response_dict(r: SurveyResponse) -> dict:
    return {
        "phase": r.phase, "answered_at_ms": _ms(r.answered_at), "answered_on": r.answered_on,
        "fatigue": r.fatigue, "stress": r.stress, "sleepiness": r.sleepiness, "sleep_hours": r.sleep_hours,
        "reasons": r.reasons, "reason_other": r.reason_other, "self_break_count": r.self_break_count,
        "self_break_minutes": r.self_break_minutes, "nasa_tlx": r.nasa_tlx, "memo": r.memo, "break_id": r.break_id,
    }


def _session_dict(db: Session, s: WorkSession, with_answers: bool = True) -> dict:
    d = {"id": s.id, "user_id": s.user_id, "task_type": s.task_type, "planned": s.planned,
         "started_at_ms": _ms(s.started_at), "ended_at_ms": _ms(s.ended_at),
         "status": s.status, "end_reason": s.end_reason}
    if with_answers:
        rows = db.scalars(select(SurveyResponse).where(SurveyResponse.session_id == s.id)
                          .order_by(SurveyResponse.answered_at)).all()
        d["answers"] = [_response_dict(r) for r in rows]
    return d


def _active(db: Session, user_id: str) -> Optional[WorkSession]:
    return db.scalar(select(WorkSession).where(WorkSession.user_id == user_id, WorkSession.status == "active")
                     .order_by(WorkSession.started_at.desc()))


# ---------------- API ----------------
@router.get("/api/v1/survey/options")
def survey_options():
    """画面に出す選択肢"""
    return {"task_types": TASK_TYPES, "planned": PLANNED, "reasons": REASONS, "tlx_keys": TLX_KEYS}


@router.post("/api/v1/sessions")
def start_session(body: StartIn, request: Request, db: Session = Depends(get_db)):
    """作業開始。開始時のアンケートを保存する。すでに作業中なら、その作業を返す"""
    if db.get(User, body.user_id) is None:
        raise HTTPException(status_code=404, detail=f"利用者 '{body.user_id}' が登録されていません")
    cur = _active(db, body.user_id)
    if cur:
        return _session_dict(db, cur)
    now = utcnow()
    s = WorkSession(user_id=body.user_id, task_type=body.task_type, planned=body.planned,
                    started_at=now, status="active")
    db.add(s)
    db.flush()
    db.add(SurveyResponse(session_id=s.id, user_id=s.user_id, phase="start", answered_at=now,
                          answered_on=_device(request), fatigue=body.fatigue, stress=body.stress,
                          sleepiness=body.sleepiness, sleep_hours=body.sleep_hours))
    db.commit()
    collect_control_by_Kyarasu.start_collect_by_Kyarasu(s.user_id)        # 追加理由: 作業開始のボタンで、collect.py の計測と、5分ごとの窓の送信を始めるため
    ml_forward_by_Kyarasu.sync_session_by_Kyarasu(db, s)                  # 追加理由: 開始時の答え(疲労・ストレス)を、個人用ML の学習データにするため
    return _session_dict(db, s)


@router.get("/api/v1/users/{user_id}/sessions/active")
def active_session(user_id: str, db: Session = Depends(get_db)):
    """今の作業（なければ null）。作業中に休憩を検出していれば、その休憩と、答えたかどうかも返す"""
    s = _active(db, user_id.strip().lower())
    if s is None:
        return None
    d = _session_dict(db, s)
    b = db.scalar(select(Break).where(Break.user_id == s.user_id, Break.started_at >= s.started_at)
                  .order_by(Break.started_at.desc()))
    answered = {a["break_id"] for a in d["answers"] if a["break_id"]}
    d["latest_break"] = None if b is None else {
        "id": b.id, "status": b.status, "minutes": b.minutes, "kind": b.kind,
        "started_at_ms": _ms(b.started_at), "answered": b.id in answered}
    return d


@router.post("/api/v1/sessions/{session_id}/break")
def break_survey(session_id: int, body: BreakIn, request: Request, db: Session = Depends(get_db)):
    """休憩時のアンケート。打鍵データで休憩を検出していれば、その休憩と結び付ける"""
    s = db.get(WorkSession, session_id)
    if s is None or s.status != "active":
        raise HTTPException(status_code=404, detail="作業中の記録が見つかりません")
    now = utcnow()
    b = db.scalar(select(Break).where(Break.user_id == s.user_id, Break.started_at >= s.started_at,
                                      Break.started_at <= now).order_by(Break.started_at.desc()))
    # 2分以内に続けて答えたとき（ボタンの押し直しなど）は、新しく足さずに、あとの答えで上書きする
    recent = db.scalar(select(SurveyResponse).where(
        SurveyResponse.session_id == s.id, SurveyResponse.phase == "break",
        SurveyResponse.answered_at >= now - timedelta(minutes=REANSWER_MIN)))
    if recent:
        recent.answered_at, recent.answered_on = now, _device(request)
        recent.fatigue, recent.stress = body.fatigue, body.stress
        recent.break_id = b.id if b else recent.break_id
    else:
        db.add(SurveyResponse(session_id=s.id, user_id=s.user_id, phase="break", answered_at=now,
                              answered_on=_device(request), fatigue=body.fatigue, stress=body.stress,
                              break_id=b.id if b else None))
    db.commit()
    # 通知のリンクから答えたときは、その通知に「休憩した」と回答したことも記録する
    if body.notification_id is not None:
        n = db.get(Notification, body.notification_id)
        if n is not None and n.user_id == s.user_id and n.feedback is None:
            notifier.apply_feedback(db, n.id, "rested")
    rest_control_by_Kyarasu.begin_rest_by_Kyarasu(s.user_id, s.id)        # 追加理由: 休憩のあいだは、打鍵のデータを取らないようにするため
    ml_forward_by_Kyarasu.sync_session_by_Kyarasu(db, s)                  # 追加理由: 休憩時の答えを、連続作業の区切りと答えとして、個人用ML に渡すため
    return _session_dict(db, s)


@router.post("/api/v1/sessions/{session_id}/end")
def end_session(session_id: int, body: EndIn, request: Request, db: Session = Depends(get_db)):
    """作業終了。終了時のアンケートを保存する（自動で終了扱いになった作業にも、あとから答えられる）"""
    s = db.get(WorkSession, session_id)
    if s is None:
        raise HTTPException(status_code=404, detail="作業の記録が見つかりません")
    if db.scalar(select(SurveyResponse.id).where(SurveyResponse.session_id == s.id, SurveyResponse.phase == "end")):
        raise HTTPException(status_code=409, detail="この作業の終了時のアンケートは回答済みです")
    now = utcnow()
    if s.status == "active":
        s.ended_at, s.status, s.end_reason = now, "ended", "button"
    db.add(SurveyResponse(session_id=s.id, user_id=s.user_id, phase="end", answered_at=now,
                          answered_on=_device(request), fatigue=body.fatigue, stress=body.stress,
                          sleepiness=body.sleepiness, reasons=body.reasons, reason_other=body.reason_other,
                          self_break_count=body.self_break_count, self_break_minutes=body.self_break_minutes,
                          nasa_tlx=body.nasa_tlx, memo=body.memo))
    db.commit()
    collect_control_by_Kyarasu.stop_collect_by_Kyarasu(s.user_id)         # 追加理由: 作業終了のボタンで、計測を止め、最後の窓を送るため
    ml_forward_by_Kyarasu.sync_session_by_Kyarasu(db, s)                  # 追加理由: 終了時の答えを送り、個人用ML が作業終了を知って学習を始められるようにするため
    return _session_dict(db, s)


@router.get("/api/v1/users/{user_id}/sessions")
def list_sessions(user_id: str, db: Session = Depends(get_db)):
    """作業とアンケートの一覧（新しい順）"""
    rows = db.scalars(select(WorkSession).where(WorkSession.user_id == user_id.strip().lower())
                      .order_by(WorkSession.started_at.desc())).all()
    return [_session_dict(db, s) for s in rows]


# ---------------- 学習用データ ----------------
def features(db: Session, s: WorkSession) -> dict:
    """作業の時刻の範囲で、打鍵の集計値・休憩・通知から「問題」の値を計算する"""
    end = s.ended_at or utcnow()
    wins = db.scalars(select(TypingWindow).where(
        TypingWindow.user_id == s.user_id, TypingWindow.started_at >= s.started_at, TypingWindow.started_at < end,
    ).order_by(TypingWindow.started_at)).all()
    typing = [w for w in wins if notifier.is_typing(w)]
    mid = s.started_at + (end - s.started_at) / 2
    first = [w.vib_per_sec for w in typing if w.started_at < mid]
    second = [w.vib_per_sec for w in typing if w.started_at >= mid]
    mean = lambda xs: round(sum(xs) / len(xs), 3) if xs else None
    brks = db.scalars(select(Break).where(Break.user_id == s.user_id, Break.started_at >= s.started_at,
                                          Break.started_at < end, Break.status != "ongoing")).all()
    notes = db.scalars(select(Notification).where(Notification.user_id == s.user_id,
                                                  Notification.status == "delivered",
                                                  Notification.delivered_at >= s.started_at,
                                                  Notification.delivered_at < end)).all()
    outcome = {}
    for n in notes:
        o = db.get(NotificationOutcome, n.id)
        k = o.outcome if o else "pending"
        outcome[k] = outcome.get(k, 0) + 1
    minutes = (end - s.started_at).total_seconds() / 60
    return {
        "work_minutes": round(minutes, 1),
        "data_coverage": round(len(wins) * 10 / 60 / minutes, 2) if minutes > 0 else None,   # 計測データがあった割合
        "typing_minutes": round(len(typing) * 10 / 60, 1),
        "vib_per_sec_mean": mean([w.vib_per_sec for w in typing]),
        "vib_per_sec_first_half": mean(first),
        "vib_per_sec_second_half": mean(second),
        "magnitude_mean": mean([w.magnitude for w in typing]),
        "break_count": len(brks),
        "break_minutes": round(sum(b.minutes for b in brks), 1),
        "self_break_count": sum(b.kind == "self" for b in brks),
        "notification_count": len(notes),
        "notification_outcomes": outcome,
    }


def labels(db: Session, s: WorkSession) -> dict:
    """アンケートから「答え」の値をまとめる"""
    rows = db.scalars(select(SurveyResponse).where(SurveyResponse.session_id == s.id)
                      .order_by(SurveyResponse.answered_at)).all()
    start = next((r for r in rows if r.phase == "start"), None)
    end = next((r for r in rows if r.phase == "end"), None)
    diff = lambda k: (getattr(end, k) - getattr(start, k)) if start and end else None
    tlx = end.nasa_tlx if end and end.nasa_tlx else None
    return {
        "start": _response_dict(start) if start else None,
        "breaks": [_response_dict(r) for r in rows if r.phase == "break"],
        "end": _response_dict(end) if end else None,
        "fatigue_change": diff("fatigue"),
        "stress_change": diff("stress"),
        "nasa_tlx_mean": round(sum(tlx.values()) / len(tlx), 2) if tlx else None,
    }


@router.get("/api/v1/training/sessions")
def training_sessions(user_id: Optional[str] = None, only_complete: bool = True, db: Session = Depends(get_db)):
    """学習用データ。作業1回＝1件で、問題（features）と答え（labels）のセット。
    features.collect は collect.py の5分の窓（重なった窓・重み付き平均・計測データがあった割合）、
    features.typing_10s は Backend の10秒ごとの集計値からの値。
    only_complete=true（初期値）なら、終了していて、開始時と終了時の両方に答えた作業だけ"""
    q = select(WorkSession).where(WorkSession.status == "ended")
    if user_id:
        q = q.where(WorkSession.user_id == user_id.strip().lower())
    out = []
    for s in db.scalars(q.order_by(WorkSession.started_at)).all():
        lab = labels(db, s)
        if only_complete and not (lab["start"] and lab["end"]):
            continue
        end = s.ended_at or utcnow()
        out.append({"session": _session_dict(db, s, with_answers=False),
                    "features": {
                        # collect.py（中西）の5分ごとの特徴量（ノイズ除去あり）。学習にはこちらを使う想定
                        "collect": collect_import.session_features(db, s.user_id, s.started_at, end),
                        # Backend の10秒ごとの集計値からの値（raw_sender.py を使ったとき）
                        "typing_10s": features(db, s),
                    },
                    "labels": lab})
    return out


@router.get("/api/v1/training/summary")
def training_summary(db: Session = Depends(get_db)):
    """人ごとの件数（終了した作業、そのうち開始時・終了時の両方に答えたもの）"""
    out = {}
    for s in db.scalars(select(WorkSession).where(WorkSession.status == "ended")).all():
        d = out.setdefault(s.user_id, {"ended": 0, "complete": 0, "auto_ended": 0})
        d["ended"] += 1
        d["auto_ended"] += s.end_reason == "auto_idle"
        phases = set(db.scalars(select(SurveyResponse.phase).where(SurveyResponse.session_id == s.id)).all())
        d["complete"] += {"start", "end"} <= phases
    return out


# ---------------- 押し忘れ（判断のループから呼ばれる） ----------------
COLLECT_MIN_EVENTS = 10   # collect の5分の窓で「打っていた」とみなす打鍵の数（windows_sender の WINDOW_MIN_EVENTS と同じ）


def _collect_started_at(user_id: str) -> Optional[datetime]:
    """collect.py を最後に始めた（作業開始・再開・やり直し）時刻。UTC。分からなければ None"""
    import json
    path = collect_control_by_Kyarasu.COLLECT_DIR / ".collect_state.json"
    try:
        st = json.loads(path.read_text(encoding="utf-8"))
        if st.get("name") != user_id or not st.get("started"):
            return None
        return datetime.fromisoformat(st["started"]).astimezone(timezone.utc).replace(tzinfo=None)
    except (OSError, ValueError, TypeError):
        return None


def last_activity(db: Session, s: WorkSession) -> datetime:
    """
    作業中に、最後に「作業していた」と分かる時刻（UTC）。
    次のうち、一番新しいもの：
      ・作業の開始、休憩時の答え、計測を（再び）始めた時刻
      ・計測の準備をしている間（休憩から再開したとき、準備が終わるまで開始時刻が記録されないため）
      ・raw_sender.py の10秒ごとの集計値で、打っていた10秒の終わり
      ・collect.py の5分の窓で、打鍵が COLLECT_MIN_EVENTS 回以上あった窓の終わり
    以前は raw_sender.py の集計値だけを見ていたため、collect.py で計測していると集計値が来ず、
    作業開始から AUTO_END_MIN 分で必ず自動終了していた（計測も止まっていた）。
    """
    times = [s.started_at]
    typing = [w for w in db.scalars(select(TypingWindow).where(TypingWindow.user_id == s.user_id,
                                                                 TypingWindow.started_at >= s.started_at)).all()]
    times += [w.started_at + timedelta(seconds=w.duration_sec) for w in typing if notifier.is_typing(w)]
    collect = db.scalars(select(CollectWindow).where(
        CollectWindow.user_id == s.user_id, CollectWindow.window_end > s.started_at)).all()
    times += [w.window_end for w in collect if (w.n_events or 0) >= COLLECT_MIN_EVENTS]
    times += db.scalars(select(SurveyResponse.answered_at).where(SurveyResponse.session_id == s.id)).all()
    started = _collect_started_at(s.user_id)
    if started and started >= s.started_at:
        times.append(started)
    seen = calibration.last_seen(s.user_id)      # 休憩から再開した直後（準備の約40秒）に、自動終了しないように
    if seen and seen >= s.started_at:
        times.append(seen)
    return max(times)


def auto_close(db: Session, now: Optional[datetime] = None) -> list[str]:
    """作業中のまま AUTO_END_MIN 分打鍵がなければ、最後に作業していた時刻で終了扱いにする。
    休憩中（計測を止めている）は、終了にしない"""
    now = now or utcnow()
    logs = []
    closed = []   # 追加理由: 押し忘れで自動終了した作業にも、計測の停止と ML への通知をするため
    for s in db.scalars(select(WorkSession).where(WorkSession.status == "active")).all():
        if rest_control_by_Kyarasu.is_resting_by_Kyarasu(s.id):
            continue
        last = last_activity(db, s)
        if now - last > timedelta(minutes=AUTO_END_MIN):
            s.ended_at, s.status, s.end_reason = last, "ended", "auto_idle"
            logs.append(f"作業#{s.id}（{s.user_id}）を自動で終了扱いにした（{AUTO_END_MIN:g}分打鍵なし）")
            closed.append(s)
    db.commit()
    for s in closed:                                                      # 追加理由: 自動終了でも、ボタンで終了したときと同じ後始末をするため
        collect_control_by_Kyarasu.stop_collect_by_Kyarasu(s.user_id)
        ml_forward_by_Kyarasu.sync_session_by_Kyarasu(db, s)
    return logs