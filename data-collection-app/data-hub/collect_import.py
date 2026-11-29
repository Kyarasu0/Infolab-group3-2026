"""
collect.py（計測担当：中西）の出力を Backend に取り込む

collect.py は Raspberry Pi の中だけで動き、5分ごとの特徴量を windows.csv に保存する。
export で作った zip（または windows.csv）をここにアップロードすると、5分の窓を collect_windows 表に保存し、
学習用アンケートの作業（work_sessions）と時刻で結び付けられるようになる。

  POST /api/v1/collect/upload?filename=export_kanato_xxx.zip     zip をそのまま送る（本文がファイルの中身）
  POST /api/v1/collect/upload?filename=windows.csv&user_id=kanato  windows.csv だけを送る場合は user_id が必要
  GET  /api/v1/collect/uploads                                    取り込みの記録
  GET  /api/v1/users/{user_id}/collect/windows                    取り込んだ5分の窓

送り方の例（Mac のターミナル）：
  curl -X POST --data-binary @export_kanato_20261129_120000.zip \\
       "http://localhost:8000/api/v1/collect/upload?filename=export_kanato_20261129_120000.zip"
  または  python upload_collect.py export_kanato_20261129_120000.zip

※ 利用者ID は zip の中のフォルダ名（collect.py start --name に入れた名前）。Backend に登録した利用者IDとそろえる
※ events.csv・生データ（raw/）は取り込まない（必要になったら追加する）
"""

import csv
import io
import json
import zipfile
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from db import CollectUpload, CollectWindow, SessionLocal, utcnow

router = APIRouter()
MAX_BYTES = 200 * 1024 * 1024        # 200MB まで（生データ入りの zip も受け取れるように）

# 作業ごとにまとめるときに、重なった時間で重み付き平均をとる値
MEAN_KEYS = ["speed", "speed_interval", "speed_cv", "strength_median_g", "strength_cv", "strength_top10_g",
             "interrupt_rate_per_min", "activity_ratio", "centroid_median_hz", "lowband_ratio_median",
             "quiet_noise_mg", "tilt_change_deg"]
# 合計する値（重なった割合の分だけ数える）
SUM_KEYS = ["n_events", "n_detected", "n_removed_amplitude", "n_removed_frequency", "n_removed_loud", "n_weak",
            "fifo_overflow"]


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _num(v: str):
    """windows.csv の値を数値に直す（空欄は None）"""
    if v is None or v == "":
        return None
    try:
        f = float(v)
        return int(f) if f.is_integer() and "." not in v else f
    except ValueError:
        return v


def _utc(s: str) -> datetime:
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:                      # タイムゾーンがなければ日本時間とみなす
        from datetime import timedelta
        dt = dt.replace(tzinfo=timezone(timedelta(hours=9)))
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _ms(dt: Optional[datetime]) -> Optional[int]:
    return None if dt is None else int(dt.replace(tzinfo=timezone.utc).timestamp() * 1000)


def parse_upload(data: bytes, filename: str, user_id: Optional[str]) -> tuple[dict[str, list[dict]], dict, list]:
    """zip または windows.csv から {利用者ID: [窓の行]} と meta.json、日付の一覧を取り出す"""
    rows: dict[str, list[dict]] = {}
    meta, days = {}, []
    if filename.lower().endswith(".zip"):
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise HTTPException(status_code=422, detail="zip として読めません")
        for name in z.namelist():
            parts = name.replace("\\", "/").split("/")
            if len(parts) >= 3 and parts[-1] == "windows.csv":          # 名前/日付/windows.csv
                uid = (user_id or parts[-3]).strip().lower()
                text = z.read(name).decode("utf-8-sig")
                rows.setdefault(uid, []).extend(csv.DictReader(io.StringIO(text)))
                days.append(parts[-2])
            elif parts[-1] == "meta.json":
                try:
                    meta[parts[-2]] = json.loads(z.read(name).decode("utf-8"))
                except ValueError:
                    pass
        if not rows:
            raise HTTPException(status_code=422, detail="zip の中に 名前/日付/windows.csv が見つかりません")
    elif filename.lower().endswith(".csv"):
        if not user_id:
            raise HTTPException(status_code=422, detail="windows.csv だけを送るときは user_id を指定してください")
        rows[user_id.strip().lower()] = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    else:
        raise HTTPException(status_code=422, detail="filename は .zip か .csv にしてください")
    return rows, meta, sorted(set(days))


@router.post("/api/v1/collect/upload")
async def upload_collect(request: Request, filename: str = Query(...), user_id: Optional[str] = None,
                         db: Session = Depends(get_db)):
    """collect.py の export の zip（または windows.csv）を取り込む。同じ窓は2回保存しない"""
    data = await request.body()
    if not data:
        raise HTTPException(status_code=422, detail="ファイルの中身が空です（curl の --data-binary @ファイル名 を確認）")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="ファイルが大きすぎます。export --no-raw で生データを除いてください")
    rows_by_user, meta, days = parse_upload(data, filename, user_id)
    results = []
    for uid, rows in rows_by_user.items():
        up = CollectUpload(user_id=uid, filename=filename, days=days, added=0, duplicates=0, meta=meta or None,
                           uploaded_at=utcnow())
        db.add(up)
        db.flush()
        bad = 0
        for r in rows:
            try:
                vals = {k: _num(v) for k, v in r.items() if k}
                w = CollectWindow(user_id=uid, window_start=_utc(r["window_start"]), window_end=_utc(r["window_end"]),
                                  coverage=vals.get("coverage"), samples=int(vals.get("samples") or 0),
                                  n_events=vals.get("n_events"), speed=vals.get("speed") if isinstance(vals.get("speed"), (int, float)) else None,
                                  values=vals, upload_id=up.id)
            except (KeyError, ValueError, TypeError):
                bad += 1
                continue
            try:
                with db.begin_nested():
                    db.add(w)
                up.added += 1
            except IntegrityError:
                up.duplicates += 1
        db.commit()
        results.append({"user_id": uid, "upload_id": up.id, "added": up.added, "duplicates": up.duplicates,
                        "skipped_rows": bad, "days": days})
    return {"results": results}


@router.get("/api/v1/collect/uploads")
def list_uploads(db: Session = Depends(get_db)):
    """取り込みの記録（新しい順）"""
    return [{"id": u.id, "user_id": u.user_id, "filename": u.filename, "days": u.days, "added": u.added,
             "duplicates": u.duplicates, "uploaded_at_ms": _ms(u.uploaded_at)}
            for u in db.scalars(select(CollectUpload).order_by(CollectUpload.uploaded_at.desc())).all()]


@router.get("/api/v1/users/{user_id}/collect/windows")
def list_windows(user_id: str, since_ms: Optional[int] = None, until_ms: Optional[int] = None,
                 limit: int = Query(default=500, ge=1, le=20000), db: Session = Depends(get_db)):
    """取り込んだ5分の窓（古い順）。values に windows.csv の1行すべてが入っている"""
    q = select(CollectWindow).where(CollectWindow.user_id == user_id.strip().lower())
    if since_ms is not None:
        q = q.where(CollectWindow.window_start >= datetime.fromtimestamp(since_ms / 1000, tz=timezone.utc).replace(tzinfo=None))
    if until_ms is not None:
        q = q.where(CollectWindow.window_start < datetime.fromtimestamp(until_ms / 1000, tz=timezone.utc).replace(tzinfo=None))
    return [{"window_start_ms": _ms(w.window_start), "window_end_ms": _ms(w.window_end), "values": w.values}
            for w in db.scalars(q.order_by(CollectWindow.window_start).limit(limit)).all()]


# ---------------- 学習用データ：作業ごとにまとめる ----------------
def session_features(db: Session, user_id: str, start: datetime, end: datetime) -> dict:
    """
    作業の時間（start〜end）に重なる5分の窓を集めてまとめる。
      windows  : 重なった窓それぞれ（重なった秒数・割合つき）
      summary  : 重なった秒数で重み付けした平均（MEAN_KEYS）と、重なった割合の分の合計（SUM_KEYS）
      coverage : 作業の時間のうち、計測データ（窓）があった割合
    """
    rows = db.scalars(select(CollectWindow).where(
        CollectWindow.user_id == user_id, CollectWindow.window_start < end, CollectWindow.window_end > start,
    ).order_by(CollectWindow.window_start)).all()
    windows, weights = [], []
    for w in rows:
        length = (w.window_end - w.window_start).total_seconds()
        ov = (min(end, w.window_end) - max(start, w.window_start)).total_seconds()
        if ov <= 0 or length <= 0:
            continue
        windows.append({"window_start_ms": _ms(w.window_start), "window_end_ms": _ms(w.window_end),
                        "overlap_sec": round(ov, 1), "overlap_ratio": round(ov / length, 3), "values": w.values})
        weights.append((w, ov, ov / length))
    summary = {}
    for k in MEAN_KEYS:
        pairs = [(w.values.get(k), ov * (w.coverage or 1)) for w, ov, _ in weights
                 if isinstance(w.values.get(k), (int, float))]
        tot = sum(p for _, p in pairs)
        summary[k] = round(sum(v * p for v, p in pairs) / tot, 5) if tot > 0 else None
    for k in SUM_KEYS:
        vals = [(w.values.get(k), r) for w, _, r in weights if isinstance(w.values.get(k), (int, float))]
        summary[k] = round(sum(v * r for v, r in vals), 1) if vals else None
    total = (end - start).total_seconds()
    covered = sum(ov * (w.coverage or 0) for w, ov, _ in weights)
    return {"windows": windows, "summary": summary,
            "coverage": round(covered / total, 3) if total > 0 else None}