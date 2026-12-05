"""学習モード / 予測モードの切り替えと、予測モードの窓の送り先・AI からの通知のテスト

個人用ML（川野）の代わりに、同じ API（GET/PUT /api/mode、POST /api/predict/windows）を持つ小さなサーバを立てる。
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

import main
import ml_forward_by_Kyarasu
import predict_mode
import rest_control_by_Kyarasu
from db import Notification, SessionLocal, User, WorkSession, init_db, utcnow

init_db()


class FakeML(BaseHTTPRequestHandler):
    mode = "train"
    received = []

    def _reply(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

    def do_GET(self):
        self._reply(200, {"mode": FakeML.mode}) if self.path == "/api/mode" else self._reply(404, {})

    def do_PUT(self):
        mode = self._body()["mode"]
        FakeML.mode = mode
        self._reply(200, {"mode": mode})

    def do_POST(self):
        body = self._body()
        FakeML.received.append((self.path, body))
        self._reply(200, {"results": [{"window_end": w["window_end"], "state": "fatigue"} for w in body["windows"]]})

    def log_message(self, *args):
        pass


@pytest.fixture
def ml(monkeypatch, tmp_path):
    server = HTTPServer(("127.0.0.1", 0), FakeML)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(ml_forward_by_Kyarasu, "ML_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(rest_control_by_Kyarasu, "REST_FILE", tmp_path / "rest.json")
    monkeypatch.setattr(main.notifier, "send", lambda message, links: None)
    FakeML.mode, FakeML.received = "train", []
    predict_mode._cache.update(mode=None, at=0.0)
    end_active()
    yield FakeML
    end_active()
    server.shutdown()


def end_active():
    db = SessionLocal()
    for s in db.query(WorkSession).filter(WorkSession.status == "active"):
        s.status = "ended"
    db.commit()
    db.close()


def start(user):
    db = SessionLocal()
    now = utcnow()
    if db.get(User, user) is None:
        db.add(User(user_id=user, active=True, created_at=now, updated_at=now))
    s = WorkSession(user_id=user, task_type="文章を書く", started_at=now, status="active")
    db.add(s)
    db.commit()
    sid = s.id
    db.close()
    return sid


WINDOWS = [{"window_start": "2026-12-06T10:00:00", "window_end": "2026-12-06T10:05:00", "n_events": 250, "speed": 4.2}]


def test_学習モードでは_予測に送らない(ml):
    start("pm_train")
    assert predict_mode.send_for_prediction("pm_train", WINDOWS) is None
    assert ml.received == []


def test_予測モードでは_作業の番号と通知の宛先をつけて送る(ml):
    ml.mode = "predict"
    sid = start("pm_predict")
    result = predict_mode.send_for_prediction("pm_predict", WINDOWS)
    assert result["results"][0]["state"] == "fatigue"
    path, body = ml.received[0]
    assert path == "/api/predict/windows"
    assert body["user_id"] == "pm_predict" and body["session_id"] == sid
    assert body["windows"] == WINDOWS and body["notify_url"].endswith("/api/v1/notify")


def test_予測モードでも_休憩中や作業していないときは送らない(ml, tmp_path):
    ml.mode = "predict"
    assert predict_mode.send_for_prediction("pm_nobody", WINDOWS) is None
    sid = start("pm_rest")
    (tmp_path / "rest.json").write_text(json.dumps([sid]), encoding="utf-8")
    assert predict_mode.send_for_prediction("pm_rest", WINDOWS) is None
    assert ml.received == []


def test_モードの表示と切り替えは_個人用MLに伝わる(ml):
    client = TestClient(main.app)
    assert client.get("/api/v1/mode").json() == {"mode": "train", "ml_reachable": True}
    assert client.put("/api/v1/mode", json={"mode": "predict"}).json()["mode"] == "predict"
    assert ml.mode == "predict"
    assert client.put("/api/v1/mode", json={"mode": "sleep"}).status_code == 422


def test_個人用MLが止まっていたら_モードは不明(monkeypatch):
    monkeypatch.setattr(ml_forward_by_Kyarasu, "ML_URL", "http://127.0.0.1:9")
    predict_mode._cache.update(mode=None, at=0.0)
    client = TestClient(main.app)
    assert client.get("/api/v1/mode").json() == {"mode": None, "ml_reachable": False}
    assert client.put("/api/v1/mode", json={"mode": "predict"}).status_code == 503
    assert predict_mode.send_for_prediction("anyone", WINDOWS) is None


def test_AIからの通知は_作業中だけ_間隔をあけて出る(ml, tmp_path):
    client = TestClient(main.app)
    body = {"user_id": "pm_notify", "state": "stress"}
    assert client.post("/api/v1/notify", json=body).json() == {"delivered": False, "reason": "作業中ではありません"}
    sid = start("pm_notify")
    first = client.post("/api/v1/notify", json={**body, "session_id": sid}).json()
    assert first["delivered"] is True
    db = SessionLocal()
    assert "ストレス" in db.get(Notification, first["notification_id"]).message
    db.close()
    again = client.post("/api/v1/notify", json=body).json()
    assert again["delivered"] is False and "分たっていません" in again["reason"]
    assert client.post("/api/v1/notify", json={**body, "force": True}).json()["delivered"] is True
    assert client.post("/api/v1/notify", json={**body, "session_id": sid + 999}).json()["delivered"] is False


def test_休憩中は_AIからの通知を出さない(ml, tmp_path):
    client = TestClient(main.app)
    sid = start("pm_notify_rest")
    (tmp_path / "rest.json").write_text(json.dumps([sid]), encoding="utf-8")
    assert client.post("/api/v1/notify", json={"user_id": "pm_notify_rest", "state": "fatigue"}).json() == \
        {"delivered": False, "reason": "休憩中です"}


def test_窓を送る見張りが_予測モードなら予測にも送る(ml, tmp_path, monkeypatch):
    import csv
    import windows_sender_by_Kyarasu as sender
    ml.mode = "predict"
    start("pm_sender")
    day = tmp_path / "data" / "pm_sender" / "2026-12-06"
    day.mkdir(parents=True)
    with open(day / "windows.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["window_start", "window_end", "samples", "coverage", "n_events", "speed"])
        writer.writeheader()
        writer.writerow({"window_start": "2026-12-06T10:00:00", "window_end": "2026-12-06T10:05:00",
                         "samples": 240000, "coverage": 1.0, "n_events": 250, "speed": 4.2})
    monkeypatch.setattr(sender, "COLLECT_DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(sender, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(ml_forward_by_Kyarasu, "enqueue_windows_by_Kyarasu", lambda user, rows: None)
    assert sender.send_new_windows_by_Kyarasu("pm_sender", import_to_hub=lambda user, rows: None)["sent"] == 1
    path, body = ml.received[0]
    assert path == "/api/predict/windows" and body["windows"][0]["n_events"] == 250
