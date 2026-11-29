"""
通知の効果を、打鍵のデータ（typing_windows）から自動で判定する

通知を届けたあと、ユーザーが実際にどう行動したかを記録する。
  rested      : 通知のあと手が止まり、休憩とみなす長さ（NOTIFY_BREAK_MIN、初期値5分）以上休んだ
  short_pause : 手は止まったが、休憩とみなす長さより前に打ち始めた
  ignored     : 通知のあと一定時間（NOTIFY_FOLLOW_MIN、初期値5分）、打ち続けた
  pending     : まだ判定に必要なデータがそろっていない
  no_data     : 計測が止まったなどで、判定できなかった

あわせて、通知から手が止まるまでの時間（stop_after_sec）と、休んだ長さ（rest_minutes）を記録する。
時間の細かさは集計の区切り（10秒）単位。
10秒間の打鍵が2回以下（通知を見るときにトラックパッドに触れた程度）は、「打っていない」とみなす。
計測を止めていた時間（データの空きが2分を超える）は、休憩と数えない。
本人の回答（通知のリンクの「休憩した」「まだ大丈夫」）と見比べると、自己申告と実際の行動のずれも分かる。
"""

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

import notifier
from db import Notification, NotificationOutcome, TypingWindow, utcnow

WINDOW_SEC = 10
FOLLOW_MIN = float(os.getenv("NOTIFY_FOLLOW_MIN", 5))   # 通知のあと、手が止まるのを何分待つか
MAX_REST_MIN = 60                                       # 休憩の長さを追いかける最大
STALE_MIN = 2                                           # これ以上データが来なければ、計測が止まったとみなす
LOOKBACK_HOURS = 48


def _epoch(dt: datetime) -> float:
    return dt.replace(tzinfo=timezone.utc).timestamp()


def _dt(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).replace(tzinfo=None)


def judge(delivered: float, slots: dict[float, bool], now: float) -> dict:
    """
    delivered : 通知を届けた時刻（UNIX秒）
    slots     : {10秒の開始時刻: 打鍵があったか}（その時間の集計値があるものだけ）
    now       : 今の時刻（UNIX秒）
    """
    brk = notifier.BREAK_MIN * 60
    start = (int(delivered) // WINDOW_SEC) * WINDOW_SEC
    data_end = max(slots) + WINDOW_SEC if slots else start
    stale = now - data_end > STALE_MIN * 60
    res = {"outcome": "pending", "final": False, "stop_after_sec": None, "rest_minutes": None, "resumed_at": None}

    # 1. 手が止まった10秒を探す（集計値がない10秒も、打鍵なしとして扱う）
    stop = None
    w = start
    while w < data_end:
        if w - delivered > FOLLOW_MIN * 60:
            res.update(outcome="ignored", final=True)
            return res
        if not slots.get(w, False):
            stop = w
            break
        w += WINDOW_SEC
    if stop is None:
        if data_end - delivered >= FOLLOW_MIN * 60:
            res.update(outcome="ignored", final=True)
        elif stale:
            res.update(outcome="no_data", final=True)
        return res
    res["stop_after_sec"] = round(max(0.0, stop - delivered), 1)

    # 2. どれだけ休んだか（次に打った10秒まで）
    #    データの空きが STALE_MIN を超えたら、そこで判定をやめる（計測を止めていた時間は休憩と数えない）
    keys = sorted(k for k in slots if k > stop)
    w = stop
    while w < data_end:
        if slots.get(w, False):
            rest = w - stop
            res.update(outcome="rested" if rest >= brk else "short_pause", final=True,
                       rest_minutes=round(rest / 60, 2), resumed_at=w)
            return res
        if w not in slots:
            nxt = next((k for k in keys if k > w), None)
            if nxt is None or nxt - w > STALE_MIN * 60:
                rest = w - stop
                res.update(outcome="rested" if rest >= brk else "no_data", final=True, rest_minutes=round(rest / 60, 2))
                return res
        w += WINDOW_SEC
    rest = data_end - stop
    res["rest_minutes"] = round(rest / 60, 2)
    if rest >= MAX_REST_MIN * 60:
        res.update(outcome="rested", final=True)
    elif stale:
        res.update(outcome="rested" if rest >= brk else "no_data", final=True)
    elif rest >= brk:
        res.update(outcome="rested")          # 休憩中（まだ続いているので、長さは更新し続ける）
    return res


def reevaluate(db: Session, user_id: Optional[str] = None) -> list[str]:
    """判定の規則を変えたときに、記録済みの判定を消して判定し直す"""
    q = select(NotificationOutcome)
    if user_id:
        q = q.where(NotificationOutcome.user_id == user_id)
    for o in db.scalars(q).all():
        db.delete(o)
    db.flush()
    return evaluate_all(db, lookback_hours=24 * 365)


def evaluate_all(db: Session, now: Optional[datetime] = None, lookback_hours: float = LOOKBACK_HOURS) -> list[str]:
    """判定が確定していない通知を判定する。確定したものの説明を返す（ログ用）"""
    now = now or utcnow()
    logs = []
    notes = db.scalars(select(Notification).where(
        Notification.status == "delivered",
        Notification.delivered_at >= now - timedelta(hours=lookback_hours),
    )).all()
    for n in notes:
        o = db.get(NotificationOutcome, n.id)
        if o and o.final:
            continue
        d = _epoch(n.delivered_at)
        rows = db.scalars(select(TypingWindow).where(
            TypingWindow.user_id == n.user_id,
            TypingWindow.started_at >= _dt((int(d) // WINDOW_SEC) * WINDOW_SEC),
            TypingWindow.started_at <= n.delivered_at + timedelta(minutes=FOLLOW_MIN + MAX_REST_MIN),
        )).all()
        slots = {_epoch(r.started_at): notifier.is_typing(r) for r in rows}
        r = judge(d, slots, _epoch(now))
        if o is None:
            o = NotificationOutcome(notification_id=n.id, user_id=n.user_id, delivered_at=n.delivered_at)
            db.add(o)
        o.outcome, o.final = r["outcome"], r["final"]
        o.stop_after_sec, o.rest_minutes = r["stop_after_sec"], r["rest_minutes"]
        o.resumed_at = _dt(r["resumed_at"]) if r["resumed_at"] else None
        o.evaluated_at = now
        if r["final"]:
            label = {"rested": "休憩した", "short_pause": "少し手を止めただけ", "ignored": "打ち続けた",
                     "no_data": "判定できず"}[r["outcome"]]
            extra = ""
            if r["stop_after_sec"] is not None:
                extra = f"（通知から{r['stop_after_sec']:.0f}秒で手が止まり、{r['rest_minutes']}分）"
            logs.append(f"通知#{n.id}（{n.user_id}）：{label}{extra}")
            # 疲労度の通知の判定が確定したら、無視が続いていないか確かめて、しきい値を自動で調整する
            if n.kind == "fatigue" and r["outcome"] in ("ignored", "short_pause"):
                db.flush()
                changed = notifier.adjust_from_outcomes(db, n.user_id)
                if changed:
                    logs.append("しきい値を自動で上げた：" + changed)
    db.commit()
    return logs