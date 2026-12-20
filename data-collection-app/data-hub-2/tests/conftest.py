"""テスト共通の設定(2-Backend/ をimportできるようにし、実データに触れない一時のDB・フォルダを使う)"""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "2-Backend"))

from functions import backend_settings  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    # 1. DB・計測のフォルダを、一時の場所にする。計測(collect.py)は、動かさない
    monkeypatch.setattr(backend_settings, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(backend_settings, "COLLECT_DIR", tmp_path / "collect-3")
    monkeypatch.setattr(backend_settings, "COLLECT1_DIR", tmp_path / "collect")
    monkeypatch.setattr(backend_settings, "ML_DATA_DIR", tmp_path / "ml-data")
    monkeypatch.setattr(backend_settings, "SHARED_FORMS_DIR", tmp_path / "shared-forms")          # 共有するフォームの置き場(実物の forms/ を汚さない)
    monkeypatch.setattr(backend_settings, "SENSING_DIR", tmp_path / "sensing")     # 実物の stop.sh を、呼ばないように
    monkeypatch.delenv("COLLECT_AUTOSTART", raising=False)
    import server
    return TestClient(server.app)


def make_user(client, user_id="tester", display_name="テスト", **extra) -> dict:
    response = client.post("/api/users", json={"user_id": user_id, "display_name": display_name, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def make_feature(client, name="速さ", kind="scale", **extra) -> dict:
    response = client.post("/api/features", json={"name": name, "kind": kind, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def make_form(client, name="フォームA", before=None, after="default", data_folder=None) -> dict:
    """before / after は、特徴量のidの並び(after を省略すると、特徴量を1つ作って、終了後アンケートに入れる)"""
    if after == "default":
        after = [make_feature(client)["id"]]
    body = {"name": name, "before_feature_ids": before or [], "after_feature_ids": after or []}
    if data_folder is not None:
        body["data_folder"] = data_folder
    response = client.post("/api/forms", json=body)
    assert response.status_code == 201, response.text
    return response.json()
