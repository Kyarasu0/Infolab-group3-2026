"""
生データ（raw_chunks）から、10秒ごとの集計値（typing_windows）を作る

Raspberry Pi 側で10秒ごとに集計して送る仕組みができるまでの「つなぎ」。
作った集計値は、本番と同じ typing_windows 表に入るので、通知の判断はそのまま動く。

  ・時計に合わせて 0秒・10秒・20秒… で区切る
  ・その10秒の後のデータまで届いたら、その10秒を集計する（届き切るまで待つ）
  ・計測が終わった（15秒以上データが届かない）ら、最後の途中までの10秒も集計する
  ・一度集計した10秒は作り直さない（同じ機器・同じ開始時刻は1件だけ）
  ・どの検出方法で作ったかを extra に記録する（features.ALGO_VERSION）
  ・検出方法を変えたら reaggregate() で、過去の生データから作り直せる

打鍵の検出方法そのものは features.py にある。
"""

import json
import zlib
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import features
from db import RawChunk, TypingWindow, utcnow

WINDOW_SEC = 10
STALE_SEC = 15          # これ以上データが届かなければ、計測が終わったとみなす
PAD_SEC = 0.5           # 区切りの前後も少し読み込み、移動平均を途切れさせない
LOOKBACK_HOURS = 24     # 自動で集計する対象（直近この時間内に届いた計測）


def _epoch(dt: datetime) -> float:
    return dt.replace(tzinfo=timezone.utc).timestamp()


def _dt(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).replace(tzinfo=None)


def _load(db: Session, session_id: str, t_from: float, t_to: float):
    """t_from〜t_to（UNIX秒）にかかる生データを読み、各サンプルの時刻と x・y・z を返す"""
    rows = db.scalars(
        select(RawChunk).where(
            RawChunk.session_id == session_id,
            RawChunk.start_time >= _dt(t_from - 2),
            RawChunk.start_time < _dt(t_to),
        ).order_by(RawChunk.seq)
    ).all()
    ts, xyzs, rates = [], [], []
    for r in rows:
        d = json.loads(zlib.decompress(r.data))
        t = np.asarray(d["t"])
        ts.append(_epoch(r.start_time) + (t - t[0]))
        xyzs.append(np.column_stack([d["x"], d["y"], d["z"]]))
        rates.append(r.sample_rate_hz)
    if not ts:
        return None
    return np.concatenate(ts), np.vstack(xyzs), float(np.median(rates))


def _sessions(db: Session, where):
    return db.execute(
        select(RawChunk.session_id, RawChunk.user_id, RawChunk.device_id,
               func.min(RawChunk.start_time), func.max(RawChunk.start_time), func.max(RawChunk.received_at))
        .where(*where)
        .group_by(RawChunk.session_id, RawChunk.user_id, RawChunk.device_id)
    ).all()


def _aggregate_session(db: Session, now: datetime, sid, user_id, device_id, first, last, last_recv) -> list[str]:
    made = []
    stale = (now - last_recv).total_seconds() > STALE_SEC
    first_e, last_e = _epoch(first), _epoch(last)
    end_limit = last_e + 1.0 if stale else last_e     # 終わっていなければ、届き切った10秒まで
    w = (int(first_e) // WINDOW_SEC) * WINDOW_SEC
    existing = set(db.scalars(
        select(TypingWindow.started_at).where(
            TypingWindow.device_id == device_id,
            TypingWindow.started_at >= _dt(w), TypingWindow.started_at <= _dt(end_limit))
    ).all())
    while (w + WINDOW_SEC <= end_limit) or (stale and w < end_limit):
        if _dt(w) not in existing:
            loaded = _load(db, sid, w - PAD_SEC, w + WINDOW_SEC + PAD_SEC)
            v = features.window_values(*loaded, w, WINDOW_SEC) if loaded else None
            if v:
                coverage = v.pop("coverage")
                row = TypingWindow(
                    user_id=user_id, device_id=device_id, started_at=_dt(w), duration_sec=WINDOW_SEC,
                    magnitude=v.pop("magnitude"), noise_level=v.pop("noise_level"), **v,
                    extra={"source": "raw", "session_id": sid, "coverage": coverage, **features.params()},
                    received_at=now,
                )
                try:
                    with db.begin_nested():       # 同時に作られた場合の重複は飛ばす
                        db.add(row)
                    local = datetime.fromtimestamp(w).strftime("%H:%M:%S")
                    made.append(f"{user_id} {local}〜 打鍵{v['vib_count']}回")
                except IntegrityError:
                    pass
        w += WINDOW_SEC
    return made


def aggregate_all(db: Session, now: Optional[datetime] = None) -> list[str]:
    """まだ集計していない10秒を集計して typing_windows に入れる。作った10秒の説明を返す（ログ用）"""
    now = now or utcnow()
    made = []
    for s in _sessions(db, [RawChunk.received_at >= now - timedelta(hours=LOOKBACK_HOURS)]):
        made += _aggregate_session(db, now, *s)
    db.commit()
    return made


def reaggregate(db: Session, session_id: Optional[str] = None, user_id: Optional[str] = None) -> dict:
    """
    生データから作った集計値を消して、今の features.py の方法で作り直す。
    session_id・user_id を指定しなければ、保存されている全部の生データが対象。
    """
    where = []
    if session_id:
        where.append(RawChunk.session_id == session_id)
    if user_id:
        where.append(RawChunk.user_id == user_id)
    sessions = _sessions(db, where)
    now = utcnow()
    deleted = created = 0
    for sid, uid, did, first, last, last_recv in sessions:
        # この計測から作った集計値（extra.session_id が一致するもの）を消す
        rows = db.scalars(select(TypingWindow).where(
            TypingWindow.device_id == did,
            TypingWindow.started_at >= _dt((int(_epoch(first)) // WINDOW_SEC) * WINDOW_SEC),
            TypingWindow.started_at <= last + timedelta(seconds=WINDOW_SEC),
        )).all()
        for r in rows:
            if (r.extra or {}).get("source") == "raw" and (r.extra or {}).get("session_id") == sid:
                db.delete(r)
                deleted += 1
        db.flush()
        # 作り直す（計測が続いている場合は、届き切った10秒まで。残りは自動の集計が続ける）
        created += len(_aggregate_session(db, now, sid, uid, did, first, last, last_recv))
    db.commit()
    return {"sessions": len(sessions), "deleted": deleted, "created": created, **features.params()}
