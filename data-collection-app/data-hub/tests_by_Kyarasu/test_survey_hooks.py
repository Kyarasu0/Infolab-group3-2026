"""アンケートの作業開始・休憩・終了(自動終了を含む)から、計測と個人用ML への送信が呼ばれることのテスト"""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import survey
from db import SessionLocal, TypingWindow, utcnow


@pytest.fixture
def calls(monkeypatch, tmp_path):
    log = []
    monkeypatch.setattr(survey.collect_control_by_Kyarasu, "start_collect_by_Kyarasu", lambda u: log.append(("start_collect", u)))
    monkeypatch.setattr(survey.collect_control_by_Kyarasu, "stop_collect_by_Kyarasu", lambda u: log.append(("stop_collect", u)))
    monkeypatch.setattr(survey.ml_forward_by_Kyarasu, "sync_session_by_Kyarasu", lambda db, s: log.append(("sync", s.status)))
    monkeypatch.setattr(survey.rest_control_by_Kyarasu, "REST_FILE", tmp_path / "rest.json")
    return log


@pytest.fixture
def client():
    import main
    return TestClient(main.app)


def test_開始_休憩_終了のボタンで_計測と送信が呼ばれる(client, calls):
    client.post("/api/v1/users", json={"user_id": "hooktest", "display_name": "試験"})
    body = {"user_id": "hooktest", "task_type": "プログラミング", "fatigue": 2, "stress": 1}
    session = client.post("/api/v1/sessions", json=body).json()
    assert calls == [("start_collect", "hooktest"), ("sync", "active")]
    client.post(f"/api/v1/sessions/{session['id']}/break", json={"fatigue": 3, "stress": 2})
    assert calls[-2:] == [("stop_collect", "hooktest"), ("sync", "active")]      # 休憩のあいだは、計測を止める
    client.post(f"/api/v1/sessions/{session['id']}/end", json={"fatigue": 4, "stress": 4})
    assert calls[-2:] == [("stop_collect", "hooktest"), ("sync", "ended")]


def test_押し忘れの自動終了でも_計測を止めて送信する(client, calls):
    client.post("/api/v1/users", json={"user_id": "autotest", "display_name": "試験"})
    client.post("/api/v1/sessions", json={"user_id": "autotest", "task_type": "プログラミング", "fatigue": 2, "stress": 1})
    calls.clear()
    db = SessionLocal()
    try:
        logs = survey.auto_close(db, now=utcnow() + timedelta(minutes=survey.AUTO_END_MIN + 5))
    finally:
        db.close()
    assert logs and calls == [("stop_collect", "autotest"), ("sync", "ended")]


def test_休憩のあと_再開ボタンで計測が始まり_休憩中の表示が消える(client, calls):
    client.post("/api/v1/users", json={"user_id": "resttest", "display_name": "試験"})
    session = client.post("/api/v1/sessions", json={"user_id": "resttest", "task_type": "プログラミング", "fatigue": 2, "stress": 1}).json()
    sid = session["id"]
    assert client.get(f"/api/v1/sessions/{sid}/rest").json() == {"resting": False}
    client.post(f"/api/v1/sessions/{sid}/break", json={"fatigue": 3, "stress": 2})
    assert client.get(f"/api/v1/sessions/{sid}/rest").json() == {"resting": True}
    calls.clear()
    assert client.post(f"/api/v1/sessions/{sid}/resume").json() == {"resting": False}
    assert calls == [("start_collect", "resttest")]
    assert client.get(f"/api/v1/sessions/{sid}/rest").json() == {"resting": False}


def test_終了した作業は再開できない(client, calls):
    client.post("/api/v1/users", json={"user_id": "endtest", "display_name": "試験"})
    sid = client.post("/api/v1/sessions", json={"user_id": "endtest", "task_type": "プログラミング", "fatigue": 2, "stress": 1}).json()["id"]
    client.post(f"/api/v1/sessions/{sid}/end", json={"fatigue": 4, "stress": 4})
    assert client.post(f"/api/v1/sessions/{sid}/resume").status_code == 404
