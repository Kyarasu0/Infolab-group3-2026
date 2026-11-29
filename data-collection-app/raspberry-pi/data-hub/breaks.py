"""
すべての休憩を、打鍵のデータ（typing_windows）から見つけて記録する

通知のあとの休憩だけでなく、通知の前に自分から取った休憩も残す。
通知があったときと、なかったときで、休憩の取り方を比べられるようにするため。

休憩の決まり（通知の判断・通知の効果と同じ考え方）:
  ・打っていた10秒のあと、打っていない10秒が続いた区間を休憩の候補とする
    （10秒間の打鍵が NOTIFY_MIN_ACTIVE_VIB 回未満は「打っていない」。トラックパッドに触れた程度は数えない）
  ・その長さが NOTIFY_BREAK_MIN（初期値5分）以上なら休憩として記録する
  ・データの空きが STALE_MIN（2分）以内なら、打っていない時間として数える
  ・それより長い空き（計測を止めていた時間）は休憩と数えず、そこで区切る（status = data_gap）
  ・計測の始まりなど、打っていた10秒より前の区間は休憩にしない
  ・休憩の始まりが、通知を届けた時刻の1分前〜NOTIFY_FOLLOW_MIN（初期値5分）後なら「通知のあとの休憩」
  ・休憩時のアンケートの答えを、あとから休憩と結び付ける（link_surveys）
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

import notifier
import outcomes
from db import Break, Notification, SurveyResponse, TypingWindow, utcnow

WINDOW_SEC = 10
STALE_MIN = 2
LOOKBACK_HOURS = 24
BEFORE_NOTIFY_SEC = 60      # 通知の少し前に手が止まった場合も、通知のあとの休憩とみなす
SURVEY_BEFORE_MIN = 2       # 休憩時の答えを結び付ける範囲：休憩の始まりのこの分数前から
SURVEY_AFTER_MIN = 2        # 休憩の終わりのこの分数後まで（戻ってすぐ答えた場合）


def _epoch(dt: datetime) -> float:
    return dt.replace(tzinfo=timezone.utc).timestamp()


def _dt(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).replace(tzinfo=None)


@dataclass
class Found:
    start: float                 # 手が止まった時刻（UNIX秒）
    end: Optional[float]         # 打ち始めた時刻（不明なら None）
    minutes: float
    status: str                  # ongoing / resumed / data_gap


def find_breaks(slots: dict[float, bool], now: float) -> list[Found]:
    """
    slots : {10秒の開始時刻: 打っていたか}（集計値がある10秒だけ）
    now   : 今の時刻（UNIX秒）
    """
    if not slots:
        return []
    brk = notifier.BREAK_MIN * 60
    keys = sorted(slots)
    out: list[Found] = []
    cand: Optional[float] = None          # 休憩の候補の始まり
    typed_before = False                  # 候補の前に、打っていた10秒があるか

    def close(end: Optional[float], until: float, status: str):
        length = until - cand
        if length >= brk:
            out.append(Found(cand, end, round(length / 60, 2), status))

    w = keys[0]
    last = keys[-1]
    while w <= last:
        if w in slots:
            if slots[w]:                                  # 打っている
                if cand is not None:
                    close(w, w, "resumed")
                    cand = None
                typed_before = True
            elif cand is None and typed_before:           # 打っていない（候補の始まり）
                cand = w
            w += WINDOW_SEC
            continue
        # データがない10秒：次にデータがある10秒までの空きを見る
        nxt = next(k for k in keys if k > w)
        if nxt - w > STALE_MIN * 60:                      # 長い空き＝計測していない
            if cand is not None:
                close(None, w, "data_gap")
                cand = None
            typed_before = False                          # 空きのあとは、打ってからでないと休憩にしない
            w = nxt
        else:
            if cand is None and typed_before:             # 短い空きは打っていないとして数える
                cand = w
            w += WINDOW_SEC

    if cand is not None:                                  # 最後まで休憩が続いている
        data_end = last + WINDOW_SEC
        if now - data_end > STALE_MIN * 60:
            close(None, data_end, "data_gap")
        elif data_end - cand >= brk:
            out.append(Found(cand, None, round((data_end - cand) / 60, 2), "ongoing"))
    return out


def _link(db: Session, user_id: str, start: float) -> Optional[int]:
    """休憩の始まりの少し前〜数分前に届けた通知があれば、その通知のID"""
    s = _dt(start)
    n = db.scalars(select(Notification).where(
        Notification.user_id == user_id, Notification.status == "delivered",
        Notification.delivered_at >= s - timedelta(minutes=outcomes.FOLLOW_MIN),
        Notification.delivered_at <= s + timedelta(seconds=BEFORE_NOTIFY_SEC),
    ).order_by(Notification.delivered_at.desc())).first()
    return n.id if n else None


def update_all(db: Session, now: Optional[datetime] = None, lookback_hours: float = LOOKBACK_HOURS) -> list[str]:
    """直近の打鍵データから休憩を見つけて、記録を作る・更新する。終わった休憩の説明を返す（ログ用）"""
    now = now or utcnow()
    since = now - timedelta(hours=lookback_hours)
    rows = db.scalars(select(TypingWindow).where(TypingWindow.started_at >= since)
                      .order_by(TypingWindow.started_at)).all()
    by_user: dict[str, dict[float, bool]] = {}
    for r in rows:                                        # 同じ人の同じ10秒は、どれかで打っていれば「打っていた」
        slots = by_user.setdefault(r.user_id, {})
        t = _epoch(r.started_at)
        slots[t] = slots.get(t, False) or notifier.is_typing(r)

    logs = []
    for user_id, slots in by_user.items():
        for f in find_breaks(slots, _epoch(now)):
            b = db.scalar(select(Break).where(Break.user_id == user_id, Break.started_at == _dt(f.start)))
            if b is not None and b.status != "ongoing":
                continue                                  # 終わった休憩は作り直さない
            nid = _link(db, user_id, f.start)
            values = dict(ended_at=_dt(f.end) if f.end else None, minutes=f.minutes, status=f.status,
                          kind="after_notification" if nid else "self", notification_id=nid, updated_at=now)
            if b is None:
                b = Break(user_id=user_id, started_at=_dt(f.start), **values)
                db.add(b)
            else:
                for k, v in values.items():
                    setattr(b, k, v)
            if f.status != "ongoing":
                local = lambda e: datetime.fromtimestamp(e).strftime("%H:%M:%S")
                end = local(f.end) if f.end else "（計測停止）"
                who = f"通知#{nid}のあと" if nid else "自分から"
                logs.append(f"{user_id} {local(f.start)}〜{end}（{f.minutes}分、{who}）")
    db.flush()
    for user_id in by_user:
        link_surveys(db, user_id, now, since)
    db.commit()
    return logs


def link_surveys(db: Session, user_id: str, now: datetime, since: datetime) -> int:
    """
    休憩時の答え（アンケート）を、打鍵データから見つけた休憩と結び付ける。
    休憩時の質問には、休憩の最初に答えることが多いが、その時点ではまだ休憩の記録がない
    （休憩の記録ができるのは、休憩の基準の長さ（5分）がたってから）。そこで、休憩の記録ができたあとに結び付ける。
      ・まだ結び付いていない休憩時の答えが対象
      ・休憩の始まりの SURVEY_BEFORE_MIN 分前 〜 終わりの SURVEY_AFTER_MIN 分後 に答えたものを結び付ける
      ・候補が複数あれば、休憩の始まりに一番近いもの
    """
    answers = db.scalars(select(SurveyResponse).where(
        SurveyResponse.user_id == user_id, SurveyResponse.phase == "break",
        SurveyResponse.break_id.is_(None), SurveyResponse.answered_at >= since)).all()
    if not answers:
        return 0
    brks = db.scalars(select(Break).where(Break.user_id == user_id,
                                          Break.started_at >= since - timedelta(minutes=SURVEY_AFTER_MIN))).all()
    linked = 0
    for a in answers:
        cands = [b for b in brks
                 if b.started_at - timedelta(minutes=SURVEY_BEFORE_MIN) <= a.answered_at
                 <= (b.ended_at or now) + timedelta(minutes=SURVEY_AFTER_MIN)]
        if cands:
            a.break_id = min(cands, key=lambda b: abs((b.started_at - a.answered_at).total_seconds())).id
            linked += 1
    return linked


def rebuild(db: Session, user_id: Optional[str] = None) -> list[str]:
    """休憩の記録を消して、保存されている全部の打鍵データから作り直す（規則を変えたとき用）"""
    q = select(Break)
    if user_id:
        q = q.where(Break.user_id == user_id)
    for b in db.scalars(q).all():
        db.delete(b)
    # 休憩の番号が変わるので、休憩時の答えとの結び付きも外して、作り直したあとに結び付け直す
    q2 = select(SurveyResponse).where(SurveyResponse.phase == "break", SurveyResponse.break_id.is_not(None))
    if user_id:
        q2 = q2.where(SurveyResponse.user_id == user_id)
    for a in db.scalars(q2).all():
        a.break_id = None
    db.flush()
    return update_all(db, lookback_hours=24 * 365)