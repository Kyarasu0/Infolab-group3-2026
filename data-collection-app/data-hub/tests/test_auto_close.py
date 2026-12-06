"""作業終了の押し忘れの自動終了のテスト（collect.py で計測していても、作業中に30分で止まらないこと）"""
import json
from datetime import timedelta

import pytest

import survey
from db import CollectWindow, SessionLocal, User, WorkSession, init_db, utcnow

init_db()   # 表を作る（サーバを起動したときと同じ）


@pytest.fixture
def env(monkeypatch, tmp_path):
    stopped = []
    monkeypatch.setattr(survey.collect_control_by_Kyarasu, "stop_collect_by_Kyarasu", lambda u: stopped.append(u))
    monkeypatch.setattr(survey.ml_forward_by_Kyarasu, "sync_session_by_Kyarasu", lambda db, s: None)
    monkeypatch.setattr(survey.rest_control_by_Kyarasu, "REST_FILE", tmp_path / "rest.json")
    monkeypatch.setattr(survey.collect_control_by_Kyarasu, "COLLECT_DIR", tmp_path)
    end_active()
    yield {"stopped": stopped, "dir": tmp_path}
    end_active()   # ほかのテスト（同じ一時 DB を使う）の自動終了に、巻き込まれないようにする


def end_active():
    db = SessionLocal()
    for s in db.query(WorkSession).filter(WorkSession.status == "active"):
        s.status = "ended"
    db.commit()
    db.close()


def make_session(db, user, minutes_ago):
    now = utcnow()
    if db.get(User, user) is None:
        db.add(User(user_id=user, active=True, created_at=now, updated_at=now))
    s = WorkSession(user_id=user, task_type="文章を書く", started_at=now - timedelta(minutes=minutes_ago), status="active")
    db.add(s)
    db.commit()
    return s


def add_window(db, user, end_minutes_ago, n_events):
    end = utcnow() - timedelta(minutes=end_minutes_ago)
    db.add(CollectWindow(user_id=user, window_start=end - timedelta(minutes=5), window_end=end, coverage=1.0,
                         samples=240000, n_events=n_events, speed=4.0, values={"n_events": n_events}, upload_id=0))
    db.commit()


def test_collectで打っていれば_開始から30分を過ぎても終了しない(env):
    db = SessionLocal()
    s = make_session(db, "ac_typing", minutes_ago=50)
    for m in (40, 30, 20, 10, 2):                   # 5分ごとの窓が届き続けている
        add_window(db, "ac_typing", m, n_events=250)
    assert survey.auto_close(db) == []
    db.refresh(s)
    assert s.status == "active" and env["stopped"] == []
    db.close()


def test_collectで30分以上打っていなければ_最後の窓の終わりで終了する(env):
    db = SessionLocal()
    s = make_session(db, "ac_idle", minutes_ago=90)
    add_window(db, "ac_idle", 70, n_events=250)
    add_window(db, "ac_idle", 40, n_events=3)       # 打鍵が少ない窓は「打っていた」に数えない
    logs = survey.auto_close(db)
    assert logs and env["stopped"] == ["ac_idle"]
    s = db.get(WorkSession, s.id)
    assert s.status == "ended" and s.end_reason == "auto_idle"
    assert abs((s.ended_at - (utcnow() - timedelta(minutes=70))).total_seconds()) < 5
    db.close()


def test_休憩中は_終了しない(env):
    db = SessionLocal()
    s = make_session(db, "ac_rest", minutes_ago=120)
    (env["dir"] / "rest.json").write_text(json.dumps([s.id]), encoding="utf-8")
    assert survey.auto_close(db) == []
    db.close()


def test_休憩から再開した直後は_前の窓が古くても終了しない(env):
    db = SessionLocal()
    s = make_session(db, "ac_resume", minutes_ago=120)
    add_window(db, "ac_resume", 80, n_events=250)
    started = (utcnow() - timedelta(minutes=1)).replace(microsecond=0)
    (env["dir"] / ".collect_state.json").write_text(json.dumps(
        {"name": "ac_resume", "started": started.isoformat() + "+00:00"}), encoding="utf-8")
    assert survey.auto_close(db) == []
    db.close()


def test_長い休憩から再開した直後_準備の途中でも終了しない(env):
    """12/6 夕食の休憩（30分以上）のあと再開を押したら、準備の約40秒の間に自動終了された"""
    import calibration
    db = SessionLocal()
    s = make_session(db, "ac_dinner", minutes_ago=120)
    add_window(db, "ac_dinner", 75, n_events=250)          # 夕食の前まで打っていた
    # 再開を押した：休憩の印は消え（rest.json に無い）、準備が始まったところ。計測の開始時刻はまだ書かれていない
    calibration.mark_preparing("ac_dinner")
    assert survey.auto_close(db) == []
    db.refresh(s)
    assert s.status == "active" and env["stopped"] == []
    db.close()


def test_準備が途中のまま止まっていたら_いつまでも作業中にはしない(env, monkeypatch):
    import calibration
    db = SessionLocal()
    s = make_session(db, "ac_stuck", minutes_ago=120)
    calibration.mark_preparing("ac_stuck")
    calibration._status["ac_stuck"]["since"] -= 100 * 60   # 100分前に準備を始めたまま、終わっていない
    assert survey.auto_close(db) and env["stopped"] == ["ac_stuck"]
    db.close()
