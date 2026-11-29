"""取り込み(窓・作業・答え)のテスト"""
import pytest
from fastapi.testclient import TestClient

from functions import backend_settings


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(backend_settings, "DATA_DB_PATH", tmp_path / "ml.db")
    import server
    return TestClient(server.app)


def _window(start: str, **extra) -> dict:
    return {"window_start": start, "window_end": start, "samples": 200000, "coverage": 1.0, "n_events": 300, "speed": 5.1, **extra}


def test_窓を保存し_同じ窓は重ならない(client):
    body = {"user_id": "Kawano", "windows": [_window("2026-11-30T10:00:00+09:00"), _window("2026-11-30T10:05:00+09:00")]}
    assert client.post("/api/ingest/windows", json=body).json() == {"added": 2, "duplicates": 0}
    assert client.post("/api/ingest/windows", json=body).json() == {"added": 0, "duplicates": 2}


def test_作業と答えを保存し_何度送っても答えは重ならない(client):
    session = {"id": 7, "user_id": "kawano", "status": "active", "started_at_ms": 1000, "answers": [
        {"phase": "start", "answered_at_ms": 1000, "fatigue": 2, "stress": 1, "sleepiness": 3}]}
    assert client.post("/api/ingest/session", json=session).json() == {"answers_added": 1}
    session.update(status="ended", ended_at_ms=9000)
    session["answers"].append({"phase": "end", "answered_at_ms": 9000, "fatigue": 4, "stress": 5, "reasons": ["眠かった"]})
    assert client.post("/api/ingest/session", json=session).json() == {"answers_added": 1}


def test_件数を人ごとに返す(client):
    client.post("/api/ingest/windows", json={"user_id": "a", "windows": [_window("2026-11-30T10:00:00+09:00")]})
    client.post("/api/ingest/session", json={"id": 1, "user_id": "a", "status": "ended", "answers": [
        {"phase": "start", "answered_at_ms": 1, "fatigue": 1, "stress": 1}, {"phase": "end", "answered_at_ms": 2, "fatigue": 4, "stress": 4}]})
    client.post("/api/ingest/session", json={"id": 2, "user_id": "b", "status": "active", "answers": []})
    users = {u["user_id"]: u for u in client.get("/api/ingest/summary").json()["users"]}
    assert users["a"] == {"user_id": "a", "windows": 1, "sessions": 1, "ended_sessions": 1, "answers": 2}
    assert users["b"] == {"user_id": "b", "windows": 0, "sessions": 1, "ended_sessions": 0, "answers": 0}
