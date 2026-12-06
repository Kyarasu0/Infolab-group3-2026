"""全体用MLの3つのモード(検知・全体学習・個人学習)のAPI"""
import time

import pytest
from fastapi.testclient import TestClient

from functions import app_state, backend_settings, data_store, prediction_service, training_service
from experiments.recorder import record_reader
from tests.test_processes import _fill


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(backend_settings, "DATA_DB_PATH", tmp_path / "ml.db")
    for module in (backend_settings, training_service, prediction_service):
        monkeypatch.setattr(module, "ARTIFACTS_DIR", tmp_path / "artifacts", raising=False)
    monkeypatch.setattr(training_service, "TRAINING_DATA_PATH", tmp_path / "training.npz")
    monkeypatch.setattr(prediction_service, "_runners", {})
    monkeypatch.setattr(record_reader, "RECORDS_DIR", tmp_path / "records")
    app_state.mode_state.change("train")
    app_state.scope_state.change(None)
    monkeypatch.setattr(app_state.detection_state, "_scenario", "01-decoded-to-svm")
    import server
    return TestClient(server.app)


def _wait(client):
    for _ in range(300):
        status = client.get("/api/jobs/current").json()
        if status["state"] != "running":
            return status
        time.sleep(0.1)
    raise TimeoutError


def test_対象は_dataに入っている利用者だけ選べる(client):
    assert client.get("/api/scope").json()["user_id"] is None
    assert client.put("/api/scope", json={"user_id": "nobody"}).status_code == 422
    assert client.put("/api/scope", json={"user_id": None}).json() == {"user_id": None}


def test_検知のシナリオを選べる(client):
    assert client.put("/api/detection", json={"scenario": "04-raw-svm-baseline"}).json()["scenario"] == "04-raw-svm-baseline"
    assert client.get("/api/detection").json() == {"scenario": "04-raw-svm-baseline", "trained": False}
    assert client.put("/api/detection", json={"scenario": "nothing"}).status_code == 404


def test_材料が無ければ_学習は理由つきで失敗する(client):
    assert client.post("/api/learn", json={"scenario": "04-raw-svm-baseline"}).status_code == 202
    status = _wait(client)
    assert status["state"] == "failed" and "材料" in status["error"]


def test_個人学習は別の場所に保存し_全体学習は検知用の場所に保存する(client, tmp_path):
    _fill("kawano")
    artifacts = tmp_path / "artifacts"

    # 1. 個人学習: 対象を1人にして学習すると、users/<利用者>/ に保存され、検知用の場所には何もできない
    assert client.put("/api/scope", json={"user_id": "kawano"}).json() == {"user_id": "kawano"}
    assert client.post("/api/learn", json={"scenario": "04-raw-svm-baseline"}).status_code == 202
    status = _wait(client)
    assert status["state"] == "finished", status
    assert (artifacts / "users" / "kawano" / "04-raw-svm-baseline" / "scenario.json").exists()
    assert not (artifacts / "04-raw-svm-baseline").exists()
    assert any(s["trained"] for s in client.get("/api/scenarios").json())

    # 2. 全体学習: 対象を全員に戻して学習すると、検知用の場所に保存される(個人学習の結果は、一覧に出ない)
    client.put("/api/scope", json={"user_id": None})
    assert not any(s["trained"] for s in client.get("/api/scenarios").json())
    assert client.post("/api/learn", json={"scenario": "04-raw-svm-baseline"}).status_code == 202
    assert _wait(client)["state"] == "finished"
    assert (artifacts / "04-raw-svm-baseline" / "scenario.json").exists()
    assert client.get("/api/detection").json()["trained"] is False   # 既定の検知シナリオは、別のもの


def test_答えを入力に使うシナリオは_検知に選べない(client, monkeypatch, tmp_path):
    from scenarios import scenario_loader
    monkeypatch.setattr(scenario_loader, "SCENARIOS_DIR", tmp_path)
    (tmp_path / "with-answers.md").write_text(
        "# t\n\n## パイプライン\n1. SVM[input | features: features, fatigue_point, labels: stress_point]\n", encoding="utf-8")
    response = client.put("/api/detection", json={"scenario": "with-answers"})
    assert response.status_code == 422 and "検知モードでは使えません" in response.json()["detail"]
