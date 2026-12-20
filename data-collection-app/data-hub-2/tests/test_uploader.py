"""計測のファイルを、全体用MLへ送る(uploader): 計測中は送らない・書き途中は送らない・送れなければ、次にもう一度"""
import os
import time
import urllib.error

import pytest

from functions import backend_settings
from functions.uploader import Uploader
from tests.conftest import make_form


class FakeSender:
    """全体用MLの代わりに、送られたファイルを覚える。failing を True にすると、通信の失敗を試せる"""

    def __init__(self):
        self.sent, self.failing = [], False

    def __call__(self, relative, data):
        if self.failing:
            raise urllib.error.URLError("つながらない")
        self.sent.append((relative, data))


def _put(client, relative, text="x", age_sec=120):
    """ml/data の中にファイルを置く(age_sec 秒前に書き換えたことにする)"""
    path = backend_settings.ML_DATA_DIR / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    moment = time.time() - age_sec
    os.utime(path, (moment, moment))
    return path


@pytest.fixture
def folder(client):
    make_form(client, "寿司打", data_folder="sushi")
    return "sushi"


def test_送るもの_計測のファイルを先に_sessions_jsonを最後に(client, folder):
    _put(client, "sushi/sessions.json", "S")
    _put(client, "sushi/u1/2026-12-20/windows.csv", "W")
    _put(client, "sushi/u1/2026-12-20/raw/1.npz", "R")
    sender = FakeSender()
    assert Uploader("http://x", sender=sender).upload_once() == 3
    assert [relative for relative, _ in sender.sent][-1] == "sushi/sessions.json"
    assert {relative for relative, _ in sender.sent} == {"sushi/sessions.json", "sushi/u1/2026-12-20/windows.csv", "sushi/u1/2026-12-20/raw/1.npz"}


def test_送らないもの_書き途中_フォーム以外_データベース(client, folder):
    _put(client, "sushi/u1/2026-12-20/events.csv", "書き途中", age_sec=1)           # 最後の書き換えが、ついさっき
    _put(client, "other-folder/a.csv", "フォームの保存先ではない")
    _put(client, "sushi/ml.db", "データベース")
    _put(client, "sushi/u1/.hidden.csv", "隠しファイル")
    sender = FakeSender()
    assert Uploader("http://x", sender=sender).upload_once() == 0
    assert sender.sent == []


def test_2回目は送らず_変わったら送り直す(client, folder):
    path = _put(client, "sushi/sessions.json", "1回目")
    sender = FakeSender()
    uploader = Uploader("http://x", sender=sender)
    assert uploader.upload_once() == 1
    assert uploader.upload_once() == 0
    _put(client, "sushi/sessions.json", "2回目で、長くなった")
    assert uploader.upload_once() == 1
    assert sender.sent[-1][1] == "2回目で、長くなった".encode()


def test_送れなければ_覚えず_次にもう一度(client, folder):
    _put(client, "sushi/sessions.json")
    sender = FakeSender()
    uploader = Uploader("http://x", sender=sender)
    sender.failing = True
    assert uploader.upload_once() == 0
    assert "つながらない" in uploader.last_error
    sender.failing = False
    assert uploader.upload_once() == 1
    assert uploader.last_error is None


def test_計測中は1つも送らない_終わったら送る(client, folder):
    _put(client, "sushi/sessions.json")
    client.post("/api/users", json={"user_id": "tester", "display_name": "テスト"})
    form_id = client.get("/api/forms").json()[0]["id"]
    started = client.post("/api/sessions", json={"form_id": form_id, "user_id": "tester", "before_values": {}})
    assert started.status_code == 201, started.text
    sender = FakeSender()
    uploader = Uploader("http://x", sender=sender)
    assert uploader.upload_once() == 0 and sender.sent == []      # 計測中
    assert client.post(f"/api/sessions/{started.json()['id']}/end").status_code == 200
    assert uploader.upload_once() == 1                              # 計測が終わったら、送る


def test_送り先が無ければ_見張りを動かさない(client, monkeypatch):
    import server
    monkeypatch.setattr(server, "UPLOAD_URL", None)
    with __import__("fastapi.testclient", fromlist=["TestClient"]).TestClient(server.app) as test_client:
        assert test_client.get("/api/users").status_code == 200
