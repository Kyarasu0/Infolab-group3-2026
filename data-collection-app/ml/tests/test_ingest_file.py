"""PUT /api/ingest/file: data-hub-2 の計測ファイルを、全体用MLの ml/data/ に置く"""
import pytest
from fastapi.testclient import TestClient

from functions import backend_settings


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(backend_settings, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(backend_settings, "ROLE", "global")
    import server
    return TestClient(server.app), tmp_path / "data"


def test_置ける_同じ場所に送り直したら上書き(client):
    http, data = client
    assert http.put("/api/ingest/file", params={"path": "sushi/u1/2026-12-20/raw/1.npz"}, content=b"abc").json() == {"path": "sushi/u1/2026-12-20/raw/1.npz", "bytes": 3}
    assert (data / "sushi/u1/2026-12-20/raw/1.npz").read_bytes() == b"abc"
    http.put("/api/ingest/file", params={"path": "sushi/u1/2026-12-20/raw/1.npz"}, content=b"abcdef")
    assert (data / "sushi/u1/2026-12-20/raw/1.npz").read_bytes() == b"abcdef"
    assert not list(data.rglob("*.part"))


@pytest.mark.parametrize("path", [
    "../etc/passwd.json", "sushi/../../x.json", "/abs/x.json", "sushi\\x.json",      # 外に出る
    "ml-global.db", "x.json",                                                       # フォルダの外・最上位は置かせない
    "sushi/ml.db", "sushi/run.sh", "sushi/.hidden.json",                            # 置けない種類・隠しファイル
    "a/b/c/d/e/f/g.json",                                                           # 深すぎる
])
def test_危ない場所や種類は断る(client, path):
    http, data = client
    assert http.put("/api/ingest/file", params={"path": path}, content=b"x").status_code == 400
    assert not data.exists() or not list(data.rglob("*"))


def test_全体用でなければ断る(client, monkeypatch):
    http, data = client
    monkeypatch.setattr(backend_settings, "ROLE", "personal")
    assert http.put("/api/ingest/file", params={"path": "sushi/sessions.json"}, content=b"{}").status_code == 403
