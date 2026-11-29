"""
データベースの設定とテーブル定義

環境変数 DATABASE_URL で接続先を指定する。未指定なら SQLite (typing.db) を使う。
MySQL の例: mysql+pymysql://user:password@localhost:3306/typing
"""

import os
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    JSON, BigInteger, Boolean, DateTime, Float, Integer, LargeBinary, String, Text, UniqueConstraint, create_engine,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./typing.db")
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False)

# MySQL ではミリ秒まで保存する（DATETIME(3)）。時刻はすべて UTC で保存する
DT = DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql")
ID = BigInteger().with_variant(Integer, "sqlite")


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ------------------------------------------------------------
# 1. 計測データ（Raspberry Pi → Backend、10秒ごとに1行）
# ------------------------------------------------------------
class TypingWindow(Base):
    __tablename__ = "typing_windows"
    __table_args__ = (UniqueConstraint("device_id", "started_at", name="uq_device_started"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    device_id: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[datetime] = mapped_column(DT, index=True)
    duration_sec: Mapped[float] = mapped_column(Float)
    vib_per_sec: Mapped[float] = mapped_column(Float)
    vib_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    magnitude: Mapped[float] = mapped_column(Float)
    noise_level: Mapped[float] = mapped_column(Float)
    spectral_centroid_hz: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    peak_freq_hz: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    extra: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DT)


# ------------------------------------------------------------
# 2. 推定結果（AI → Backend）
# ------------------------------------------------------------
class Estimate(Base):
    __tablename__ = "estimates"
    __table_args__ = (UniqueConstraint("user_id", "estimated_at", name="uq_user_estimated"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    estimated_at: Mapped[datetime] = mapped_column(DT, index=True)  # いつの時点の推定か
    fatigue: Mapped[float] = mapped_column(Float)                    # 疲労度 0〜1
    stress: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # ストレス度 0〜1
    model: Mapped[str] = mapped_column(String(16))                   # personal / common
    received_at: Mapped[datetime] = mapped_column(DT)


# ------------------------------------------------------------
# 3. 通知の記録
# ------------------------------------------------------------
class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(16))        # fatigue（AIの疲労度） / long_work（60分ルール）
    status: Mapped[str] = mapped_column(String(16))      # pending（区切り待ち） / delivered / cancelled
    fatigue: Mapped[Optional[float]] = mapped_column(Float, nullable=True)    # 判断に使った疲労度
    threshold: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # そのときのしきい値
    work_minutes: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # 連続作業時間（分）
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(DT)                  # 通知すると決めた時刻
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DT, nullable=True)  # 実際に届けた時刻
    feedback: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)   # rested / not_yet
    feedback_at: Mapped[Optional[datetime]] = mapped_column(DT, nullable=True)


# ------------------------------------------------------------
# 4. 人ごとの通知設定（しきい値は反応に応じて変わる）
# ------------------------------------------------------------
class UserSetting(Base):
    __tablename__ = "user_settings"

    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    threshold: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[datetime] = mapped_column(DT)


# ------------------------------------------------------------
# 5. 生データ（Raspberry Pi → Backend、1秒分を1行にまとめて保存）
# ------------------------------------------------------------
class RawChunk(Base):
    __tablename__ = "raw_chunks"
    # 同じ session_id と seq は1件だけ（再送による二重保存を防ぐ）
    __table_args__ = (UniqueConstraint("session_id", "seq", name="uq_session_seq"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    device_id: Mapped[str] = mapped_column(String(64))
    session_id: Mapped[str] = mapped_column(String(128), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    first_index: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"))
    start_time: Mapped[datetime] = mapped_column(DT, index=True)      # 最初のサンプルの時刻（UTC）
    sample_rate_hz: Mapped[float] = mapped_column(Float)
    range_g: Mapped[int] = mapped_column(Integer)
    count: Mapped[int] = mapped_column(Integer)
    fifo_overflow: Mapped[int] = mapped_column(Integer)
    # t・x・y・z の配列を JSON にして zlib で圧縮したもの（1件 約23KB → 数KB）
    data: Mapped[bytes] = mapped_column(LargeBinary().with_variant(mysql.LONGBLOB(), "mysql"))
    received_at: Mapped[datetime] = mapped_column(DT)


# ------------------------------------------------------------
# 6. 通知の効果（通知のあと、実際にどう行動したか。打鍵のデータから自動で判定）
# ------------------------------------------------------------
class NotificationOutcome(Base):
    __tablename__ = "notification_outcomes"

    notification_id: Mapped[int] = mapped_column(Integer, primary_key=True)   # notifications.id
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    delivered_at: Mapped[datetime] = mapped_column(DT)
    # rested（休憩した）/ short_pause（少し手を止めただけ）/ ignored（打ち続けた）/ pending（判定中）/ no_data
    outcome: Mapped[str] = mapped_column(String(16))
    final: Mapped[bool] = mapped_column(Boolean)                                 # 判定が確定したか
    stop_after_sec: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # 通知から手が止まるまで [秒]
    rest_minutes: Mapped[Optional[float]] = mapped_column(Float, nullable=True)    # 手を止めていた長さ [分]
    resumed_at: Mapped[Optional[datetime]] = mapped_column(DT, nullable=True)      # 打ち始めた時刻
    evaluated_at: Mapped[datetime] = mapped_column(DT)


# ------------------------------------------------------------
# 7. 利用者・機器の登録（どの人がどの Raspberry Pi・キーボードを使うか）
# ------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    display_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)   # 表示名（任意）
    active: Mapped[bool] = mapped_column(Boolean, default=True)                     # 実験に参加中か
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DT)
    updated_at: Mapped[datetime] = mapped_column(DT)


class Device(Base):
    __tablename__ = "devices"

    device_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)                     # この機器を使う人
    keyboard: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)      # 例：MacBook Air 13（内蔵）
    sensor_model: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # 例：ADXL345
    sensor_position: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # 例：ヒンジ側中央
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DT)
    updated_at: Mapped[datetime] = mapped_column(DT)


# ------------------------------------------------------------
# 9. 休憩の記録（打鍵が止まった区間すべて。通知のあとか、自分から取ったかも記録）
# ------------------------------------------------------------
class Break(Base):
    __tablename__ = "breaks"
    __table_args__ = (UniqueConstraint("user_id", "started_at", name="uq_break_user_start"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    started_at: Mapped[datetime] = mapped_column(DT, index=True)                   # 手が止まった時刻
    ended_at: Mapped[Optional[datetime]] = mapped_column(DT, nullable=True)        # 打ち始めた時刻（休憩中・不明は NULL）
    minutes: Mapped[float] = mapped_column(Float)                                  # 休憩の長さ（休憩中なら今までの長さ）
    # ongoing（休憩中）/ resumed（打ち始めて終わった）/ data_gap（計測が止まって、そこから先は不明）
    status: Mapped[str] = mapped_column(String(16))
    # after_notification（通知のあとの休憩）/ self（自分から取った休憩）
    kind: Mapped[str] = mapped_column(String(24))
    notification_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # 通知のあとなら、その通知
    updated_at: Mapped[datetime] = mapped_column(DT)


# ------------------------------------------------------------
# 10. しきい値の変更の記録（いつ・なぜ・いくつからいくつに変わったか）
# ------------------------------------------------------------
class ThresholdChange(Base):
    __tablename__ = "threshold_changes"

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    old_threshold: Mapped[float] = mapped_column(Float)
    new_threshold: Mapped[float] = mapped_column(Float)
    # feedback_not_yet（「まだ大丈夫」が押された）/ ignored_streak（通知を続けて無視した）
    reason: Mapped[str] = mapped_column(String(24))
    notification_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)   # きっかけになった通知
    changed_at: Mapped[datetime] = mapped_column(DT)


# ------------------------------------------------------------
# 11. 作業の記録（学習用アンケートの Web アプリで「作業開始」〜「作業終了」）
# ------------------------------------------------------------
class WorkSession(Base):
    __tablename__ = "work_sessions"

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    task_type: Mapped[str] = mapped_column(String(32))                          # 作業の種類
    planned: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)   # 予定の作業時間（選択肢）
    started_at: Mapped[datetime] = mapped_column(DT, index=True)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DT, nullable=True)
    status: Mapped[str] = mapped_column(String(16))                             # active / ended
    end_reason: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # button / auto_idle


# ------------------------------------------------------------
# 12. アンケートの答え（作業の開始時・休憩時・終了時）
# ------------------------------------------------------------
class SurveyResponse(Base):
    __tablename__ = "survey_responses"

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(Integer, index=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    phase: Mapped[str] = mapped_column(String(8))                    # start / break / end
    answered_at: Mapped[datetime] = mapped_column(DT)
    answered_on: Mapped[str] = mapped_column(String(8))              # phone / pc（答えた機器。ブラウザの情報から判定）
    fatigue: Mapped[int] = mapped_column(Integer)                    # 疲労 1〜5
    stress: Mapped[int] = mapped_column(Integer)                     # ストレス 1〜5
    sleepiness: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)       # 眠気 KSS 1〜9（任意）
    sleep_hours: Mapped[Optional[float]] = mapped_column(Float, nullable=True)      # 前の晩の睡眠時間（開始時・任意）
    reasons: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)            # 疲労・ストレスの理由（終了時）
    reason_other: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    self_break_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)     # 自分で取った休憩の回数（終了時）
    self_break_minutes: Mapped[Optional[float]] = mapped_column(Float, nullable=True)   # その合計時間（終了時）
    nasa_tlx: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)           # 作業負担 6項目 0〜10（終了時・任意）
    memo: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    break_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)          # 休憩時なら、検出した休憩（breaks.id）


# ------------------------------------------------------------
# 13. collect.py（中西）の出力の取り込み：5分ごとの特徴量
# ------------------------------------------------------------
class CollectUpload(Base):
    __tablename__ = "collect_uploads"

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    days: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)        # 含まれていた日付
    added: Mapped[int] = mapped_column(Integer)                              # 新しく保存した窓の数
    duplicates: Mapped[int] = mapped_column(Integer)                         # すでにあった窓の数
    meta: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)       # meta.json（機種・設定・キャリブレーション）
    uploaded_at: Mapped[datetime] = mapped_column(DT)


class CollectWindow(Base):
    __tablename__ = "collect_windows"
    # 同じ窓を2回取り込まない。計測を止めて再開すると、同じ時刻の窓が2行になる（samples で区別）
    __table_args__ = (UniqueConstraint("user_id", "window_start", "samples", name="uq_collect_window"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    window_start: Mapped[datetime] = mapped_column(DT, index=True)           # UTC
    window_end: Mapped[datetime] = mapped_column(DT)                         # UTC
    coverage: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # 5分のうち計測していた割合
    samples: Mapped[int] = mapped_column(Integer)
    n_events: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # ノイズ除去のあとに残した打鍵の数
    speed: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    values: Mapped[dict] = mapped_column(JSON)                               # windows.csv の1行すべて（数値に直したもの）
    upload_id: Mapped[int] = mapped_column(Integer)


def init_db() -> None:
    Base.metadata.create_all(engine)