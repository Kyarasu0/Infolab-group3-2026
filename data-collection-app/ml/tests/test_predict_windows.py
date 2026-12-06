"""検知モードの窓の判定(POST /api/predict/windows)と、全体用のサブタイプ(POST /api/subtype)"""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from functions import app_state, backend_settings, prediction_service, process_loader, training_service, window_detection_service
from scenarios.scenario_loader import load_scenario
from scenarios.scenario_runner import ScenarioRunner
from tests.synthetic_data import make_training_data

SCENARIO = "01-decoded-to-svm"      # AE の乖離ゲートがあるので、通常の窓は normal になる


def _keys():
    return process_loader.load_process("01_selection_layer").load_settings()["feature_keys"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    keys = _keys()
    data = make_training_data(len(keys))
    for module in (backend_settings, training_service, prediction_service):
        monkeypatch.setattr(module, "ARTIFACTS_DIR", tmp_path / "artifacts", raising=False)
    from functions import subtype_service
    monkeypatch.setattr(subtype_service, "ARTIFACTS_DIR", tmp_path / "artifacts")
    monkeypatch.setattr(prediction_service, "_runners", {})
    scenario = load_scenario(SCENARIO)
    scenario["parameters"] = {"autoencoder": {"epochs": 30}}
    runner = ScenarioRunner(scenario)
    runner.fit(data)
    runner.save(tmp_path / "artifacts" / SCENARIO)
    monkeypatch.setattr(app_state.detection_state, "_scenario", SCENARIO)
    monkeypatch.setattr(window_detection_service, "GLOBAL_URL", None)
    layer = process_loader.load_process("01_selection_layer")
    settings = {**layer.load_settings(), "min_events": -1e9}      # 合成データの n_events は負にもなるので、判定を妨げない値にする
    monkeypatch.setattr(layer, "load_settings", lambda: settings)
    app_state.mode_state.change("predict")
    import server
    test_client = TestClient(server.app)
    test_client.data = data
    yield test_client
    app_state.mode_state.change("train")


def _window(values, n_events=None):
    window = dict(zip(_keys(), (float(v) for v in values)))
    window.update(window_start="2026-12-06T10:00:00+09:00", window_end="2026-12-06T10:05:00+09:00")
    if n_events is not None:
        window["n_events"] = n_events      # 特徴量の列でもあるので、指定したときだけ上書きする
    return window


def test_学習モードでは使えない_409(client):
    app_state.mode_state.change("train")
    body = {"user_id": "a", "windows": [_window(client.data.normal_x[0])]}
    assert client.post("/api/predict/windows", json=body).status_code == 409


def test_通常の窓は判定だけで_通知しない(client, monkeypatch):
    sent = []
    monkeypatch.setattr(window_detection_service, "post_json", lambda url, payload, timeout: sent.append((url, payload)) or {})
    body = {"user_id": "A ", "session_id": 3, "notify_url": "http://hub/api/v1/notify", "windows": [_window(client.data.normal_x[0])]}
    result = client.post("/api/predict/windows", json=body).json()["results"][0]
    assert result["state"] == "normal" and result["window_end"] == "2026-12-06T10:05:00+09:00"
    assert sent == []


def test_異常な窓は_全体用のサブタイプをもらって通知する(client, monkeypatch):
    sent = []

    def fake_post(url, payload, timeout):
        sent.append((url, payload))
        if url.endswith("/api/subtype"):
            return {"state": payload["state"], "subtypes": [7]}
        return {"delivered": True}

    monkeypatch.setattr(window_detection_service, "post_json", fake_post)
    monkeypatch.setattr(window_detection_service, "GLOBAL_URL", "http://global:8002")
    stress_row = client.data.labeled_x[client.data.labels == "stress"][0]
    body = {"user_id": "Kawano", "session_id": 3, "notify_url": "http://hub/api/v1/notify", "windows": [_window(stress_row)]}
    result = client.post("/api/predict/windows", json=body).json()["results"][0]

    assert result["state"] == "stress" and result["subtype"] == 7 and result["notified"] == {"delivered": True}
    subtype_call, notify_call = sent
    assert subtype_call[0] == "http://global:8002/api/subtype"
    assert subtype_call[1]["state"] == "stress" and subtype_call[1]["feature_keys"] == _keys()
    assert notify_call[0] == "http://hub/api/v1/notify"
    assert notify_call[1]["user_id"] == "kawano" and notify_call[1]["state"] == "stress"
    assert notify_call[1]["session_id"] == 3 and notify_call[1]["subtype"] == 7 and 0 <= notify_call[1]["stress"] <= 1


def test_全体用に届かなくても_通知は止めない(client, monkeypatch):
    def fake_post(url, payload, timeout):
        if url.endswith("/api/subtype"):
            raise OSError("接続できません")
        return {"delivered": True}

    monkeypatch.setattr(window_detection_service, "post_json", fake_post)
    monkeypatch.setattr(window_detection_service, "GLOBAL_URL", "http://global:8002")
    row = client.data.labeled_x[client.data.labels == "fatigue"][0]
    body = {"user_id": "a", "notify_url": "http://hub/api/v1/notify", "windows": [_window(row)]}
    result = client.post("/api/predict/windows", json=body).json()["results"][0]
    assert result["state"] == "fatigue" and result["notified"]["delivered"] is True
    assert result["subtype"] is not None          # 全体用が無ければ、個人用のクラスタリングの番号


def test_通知に失敗しても_判定の結果は返る(client, monkeypatch):
    def fake_post(url, payload, timeout):
        raise OSError("hub down")

    monkeypatch.setattr(window_detection_service, "post_json", fake_post)
    row = client.data.labeled_x[client.data.labels == "fatigue"][0]
    body = {"user_id": "a", "notify_url": "http://hub/api/v1/notify", "windows": [_window(row)]}
    response = client.post("/api/predict/windows", json=body)
    assert response.status_code == 200
    assert response.json()["results"][0]["notified"]["delivered"] is False


def test_打鍵の少ない窓は判定しない(client, monkeypatch):
    layer = process_loader.load_process("01_selection_layer")
    strict = {**layer.load_settings(), "min_events": 10}
    monkeypatch.setattr(layer, "load_settings", lambda: strict)
    row = client.data.labeled_x[0]
    body = {"user_id": "a", "windows": [_window(row, n_events=3)]}
    result = client.post("/api/predict/windows", json=body).json()["results"][0]
    assert result["state"] == "normal" and "skipped" in result


def test_全体用のサブタイプAPI(client, tmp_path):
    # 検知用シナリオ(04)のクラスタリングを使って、番号を返す
    stress = client.data.labeled_x[client.data.labels == "stress"][:3]
    body = {"state": "stress", "samples": stress.tolist(), "feature_keys": _keys()}
    answer = client.post("/api/subtype", json=body).json()
    assert len(answer["subtypes"]) == 3 and all(isinstance(n, int) for n in answer["subtypes"])
    assert client.post("/api/subtype", json={**body, "feature_keys": ["a", "b"]}).status_code == 409
    assert client.post("/api/subtype", json={**body, "state": "nothing"}).status_code == 409
