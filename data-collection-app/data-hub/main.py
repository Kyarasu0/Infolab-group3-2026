"""
タイピング振動データの受信サーバ（Backend）

  - Raspberry Pi から10秒ごとの集計データを受け取って保存する
  - AI から推定結果（疲労度など）を受け取って保存する
  - 生データ（1秒ごと）から10秒ごとの集計値を作る（aggregator.py）
  - 通知が必要か定期的に判断し、通知する（判断のルールは notifier.py）
  - 通知のあと、実際に休んだかを打鍵のデータから判定する（outcomes.py）
  - 通知の前の休憩も含めて、すべての休憩を記録する（breaks.py）
  - 学習用アンケート（作業の記録）の Web アプリと API（survey.py・app.html、/app で開く）
  - 保存したデータを AI や画面から取り出せるようにする

起動:
    python main.py
    （または uvicorn main:app --host 0.0.0.0 --port 8000）

ブラウザで http://localhost:8000/docs を開くと API の仕様画面が出る。
"""

import asyncio
import os
import json
import zlib
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional, Union

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import aggregator
import breaks
import collect_import
import rest_control_by_Kyarasu  # 追加理由: 休憩中かの確認と、作業の再開の API を、サーバに載せるため
import calibration  # 計測の準備の合図を、画面に出すため
import predict_mode  # 学習モード / 予測モードの切り替えと、予測への送信
import notifier
import outcomes
import survey
from db import (Break, Device, Estimate, ThresholdChange, Notification, NotificationOutcome, RawChunk, SessionLocal, TypingWindow, User,
                init_db, utcnow)

init_db()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ms_to_dt(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).replace(tzinfo=None)


def dt_to_ms(dt: Optional[datetime]) -> Optional[int]:
    return None if dt is None else int(round(dt.replace(tzinfo=timezone.utc).timestamp() * 1000))


def _lower(v: str) -> str:
    return v.strip().lower()


# ------------------------------------------------------------
# 通知の判断を一定間隔で動かす
# ------------------------------------------------------------
# ------------------------------------------------------------
# 登録の確認（未登録の人・機器からのデータをどう扱うか）
#   REQUIRE_REGISTRATION=1 … 未登録・持ち主違いは 403 で拒否（本番用）
#   それ以外（初期値）    … 受け付けて、ターミナルに警告だけ出す（開発用）
# ※ raw_sender.py は 4xx が返ったデータを捨てるので、拒否は「なりすまし・設定ミスのデータを入れない」動き
# ------------------------------------------------------------
REQUIRE_REGISTRATION = os.getenv("REQUIRE_REGISTRATION", "0") == "1"
_warned: set = set()


def _check_sender(db: Session, user_id: str, device_id: Optional[str] = None) -> None:
    problems = []
    u = db.get(User, user_id)
    if u is None:
        problems.append(f"利用者 '{user_id}' は登録されていません")
    elif not u.active:
        problems.append(f"利用者 '{user_id}' は参加を終了しています")
    if device_id is not None:
        d = db.get(Device, device_id)
        if d is None:
            problems.append(f"機器 '{device_id}' は登録されていません")
        elif not d.active:
            problems.append(f"機器 '{device_id}' は使用を終了しています")
        elif d.user_id != user_id:
            problems.append(f"機器 '{device_id}' は '{d.user_id}' さんの機器です（送られてきた利用者は '{user_id}'）")
    if not problems:
        return
    if REQUIRE_REGISTRATION:
        raise HTTPException(status_code=403, detail="、".join(problems))
    key = (user_id, device_id)
    if key not in _warned:                       # 同じ組み合わせの警告は1回だけ
        _warned.add(key)
        print("【注意】" + "、".join(problems) + "（REQUIRE_REGISTRATION=1 なら拒否されます）", flush=True)


def _run_notifier_once():
    db = SessionLocal()
    try:
        # 1. 生データから10秒ごとの集計値を作る（Raspberry Pi 側で集計するまでのつなぎ）
        made = aggregator.aggregate_all(db)
        if made:
            print("集計：" + "、".join(made), flush=True)
        # 2. 集計値・推定結果をもとに、通知が必要か判断する
        if notifier.ENABLED:
            notifier.evaluate_all(db)
        # 3. 届けた通知のあと、実際に休んだかを判定する
        for line in outcomes.evaluate_all(db):
            print("通知の効果：" + line, flush=True)
        # 4. 通知の前の休憩も含めて、すべての休憩を記録する
        for line in breaks.update_all(db):
            print("休憩：" + line, flush=True)
        # 5. 作業終了を押し忘れた作業を、自動で終了扱いにする
        for line in survey.auto_close(db):
            print("作業の記録：" + line, flush=True)
    finally:
        db.close()


async def _notifier_loop():
    while True:
        try:
            await asyncio.to_thread(_run_notifier_once)
        except Exception as e:  # 判断でエラーが出ても、受信は止めない
            print("通知の判断でエラー:", repr(e), flush=True)
        await asyncio.sleep(notifier.CHECK_SEC)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_notifier_loop())
    print(f"通知の判断を開始（{notifier.CHECK_SEC:.0f}秒ごと / Discord: "
          f"{'あり' if notifier.DISCORD_WEBHOOK_URL else 'なし（ターミナルに表示）'}）", flush=True)
    print("未登録の利用者・機器：" + ("拒否する（REQUIRE_REGISTRATION=1）" if REQUIRE_REGISTRATION else "受け付けて警告だけ出す"), flush=True)
    print("自動の通知：" + ("出す" if notifier.ENABLED else "出さない（NOTIFY_ENABLED=0：学習用データを集める設定）"), flush=True)
    yield
    task.cancel()


class UTF8JSONResponse(JSONResponse):
    """日本語が文字化けしないように、文字の形式（UTF-8）をブラウザに伝える"""
    media_type = "application/json; charset=utf-8"


app = FastAPI(title="Typing Vibration Backend", version="0.10.0", lifespan=lifespan,
              default_response_class=UTF8JSONResponse)
app.include_router(survey.router)          # 学習用アンケート（作業の記録）の API
app.include_router(collect_import.router)  # collect.py（中西）の出力の取り込み
app.include_router(rest_control_by_Kyarasu.router)  # 追加理由: 画面の「作業を再開する」ボタンが呼ぶ API を、登録するため
app.include_router(calibration.router)  # 計測の準備（キャリブレーション）の段階を、画面に返す
app.include_router(predict_mode.router)  # 学習モード / 予測モードの切り替え


@app.get("/app", response_class=HTMLResponse, include_in_schema=False)
def survey_app():
    """学習用アンケートの Web アプリ（スマホ・PC のブラウザで開く）"""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.html")
    with open(path, encoding="utf-8") as f:
        return f.read()


@app.get("/health")
def health():
    return {"status": "ok"}


# ------------------------------------------------------------
# 1. 計測データ（Raspberry Pi → Backend）
# ------------------------------------------------------------
class WindowIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1, max_length=32, description="利用者ID")
    device_id: str = Field(min_length=1, max_length=32, description="機器ID（例: pi-01）")
    started_at_ms: int = Field(gt=0, description="計測開始時刻（UNIX時間・ミリ秒・UTC）")
    duration_sec: float = Field(gt=0, le=600, description="集計時間（秒）")
    vib_per_sec: float = Field(ge=0, description="1秒あたりの振動の数（打鍵数の約1.3倍）")
    vib_count: Optional[int] = Field(default=None, ge=0, description="集計時間内の振動の回数（任意）")
    magnitude: float = Field(ge=0, description="振動の強さの代表値")
    noise_level: float = Field(ge=0, description="静止時のノイズ")
    spectral_centroid_hz: Optional[float] = Field(default=None, ge=0, le=400, description="スペクトル重心（任意）")
    peak_freq_hz: Optional[float] = Field(default=None, ge=0, le=400, description="ピーク周波数（任意）")
    extra: Optional[dict[str, Any]] = Field(default=None, description="試験的な項目（任意）")

    @field_validator("user_id", "device_id")
    @classmethod
    def to_lower(cls, v: str) -> str:  # IDは小文字にそろえる
        return _lower(v)


class WindowsIn(BaseModel):
    records: list[WindowIn] = Field(min_length=1, max_length=1000)


class SaveResult(BaseModel):
    saved: int
    duplicates: int


class WindowOut(BaseModel):
    user_id: str
    device_id: str
    started_at_ms: int
    duration_sec: float
    vib_per_sec: float
    vib_count: Optional[int]
    magnitude: float
    noise_level: float
    spectral_centroid_hz: Optional[float]
    peak_freq_hz: Optional[float]
    extra: Optional[dict[str, Any]]


def _save_unique(db: Session, rows: list, exists_fn) -> SaveResult:
    saved = duplicates = 0
    for row in rows:
        if exists_fn(row):
            duplicates += 1
            continue
        try:
            with db.begin_nested():
                db.add(row)
            saved += 1
        except IntegrityError:
            duplicates += 1
    db.commit()
    return SaveResult(saved=saved, duplicates=duplicates)


@app.post("/api/v1/windows", response_model=SaveResult)
def receive_windows(body: WindowsIn, db: Session = Depends(get_db)):
    """Raspberry Pi から集計データを受け取って保存する。
    同じ device_id と started_at_ms のデータは保存せず、duplicates に数える。"""
    for pair in {(r.user_id, r.device_id) for r in body.records}:
        _check_sender(db, *pair)
    now = utcnow()
    seen, rows = set(), []
    for r in body.records:
        key = (r.device_id, r.started_at_ms)
        if key in seen:
            continue
        seen.add(key)
        rows.append(TypingWindow(
            user_id=r.user_id, device_id=r.device_id, started_at=ms_to_dt(r.started_at_ms),
            duration_sec=r.duration_sec, vib_per_sec=r.vib_per_sec, vib_count=r.vib_count,
            magnitude=r.magnitude, noise_level=r.noise_level,
            spectral_centroid_hz=r.spectral_centroid_hz, peak_freq_hz=r.peak_freq_hz,
            extra=r.extra, received_at=now,
        ))
    res = _save_unique(db, rows, lambda w: db.scalar(select(TypingWindow.id).where(
        TypingWindow.device_id == w.device_id, TypingWindow.started_at == w.started_at)))
    res.duplicates += len(body.records) - len(rows)
    return res


@app.get("/api/v1/users/{user_id}/windows", response_model=list[WindowOut])
def list_windows(
    user_id: str,
    since_ms: Optional[int] = Query(default=None, description="この時刻以降（UNIX時間・ミリ秒）"),
    until_ms: Optional[int] = Query(default=None, description="この時刻より前（UNIX時間・ミリ秒）"),
    limit: int = Query(default=1000, ge=1, le=10000),
    db: Session = Depends(get_db),
):
    """個人ごとの計測データを時刻順に取り出す（AI 側で使う）"""
    user_id = _lower(user_id)
    q = select(TypingWindow).where(TypingWindow.user_id == user_id)
    if since_ms is not None:
        q = q.where(TypingWindow.started_at >= ms_to_dt(since_ms))
    if until_ms is not None:
        q = q.where(TypingWindow.started_at < ms_to_dt(until_ms))
    rows = db.scalars(q.order_by(TypingWindow.started_at).limit(limit)).all()
    if not rows and since_ms is None and until_ms is None:
        raise HTTPException(status_code=404, detail=f"user_id '{user_id}' のデータはまだありません")
    return [
        WindowOut(
            user_id=r.user_id, device_id=r.device_id, started_at_ms=dt_to_ms(r.started_at),
            duration_sec=r.duration_sec, vib_per_sec=r.vib_per_sec, vib_count=r.vib_count,
            magnitude=r.magnitude, noise_level=r.noise_level,
            spectral_centroid_hz=r.spectral_centroid_hz, peak_freq_hz=r.peak_freq_hz, extra=r.extra,
        )
        for r in rows
    ]


@app.get("/api/v1/users")
def list_users(db: Session = Depends(get_db)):
    """登録された利用者と、データだけ届いている未登録の利用者。機器と、最後にデータが届いた時刻つき"""
    last = dict(db.execute(select(TypingWindow.user_id, func.max(TypingWindow.started_at))
                           .group_by(TypingWindow.user_id)).all())
    devices = {}
    for d in db.scalars(select(Device)).all():
        devices.setdefault(d.user_id, []).append(d.device_id)
    out = []
    for u in db.scalars(select(User).order_by(User.user_id)).all():
        out.append({"user_id": u.user_id, "registered": True, "display_name": u.display_name, "active": u.active,
                    "devices": devices.get(u.user_id, []), "last_started_at_ms": dt_to_ms(last.get(u.user_id))})
    registered = {o["user_id"] for o in out}
    for uid, t in sorted(last.items()):
        if uid not in registered:
            out.append({"user_id": uid, "registered": False, "display_name": None, "active": None,
                        "devices": [], "last_started_at_ms": dt_to_ms(t)})
    return out


# ------------------------------------------------------------
# 利用者・機器の登録（/docs から登録できる。同じIDで送り直すと上書き）
# ------------------------------------------------------------
class UserIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1, max_length=32, description="利用者ID（例：hayashi）")
    display_name: Optional[str] = Field(default=None, max_length=64, description="表示名（任意）")
    active: bool = Field(default=True, description="実験に参加中か（false で受け付けを止める）")
    note: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("user_id")
    @classmethod
    def to_lower(cls, v: str) -> str:
        return _lower(v)


class DeviceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(min_length=1, max_length=64, description="機器ID（例：pi-01）")
    user_id: str = Field(min_length=1, max_length=32, description="この機器を使う利用者ID（先に登録が必要）")
    keyboard: Optional[str] = Field(default=None, max_length=64, description="例：MacBook Air 13（内蔵）")
    sensor_model: Optional[str] = Field(default="ADXL345", max_length=32)
    sensor_position: Optional[str] = Field(default=None, max_length=64, description="例：ヒンジ側中央")
    active: bool = Field(default=True, description="使用中か（false で受け付けを止める）")
    note: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("user_id", "device_id")
    @classmethod
    def to_lower(cls, v: str) -> str:
        return _lower(v)


def _upsert(db: Session, model, key: str, body: BaseModel):
    """新しければ登録、あれば上書き。上書きのときは、送られてきた項目だけを書き換える"""
    now = utcnow()
    row = db.get(model, key)
    if row is None:
        row = model(**body.model_dump(), created_at=now, updated_at=now)
        db.add(row)
    else:
        for k, v in body.model_dump(exclude_unset=True).items():
            setattr(row, k, v)
        row.updated_at = now
    db.commit()
    return row


@app.post("/api/v1/users")
def register_user(body: UserIn, db: Session = Depends(get_db)):
    """利用者を登録する。同じ user_id なら、送った項目だけ上書き（例：{"user_id":"hayashi","active":false} で参加終了）"""
    u = _upsert(db, User, body.user_id, body)
    return {"user_id": u.user_id, "display_name": u.display_name, "active": u.active, "note": u.note}


@app.post("/api/v1/devices")
def register_device(body: DeviceIn, db: Session = Depends(get_db)):
    """機器を登録する。同じ device_id なら、送った項目だけ上書き。持ち主の利用者は先に登録しておく"""
    if db.get(User, body.user_id) is None:
        raise HTTPException(status_code=404, detail=f"利用者 '{body.user_id}' が登録されていません。先に POST /api/v1/users で登録してください")
    d = _upsert(db, Device, body.device_id, body)
    return {k: getattr(d, k) for k in ("device_id", "user_id", "keyboard", "sensor_model", "sensor_position", "active", "note")}


@app.get("/api/v1/devices")
def list_devices(db: Session = Depends(get_db)):
    """登録された機器の一覧"""
    return [{k: getattr(d, k) for k in ("device_id", "user_id", "keyboard", "sensor_model", "sensor_position", "active", "note")}
            for d in db.scalars(select(Device).order_by(Device.device_id)).all()]


# ------------------------------------------------------------
# 2. 推定結果（AI → Backend）
# ------------------------------------------------------------
class EstimateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1, max_length=32, description="利用者ID")
    estimated_at_ms: int = Field(gt=0, description="いつの時点の推定か（UNIX時間・ミリ秒・UTC）")
    fatigue: float = Field(ge=0, le=1, description="疲労度（0〜1）")
    stress: Optional[float] = Field(default=None, ge=0, le=1, description="ストレス度（0〜1、任意）")
    model: Literal["personal", "common"] = Field(description="個人モデルか共通モデルか")

    @field_validator("user_id")
    @classmethod
    def to_lower(cls, v: str) -> str:
        return _lower(v)


class EstimatesIn(BaseModel):
    records: list[EstimateIn] = Field(min_length=1, max_length=1000)


class EstimateOut(BaseModel):
    user_id: str
    estimated_at_ms: int
    fatigue: float
    stress: Optional[float]
    model: str


@app.post("/api/v1/estimates", response_model=SaveResult)
def receive_estimates(body: EstimatesIn, db: Session = Depends(get_db)):
    """AI から推定結果を受け取って保存する。同じ user_id と estimated_at_ms は1件として扱う。"""
    for uid in {r.user_id for r in body.records}:
        _check_sender(db, uid)
    now = utcnow()
    rows = [Estimate(user_id=r.user_id, estimated_at=ms_to_dt(r.estimated_at_ms), fatigue=r.fatigue,
                     stress=r.stress, model=r.model, received_at=now) for r in body.records]
    return _save_unique(db, rows, lambda e: db.scalar(select(Estimate.id).where(
        Estimate.user_id == e.user_id, Estimate.estimated_at == e.estimated_at)))


@app.get("/api/v1/users/{user_id}/estimates", response_model=list[EstimateOut])
def list_estimates(user_id: str, limit: int = Query(default=100, ge=1, le=10000), db: Session = Depends(get_db)):
    """推定結果を新しい順に取り出す"""
    rows = db.scalars(select(Estimate).where(Estimate.user_id == _lower(user_id))
                      .order_by(Estimate.estimated_at.desc()).limit(limit)).all()
    return [EstimateOut(user_id=r.user_id, estimated_at_ms=dt_to_ms(r.estimated_at), fatigue=r.fatigue,
                        stress=r.stress, model=r.model) for r in rows]



# ------------------------------------------------------------
# 4. 生データ（Raspberry Pi → Backend、中西くんの raw_sender.py の形式）
#    1秒分（約800サンプル）を1件として受け取り、1行にまとめて保存する
# ------------------------------------------------------------
class RawIn(BaseModel):
    # 項目が増えても受け取れるように、知らない項目は無視する（4xx で捨てられるのを防ぐ）
    model_config = ConfigDict(extra="ignore")

    type: Literal["raw_accel"]
    version: Literal[1]
    device_id: str = Field(min_length=1, max_length=64)
    user_id: str = Field(min_length=1, max_length=32)
    session_id: str = Field(min_length=1, max_length=128)
    seq: int = Field(ge=0)
    first_index: int = Field(ge=0)
    start_time: datetime = Field(description="最初のサンプルの時刻（タイムゾーン付き。例 2026-11-15T17:49:42.326+09:00）")
    sample_rate_hz: float = Field(gt=0, le=4000)
    range_g: int
    unit: Literal["g"]
    count: int = Field(ge=1, le=20000)
    fifo_overflow: int = Field(ge=0)
    t: list[float]
    x: list[float]
    y: list[float]
    z: list[float]

    @field_validator("user_id", "device_id")
    @classmethod
    def to_lower(cls, v: str) -> str:
        return _lower(v)

    @field_validator("start_time")
    @classmethod
    def need_tz(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("タイムゾーン（+09:00 など）を付けてください")
        return v

    @model_validator(mode="after")
    def same_length(self):
        for k in ("t", "x", "y", "z"):
            if len(getattr(self, k)) != self.count:
                raise ValueError(f"{k} の長さ（{len(getattr(self, k))}）が count（{self.count}）と違います")
        return self


@app.post("/api/v1/raw", response_model=SaveResult)
def receive_raw(body: RawIn, db: Session = Depends(get_db)):
    """1秒分の生データを受け取る。同じ session_id と seq は1件として扱う（再送しても二重にならない）"""
    _check_sender(db, body.user_id, body.device_id)
    exists = db.scalar(select(RawChunk.id).where(RawChunk.session_id == body.session_id, RawChunk.seq == body.seq))
    if exists:
        return SaveResult(saved=0, duplicates=1)
    blob = zlib.compress(json.dumps({"t": body.t, "x": body.x, "y": body.y, "z": body.z},
                                    separators=(",", ":")).encode())
    row = RawChunk(
        user_id=body.user_id, device_id=body.device_id, session_id=body.session_id, seq=body.seq,
        first_index=body.first_index, start_time=body.start_time.astimezone(timezone.utc).replace(tzinfo=None),
        sample_rate_hz=body.sample_rate_hz, range_g=body.range_g, count=body.count,
        fifo_overflow=body.fifo_overflow, data=blob, received_at=utcnow(),
    )
    res = _save_unique(db, [row], lambda r: None)
    return res


@app.get("/api/v1/raw/sessions")
def list_raw_sessions(user_id: Optional[str] = None, db: Session = Depends(get_db)):
    """生データの計測（セッション）の一覧。件数・期間・取りこぼしの有無が分かる"""
    q = select(
        RawChunk.session_id, RawChunk.user_id, RawChunk.device_id,
        func.count(RawChunk.id), func.min(RawChunk.seq), func.max(RawChunk.seq),
        func.min(RawChunk.start_time), func.max(RawChunk.start_time),
        func.sum(RawChunk.count), func.sum(RawChunk.fifo_overflow),
    ).group_by(RawChunk.session_id, RawChunk.user_id, RawChunk.device_id)
    if user_id:
        q = q.where(RawChunk.user_id == _lower(user_id))
    out = []
    for sid, uid, did, n, smin, smax, tmin, tmax, samples, ov in db.execute(q.order_by(func.min(RawChunk.start_time))):
        out.append({
            "session_id": sid, "user_id": uid, "device_id": did,
            "chunks": n, "missing_seq": (smax - smin + 1) - n,   # 0 なら抜けなし
            "first_start_ms": dt_to_ms(tmin), "last_start_ms": dt_to_ms(tmax),
            "samples": int(samples or 0), "fifo_overflow": int(ov or 0),
        })
    return out


@app.post("/api/v1/raw/reaggregate")
def reaggregate_raw(session_id: Optional[str] = None, user_id: Optional[str] = None, db: Session = Depends(get_db)):
    """生データから作った集計値を、今の features.py の検出方法で作り直す。
    features.py を差し替えたあとに使う。指定しなければ、保存されている全部の生データが対象。"""
    return aggregator.reaggregate(db, session_id=session_id, user_id=_lower(user_id) if user_id else None)


@app.get("/api/v1/raw/{session_id}/{seq}")
def get_raw_chunk(session_id: str, seq: int, db: Session = Depends(get_db)):
    """1秒分の生データを、送られてきたときと同じ形で取り出す（AI 側・解析用）"""
    r = db.scalar(select(RawChunk).where(RawChunk.session_id == session_id, RawChunk.seq == seq))
    if r is None:
        raise HTTPException(status_code=404, detail="データが見つかりません")
    arrays = json.loads(zlib.decompress(r.data))
    return {
        "type": "raw_accel", "version": 1, "device_id": r.device_id, "user_id": r.user_id,
        "session_id": r.session_id, "seq": r.seq, "first_index": r.first_index,
        "start_time_ms": dt_to_ms(r.start_time), "sample_rate_hz": r.sample_rate_hz,
        "range_g": r.range_g, "unit": "g", "count": r.count, "fifo_overflow": r.fifo_overflow, **arrays,
    }


# ------------------------------------------------------------
# 3. 作業の状態と通知
# ------------------------------------------------------------
@app.get("/api/v1/users/{user_id}/status")
def user_status(user_id: str, db: Session = Depends(get_db)):
    """今の作業の状態（休憩中か、連続作業時間、最新の疲労度、しきい値）"""
    user_id = _lower(user_id)
    st = notifier.work_status(db, user_id, utcnow())
    latest = db.scalar(select(Estimate).where(Estimate.user_id == user_id)
                       .order_by(Estimate.estimated_at.desc()))
    return {
        "user_id": user_id,
        "has_recent_data": st is not None,
        "on_break": st.on_break if st else None,
        "work_minutes": round(st.work_minutes, 1) if st else None,
        "latest_fatigue": latest.fatigue if latest else None,
        "threshold": notifier.get_threshold(db, user_id),
    }


@app.get("/api/v1/users/{user_id}/notifications")
def list_notifications(user_id: str, limit: int = Query(default=50, ge=1, le=1000), db: Session = Depends(get_db)):
    """通知の記録を新しい順に取り出す"""
    rows = db.scalars(select(Notification).where(Notification.user_id == _lower(user_id))
                      .order_by(Notification.decided_at.desc()).limit(limit)).all()
    return [{
        "id": n.id, "kind": n.kind, "status": n.status, "fatigue": n.fatigue, "threshold": n.threshold,
        "work_minutes": None if n.work_minutes is None else round(n.work_minutes, 1),
        "decided_at_ms": dt_to_ms(n.decided_at), "delivered_at_ms": dt_to_ms(n.delivered_at),
        "feedback": n.feedback, "feedback_at_ms": dt_to_ms(n.feedback_at),
    } for n in rows]


@app.get("/api/v1/users/{user_id}/notification_outcomes")
def list_notification_outcomes(user_id: str, db: Session = Depends(get_db)):
    """通知ごとに、実際の行動（打鍵のデータから判定）と、本人の回答を並べて返す。最後にまとめも付ける"""
    user_id = _lower(user_id)
    notes = db.scalars(select(Notification).where(Notification.user_id == user_id, Notification.status == "delivered")
                       .order_by(Notification.delivered_at)).all()
    items, counts = [], {}
    for n in notes:
        o = db.get(NotificationOutcome, n.id)
        outcome = o.outcome if o else "pending"
        counts[outcome] = counts.get(outcome, 0) + 1
        items.append({
            "id": n.id, "kind": n.kind, "delivered_at_ms": dt_to_ms(n.delivered_at),
            "work_minutes": None if n.work_minutes is None else round(n.work_minutes, 1),
            "outcome": outcome, "final": bool(o.final) if o else False,
            "stop_after_sec": o.stop_after_sec if o else None,
            "rest_minutes": o.rest_minutes if o else None,
            "feedback": n.feedback,          # 本人の回答（rested / not_yet / null）
        })
    finals = [i for i in items if i["final"] and i["outcome"] != "no_data"]
    stops = [i["stop_after_sec"] for i in finals if i["stop_after_sec"] is not None]
    summary = {
        "notifications": len(items), "counts": counts,
        "rested_rate": round(sum(i["outcome"] == "rested" for i in finals) / len(finals), 2) if finals else None,
        "median_stop_after_sec": sorted(stops)[len(stops) // 2] if stops else None,
    }
    return {"summary": summary, "items": items}


@app.post("/api/v1/notification_outcomes/reevaluate")
def reevaluate_outcomes(user_id: Optional[str] = None, db: Session = Depends(get_db)):
    """通知の効果を、今の判定の規則で判定し直す（規則を変えたあとに使う）"""
    return {"results": outcomes.reevaluate(db, user_id=_lower(user_id) if user_id else None)}


@app.get("/api/v1/users/{user_id}/breaks")
def list_breaks(user_id: str, limit: int = Query(default=200, ge=1, le=5000), db: Session = Depends(get_db)):
    """休憩の一覧（新しい順）と、通知のあと・自分から別のまとめ"""
    user_id = _lower(user_id)
    rows = db.scalars(select(Break).where(Break.user_id == user_id)
                      .order_by(Break.started_at.desc()).limit(limit)).all()
    items = [{"id": b.id, "started_at_ms": dt_to_ms(b.started_at), "ended_at_ms": dt_to_ms(b.ended_at),
              "minutes": b.minutes, "status": b.status, "kind": b.kind, "notification_id": b.notification_id}
             for b in rows]
    summary = {}
    for kind in ("after_notification", "self"):
        ms = [i["minutes"] for i in items if i["kind"] == kind and i["status"] != "ongoing"]
        summary[kind] = {"count": len(ms), "total_minutes": round(sum(ms), 1),
                         "average_minutes": round(sum(ms) / len(ms), 1) if ms else None}
    return {"summary": summary, "items": items}


@app.post("/api/v1/breaks/rebuild")
def rebuild_breaks(user_id: Optional[str] = None, db: Session = Depends(get_db)):
    """休憩の記録を、保存されている全部の打鍵データから作り直す（休憩の決まりを変えたあとに使う）"""
    return {"results": breaks.rebuild(db, user_id=_lower(user_id) if user_id else None)}


@app.get("/api/v1/users/{user_id}/threshold")
def user_threshold(user_id: str, db: Session = Depends(get_db)):
    """今の疲労度のしきい値と、変更の履歴（新しい順）"""
    user_id = _lower(user_id)
    rows = db.scalars(select(ThresholdChange).where(ThresholdChange.user_id == user_id)
                      .order_by(ThresholdChange.changed_at.desc())).all()
    return {
        "user_id": user_id, "threshold": notifier.get_threshold(db, user_id), "default": notifier.THRESHOLD_DEFAULT,
        "history": [{"changed_at_ms": dt_to_ms(c.changed_at), "old": c.old_threshold, "new": c.new_threshold,
                     "reason": c.reason, "notification_id": c.notification_id} for c in rows],
    }


AI_COOLDOWN_MIN = float(os.getenv("NOTIFY_AI_COOLDOWN_MIN", 20))   # AI からの通知の間隔（これより短い間隔の通知は出さない）
STATE_MESSAGES = {
    "fatigue": "疲れがたまっているようです。少し休憩しましょう。",
    "stress": "ストレスがたまっているようです。少し手を止めて、休憩しましょう。",
    "both": "疲れとストレスがたまっているようです。少し休憩しましょう。",
}


class NotifyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str = Field(min_length=1, max_length=32)
    message: Optional[str] = Field(default=None, max_length=1000, description="通知の文面（省略すると、state に合った決まった文面）")
    fatigue: Optional[float] = Field(default=None, ge=0, le=1, description="推定した疲労度（記録用・任意）")
    stress: Optional[float] = Field(default=None, ge=0, le=1, description="推定したストレス度（記録用・任意）")
    state: Optional[Literal["fatigue", "stress", "both"]] = Field(default=None, description="ML が判定した状態（/api/predict の state）")
    subtype: Optional[Union[int, str]] = Field(default=None, description="ML が判定したサブタイプ（記録用・任意）")
    session_id: Optional[int] = Field(default=None, description="予測に使った窓の作業の番号（/api/predict/windows で受け取ったもの）")
    window_end: Optional[str] = Field(default=None, max_length=40, description="予測に使った窓の終わりの時刻（記録用・任意）")
    force: bool = Field(default=False, description="true なら、作業中か・前の通知からの間隔を確かめずに出す（試験用）")

    @field_validator("user_id")
    @classmethod
    def to_lower(cls, v: str) -> str:
        return _lower(v)


def _why_not_notify(db: Session, body: NotifyIn, now: datetime) -> Optional[str]:
    """通知を出さない理由（出してよいなら None）"""
    from db import WorkSession
    active = db.scalars(select(WorkSession).where(WorkSession.user_id == body.user_id, WorkSession.status == "active")).first()
    if active is None:
        return "作業中ではありません"
    if body.session_id is not None and body.session_id != active.id:
        return "予測に使った作業は、もう終わっています"
    if rest_control_by_Kyarasu.is_resting_by_Kyarasu(active.id):
        return "休憩中です"
    last = db.scalars(select(Notification).where(Notification.user_id == body.user_id, Notification.kind == "ai",
                                                 Notification.status == "delivered")
                      .order_by(Notification.delivered_at.desc())).first()
    if last and last.delivered_at and now - last.delivered_at < timedelta(minutes=AI_COOLDOWN_MIN):
        return f"前の通知から {AI_COOLDOWN_MIN:g} 分たっていません"
    return None


@app.post("/api/v1/notify")
def notify_now(body: NotifyIn, db: Session = Depends(get_db)):
    """AI（川野）から、今すぐ通知を出す。通知の記録・リンク（休憩する／まだ大丈夫）・通知の効果の判定は、ほかの通知と同じ。
    自動の通知を止めている（NOTIFY_ENABLED=0）ときも、このAPIからの通知は出る。
    ただし、作業中でない・休憩中・前の AI の通知から NOTIFY_AI_COOLDOWN_MIN 分（既定 20）たっていないときは出さず、
    delivered: false と理由を返す（force: true なら、確かめずに出す）"""
    now = utcnow()
    reason = None if body.force else _why_not_notify(db, body, now)
    if reason:
        print(f"[notify] {body.user_id}: 通知を出しませんでした（{reason}）", flush=True)
        return {"delivered": False, "reason": reason}
    msg = body.message or STATE_MESSAGES.get(body.state or "fatigue")
    if body.fatigue is not None:
        msg += f"（推定した疲労度 {body.fatigue:.2f}）"
    n = Notification(user_id=body.user_id, kind="ai", status="delivered", fatigue=body.fatigue,
                     message=msg, decided_at=now, delivered_at=now)
    db.add(n)
    db.commit()
    notifier.send(f"【{body.user_id}さん】{msg}", notifier.feedback_links(n))
    return {"delivered": True, "notification_id": n.id, "delivered_at_ms": dt_to_ms(n.delivered_at)}


@app.get("/feedback/{notification_id}/{response}", response_class=HTMLResponse)
def feedback(notification_id: int, response: Literal["rested", "not_yet"], db: Session = Depends(get_db)):
    """通知のリンクから押される。「まだ大丈夫」なら、その人のしきい値を少し上げる"""
    try:
        n, threshold, recorded = notifier.apply_feedback(db, notification_id, response)
    except KeyError:
        return _page("通知が見つかりません", "リンクが古いか、間違っている可能性があります。", status_code=404)
    label = {"rested": "休憩した", "not_yet": "まだ大丈夫"}[n.feedback]
    note = f"{n.user_id}さんの現在のしきい値: {threshold:.2f}"
    if recorded:
        return _page("記録しました", f"「{label}」として記録しました。", note)
    answered = n.feedback_at.replace(tzinfo=timezone.utc).astimezone().strftime("%H:%M")
    return _page("回答済みです", f"この通知には、{answered}に「{label}」と回答済みです。<br>回答は最初の1回だけ記録されます。", note)


def _page(title: str, body: str, note: str = "", status_code: int = 200) -> HTMLResponse:
    html = f"""<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>
<body style="font-family:sans-serif;padding:2em;line-height:1.8">
<h2>{title}</h2><p>{body}</p><p style="color:#666">{note}</p></body></html>"""
    return HTMLResponse(html, status_code=status_code)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)