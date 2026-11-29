"""
通知の判断と送信

一定間隔（初期値10秒）で全員の状態を確認し、必要なら通知する。

判断のルール:
  1. 疲労度（AI）  : 直近の推定が3回続けて しきい値 以上なら通知する
  2. 60分ルール    : 打鍵が途切れずに60分続いたら通知する（AIがなくても動く）
  3. 休憩の検出    : 5分以上打鍵がなければ休憩とみなし、連続作業時間をリセットする
  4. クールダウン  : 一度通知したら30分は通知しない。また、新しく決めるのは今打っているときだけ
  ※ 10秒間の打鍵が2回以下（トラックパッドに触れた程度）は、「打っていない」とみなす
  5. 区切り待ち    : 通知すると決めても、打鍵が落ち着いた瞬間まで待ってから届ける（最大5分）
  6. しきい値の調整: 「まだ大丈夫」と返されたら、その人のしきい値を少し上げる

各値は環境変数で変えられる（動作確認のときは短くすると便利）。
例: NOTIFY_LONG_WORK_MIN=2 NOTIFY_CHECK_SEC=3 python main.py
"""

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from db import Estimate, Notification, NotificationOutcome, ThresholdChange, TypingWindow, UserSetting, utcnow


def _env(name: str, default: float) -> float:
    return float(os.getenv(name, default))


# ------------------------------------------------------------
# 設定
# ------------------------------------------------------------
THRESHOLD_DEFAULT = _env("NOTIFY_THRESHOLD", 0.7)        # 疲労度のしきい値（初期値）
THRESHOLD_STEP = _env("NOTIFY_THRESHOLD_STEP", 0.05)     # 「まだ大丈夫」1回で上げる量
THRESHOLD_MAX = _env("NOTIFY_THRESHOLD_MAX", 0.95)
IGNORE_STREAK = int(_env("NOTIFY_IGNORE_STREAK", 2))      # 疲労度の通知をこの回数続けて無視したら、自動で上げる
IGNORE_PAUSE_MIN = _env("NOTIFY_IGNORE_PAUSE_MIN", 1)      # 通知のあと、これより短く手を止めただけなら「無視した」とみなす
                                                          # （通知を読むために少し手が止まるのは、休憩ではないため）
PERSIST_COUNT = int(_env("NOTIFY_PERSIST_COUNT", 3))      # 何回続けて超えたら通知するか
ESTIMATE_RECENT_MIN = _env("NOTIFY_ESTIMATE_RECENT_MIN", 10)  # この分数より古い推定は使わない
LONG_WORK_MIN = _env("NOTIFY_LONG_WORK_MIN", 60)          # 60分ルール
BREAK_MIN = _env("NOTIFY_BREAK_MIN", 5)                   # これ以上打鍵がなければ休憩
COOLDOWN_MIN = _env("NOTIFY_COOLDOWN_MIN", 30)            # 通知の間隔
MAX_WAIT_MIN = _env("NOTIFY_MAX_WAIT_MIN", 5)             # 区切りを待つ最大時間
ACTIVE_WITHIN_SEC = _env("NOTIFY_ACTIVE_WITHIN_SEC", 60)  # 直近この秒数以内にデータがある人だけ判定
MIN_ACTIVE_VIB = int(_env("NOTIFY_MIN_ACTIVE_VIB", 3))     # 10秒間にこの回数以上の打鍵で「打っている」とみなす
                                                          # （通知を見るときにトラックパッドに触れた程度の1〜2回は数えない）
CHECK_SEC = _env("NOTIFY_CHECK_SEC", 10)                  # 判定の間隔

# 自動の通知（60分ルール・疲労度）を出すか。学習用データを集める間は 0 にする
# （通知が出ると、参加者が通知に合わせて休んでしまい、自然な作業のデータにならないため）
ENABLED = os.getenv("NOTIFY_ENABLED", "1") != "0"
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL")   # 設定すると Discord にも送る
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")


# ------------------------------------------------------------
# 作業の状態
# ------------------------------------------------------------
def vib_count_of(r: TypingWindow) -> int:
    return r.vib_count if r.vib_count is not None else int(round(r.vib_per_sec * r.duration_sec))


def is_typing(r: TypingWindow) -> bool:
    """その10秒に、打っているとみなせるだけの打鍵があったか"""
    return vib_count_of(r) >= MIN_ACTIVE_VIB


@dataclass
class WorkStatus:
    user_id: str
    on_break: bool                     # 今、休憩中か
    work_start: Optional[datetime]     # 今の連続作業が始まった時刻
    work_minutes: float                # 連続作業時間（分）
    is_breakpoint: bool                # 今が作業の区切り（打鍵が落ち着いた瞬間）か
    latest_vib_per_sec: float
    latest_typing: bool                # 最新の10秒に打っていたか


def work_status(db: Session, user_id: str, now: datetime) -> Optional[WorkStatus]:
    """直近のデータがなければ None（離席中・機器の電源オフ・通信切れ）"""
    rows = db.scalars(
        select(TypingWindow)
        .where(TypingWindow.user_id == user_id, TypingWindow.started_at >= now - timedelta(hours=6))
        .order_by(TypingWindow.started_at.desc())
    ).all()
    if not rows:
        return None
    latest = rows[0]
    latest_end = latest.started_at + timedelta(seconds=latest.duration_sec)
    if (now - latest_end).total_seconds() > ACTIVE_WITHIN_SEC:
        return None

    brk = timedelta(minutes=BREAK_MIN)
    active = [r for r in rows if is_typing(r)]  # 打っていた10秒（新しい順）

    # 休憩中か：最後に打鍵があってから BREAK_MIN 以上たっている
    if not active or now - (active[0].started_at + timedelta(seconds=active[0].duration_sec)) >= brk:
        return WorkStatus(user_id, True, None, 0.0, True, latest.vib_per_sec, is_typing(latest))

    # 連続作業の開始：新しい方から遡り、BREAK_MIN 以上の空き（打鍵なし・データなし）があればそこで止める
    work_start = active[0].started_at
    for newer, older in zip(active, active[1:]):
        older_end = older.started_at + timedelta(seconds=older.duration_sec)
        if newer.started_at - older_end >= brk:
            break
        work_start = older.started_at
    minutes = (now - work_start).total_seconds() / 60

    # 区切り：最新の10秒に打っていない、または打鍵が直前1分の平均の半分以下に落ちた
    recent = [vib_count_of(r) for r in rows[1:7]]
    avg = sum(recent) / len(recent) if recent else 0.0
    is_breakpoint = (not is_typing(latest)) or avg == 0 or vib_count_of(latest) <= 0.5 * avg

    return WorkStatus(user_id, False, work_start, minutes, is_breakpoint, latest.vib_per_sec, is_typing(latest))


def get_threshold(db: Session, user_id: str) -> float:
    s = db.get(UserSetting, user_id)
    return s.threshold if s else THRESHOLD_DEFAULT


# ------------------------------------------------------------
# 通知の文面と送信
# ------------------------------------------------------------
def build_message(n: Notification, st: WorkStatus) -> str:
    """ターミナル・記録用の文面（リンクはURLをそのまま書く）"""
    minutes = int(st.work_minutes)
    if n.kind == "fatigue":
        head = f"疲労度が上がっています（{n.fatigue:.2f}）。作業開始から{minutes}分です。\n5分ほど目と手を休めましょう。"
    else:
        head = f"作業開始から{minutes}分、打鍵が続いています。\n10〜15分ほど休憩しましょう。"
    return f"【{n.user_id}さん】{head}"


def feedback_links(n: Notification) -> list[tuple[str, str]]:
    return [
        # 休憩するときは、アプリの休憩時の質問を開く（答えると「休憩した」も記録される）
        ("休憩する（今の状態を答える）", f"{PUBLIC_BASE_URL}/app?notification={n.id}"),
        ("まだ大丈夫", f"{PUBLIC_BASE_URL}/feedback/{n.id}/not_yet"),
    ]


def send_discord(content: str) -> bool:
    """Discord のウェブフックに送る。成功したら True"""
    if not DISCORD_WEBHOOK_URL:
        return False
    req = urllib.request.Request(
        DISCORD_WEBHOOK_URL,
        data=json.dumps({"content": content}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "typing-backend/0.2"},
        method="POST",
    )
    try:
        urllib.request.urlopen(req, timeout=5).close()
        return True
    except urllib.error.HTTPError as e:
        print("Discord への送信に失敗:", e.code, e.read().decode(errors="replace"), flush=True)
    except (urllib.error.URLError, TimeoutError) as e:
        print("Discord への送信に失敗:", e, flush=True)
    return False


def send(message: str, links: list[tuple[str, str]]) -> None:
    # ターミナルには URL をそのまま表示
    text_links = "\n".join(f"{label} → {url}" for label, url in links)
    print("\n========== 通知 ==========\n" + message + "\n" + text_links
          + "\n==========================", flush=True)
    # Discord では「休憩した」「まだ大丈夫」の文字自体をリンクにする
    discord_links = "　".join(f"[{label}](<{url}>)" for label, url in links)
    send_discord(f"{message}\n{discord_links}")


# ------------------------------------------------------------
# 判断
# ------------------------------------------------------------
def evaluate_user(db: Session, user_id: str, now: datetime) -> Optional[str]:
    """1人分の判断。何をしたかを返す（ログ・テスト用）"""
    st = work_status(db, user_id, now)
    if st is None:
        return None

    pending = db.scalar(
        select(Notification).where(Notification.user_id == user_id, Notification.status == "pending")
    )

    # 休憩に入ったら、区切り待ちの通知は取り消す（もう休んでいるので不要）
    if st.on_break:
        if pending:
            pending.status = "cancelled"
            db.flush()
            return "cancelled"
        return None

    # 区切り待ちの通知があれば、区切りが来たら（または待ちすぎたら）届ける
    if pending:
        waited = now - pending.decided_at >= timedelta(minutes=MAX_WAIT_MIN)
        if st.is_breakpoint or waited:
            pending.status = "delivered"
            pending.delivered_at = now
            pending.work_minutes = st.work_minutes
            pending.message = build_message(pending, st)
            db.flush()
            send(pending.message, feedback_links(pending))
            return "delivered"
        return "waiting"

    # クールダウン中は新しく決めない
    last = db.scalar(
        select(Notification)
        .where(Notification.user_id == user_id, Notification.status == "delivered")
        .order_by(Notification.delivered_at.desc())
    )
    if last and now - last.delivered_at < timedelta(minutes=COOLDOWN_MIN):
        return None

    # 新しく通知を決めるのは、今まさに打っているときだけ（手を止めて休んでいる人には送らない）
    if not st.latest_typing:
        return None

    # ルール1：疲労度（今の連続作業中の推定だけを見る）
    threshold = get_threshold(db, user_id)
    since = max(st.work_start, now - timedelta(minutes=ESTIMATE_RECENT_MIN))
    recent = db.scalars(
        select(Estimate)
        .where(Estimate.user_id == user_id, Estimate.estimated_at >= since)
        .order_by(Estimate.estimated_at.desc())
        .limit(PERSIST_COUNT)
    ).all()
    kind = None
    if len(recent) == PERSIST_COUNT and all(e.fatigue >= threshold for e in recent):
        kind = "fatigue"
    # ルール2：60分ルール
    elif st.work_minutes >= LONG_WORK_MIN:
        kind = "long_work"
    if kind is None:
        return None

    db.add(Notification(
        user_id=user_id, kind=kind, status="pending",
        fatigue=recent[0].fatigue if kind == "fatigue" else None,
        threshold=threshold, work_minutes=st.work_minutes, decided_at=now,
    ))
    db.flush()
    # 決めた時点でちょうど区切りなら、すぐ届ける
    return "decided+" + (evaluate_user(db, user_id, now) or "")


def evaluate_all(db: Session, now: Optional[datetime] = None) -> dict[str, Optional[str]]:
    now = now or utcnow()
    users = db.scalars(
        select(TypingWindow.user_id).distinct()
        .where(TypingWindow.started_at >= now - timedelta(seconds=ACTIVE_WITHIN_SEC + 60))
    ).all()
    result = {u: evaluate_user(db, u, now) for u in users}
    db.commit()
    return result


# ------------------------------------------------------------
# 反応（休憩した／まだ大丈夫）としきい値の調整
# ------------------------------------------------------------
def change_threshold(db: Session, user_id: str, reason: str, notification_id: Optional[int]) -> Optional[str]:
    """しきい値を THRESHOLD_STEP だけ上げて、変更を記録する。上限なら何もしない。変更の説明を返す"""
    now = utcnow()
    s = db.get(UserSetting, user_id) or UserSetting(user_id=user_id, threshold=THRESHOLD_DEFAULT, updated_at=now)
    old = s.threshold
    new = min(THRESHOLD_MAX, round(old + THRESHOLD_STEP, 3))
    if new == old:
        return None
    s.threshold, s.updated_at = new, now
    db.add(s)
    db.add(ThresholdChange(user_id=user_id, old_threshold=old, new_threshold=new, reason=reason,
                           notification_id=notification_id, changed_at=now))
    return f"{user_id}：{old:.2f} → {new:.2f}（{'まだ大丈夫' if reason == 'feedback_not_yet' else f'通知を{IGNORE_STREAK}回続けて無視（短い中断を含む）'}）"


def apply_feedback(db: Session, notification_id: int, response: str) -> tuple[Notification, float, bool]:
    """反応を記録する。戻り値の3つ目は「今回記録したか」（すでに回答済みなら False）"""
    n = db.get(Notification, notification_id)
    if n is None:
        raise KeyError(notification_id)
    if n.feedback is not None:
        return n, get_threshold(db, n.user_id), False
    n.feedback, n.feedback_at = response, utcnow()
    # 疲労度による通知に「まだ大丈夫」と返されたら、その人のしきい値を少し上げる
    if response == "not_yet" and n.kind == "fatigue":
        change_threshold(db, n.user_id, "feedback_not_yet", n.id)
    db.commit()
    return n, get_threshold(db, n.user_id), True


def is_ignored(o: NotificationOutcome) -> bool:
    """通知を無視したとみなすか（打ち続けた、または少しだけ手を止めてすぐ打ち始めた）"""
    if o.outcome == "ignored":
        return True
    return o.outcome == "short_pause" and o.rest_minutes is not None and o.rest_minutes < IGNORE_PAUSE_MIN


def adjust_from_outcomes(db: Session, user_id: str) -> Optional[str]:
    """
    リンクを押さずに、疲労度の通知を続けて無視していたら、しきい値を自動で上げる。
      ・前回しきい値を変えたきっかけの通知より後の、疲労度の通知だけを見る（同じ通知で2回上げない）
      ・新しい順に、判定が確定していて、本人の回答がなく、次のどちらかの通知が IGNORE_STREAK 回続いていたら上げる
          - 打ち続けた（ignored）
          - 手を止めたのが IGNORE_PAUSE_MIN 分未満だけで、また打ち始めた（short_pause のうち短いもの）
      ・本人が回答した通知、休んだ通知、判定中の通知があれば、そこで数えるのをやめる
    """
    # 前回の変更のきっかけになった通知より後の通知だけを見る（時刻ではなく通知の番号で区切る）
    last_nid = db.scalar(select(ThresholdChange.notification_id).where(ThresholdChange.user_id == user_id)
                         .order_by(ThresholdChange.id.desc()).limit(1))
    q = select(Notification).where(Notification.user_id == user_id, Notification.kind == "fatigue",
                                   Notification.status == "delivered")
    if last_nid is not None:
        q = q.where(Notification.id > last_nid)
    streak, latest = 0, None
    for n in db.scalars(q.order_by(Notification.delivered_at.desc())).all():
        o = db.get(NotificationOutcome, n.id)
        if o is None or not o.final or n.feedback is not None or not is_ignored(o):
            break
        streak += 1
        latest = latest or n.id
    if streak >= IGNORE_STREAK:
        return change_threshold(db, user_id, "ignored_streak", latest)
    return None


if __name__ == "__main__":
    # Discord の設定確認用: DISCORD_WEBHOOK_URL="..." python notifier.py
    if not DISCORD_WEBHOOK_URL:
        print("DISCORD_WEBHOOK_URL が設定されていません")
    elif send_discord("テスト通知です。この文面が届いていれば、Discord の設定はできています。"):
        print("Discord に送信しました。チャンネルを確認してください")