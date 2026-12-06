import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from functions import backend_settings, data_store
from functions.global_forwarder import GlobalForwarder, SESSION_ID_BLOCK, global_session_id

JST = timezone(timedelta(hours=9))
BASE_MS = 1_700_000_000_000
WINDOW_MS = 300_000


class FakeGlobalServer:
    """全体用MLの代わりに、届いたものを覚える小さなサーバー。status_code を変えると、失敗も試せる"""

    def __init__(self):
        self.received, self.status_code = [], 200
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if outer.status_code == 200:
                    outer.received.append((self.path, body))
                self.send_response(outer.status_code)
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def stop(self):
        self.server.shutdown()


@pytest.fixture
def fake_global():
    server = FakeGlobalServer()
    yield server
    server.stop()


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(backend_settings, "DATA_DB_PATH", tmp_path / "ml.db")


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=JST).isoformat()


def _add_session(session_id: int, user: str = "hayashi", ended: bool = True, windows: int = 4) -> None:
    start = BASE_MS + session_id * 10 * 3_600_000
    data_store.save_windows(user, [{"window_start": _iso(start + i * WINDOW_MS), "window_end": _iso(start + (i + 1) * WINDOW_MS),
                                    "n_events": 100.0 + i} for i in range(windows)])
    answers = [{"phase": "start", "answered_at_ms": start - 1000, "fatigue": 1, "stress": 1},
               {"phase": "end", "answered_at_ms": start + windows * WINDOW_MS + 1000, "fatigue": 2, "stress": 1}]
    data_store.save_session({"id": session_id, "user_id": user, "status": "ended" if ended else "active", "answers": answers})


def test_終了した作業の窓と答えを_まとめて送る(fake_global):
    _add_session(1)
    assert GlobalForwarder(fake_global.url).forward_once() == 1
    paths = [path for path, _ in fake_global.received]
    assert paths == ["/api/ingest/windows", "/api/ingest/session"]
    windows_body, session_body = (body for _, body in fake_global.received)
    assert windows_body["user_id"] == "hayashi" and len(windows_body["windows"]) == 4
    assert "user_id" not in windows_body["windows"][0]
    assert session_body["status"] == "ended" and [a["phase"] for a in session_body["answers"]] == ["start", "end"]


def test_作業が終わっていないあいだは_送らない(fake_global):
    _add_session(1, ended=False)
    assert GlobalForwarder(fake_global.url).forward_once() == 0
    assert fake_global.received == []


def test_送った作業は_二度送らない(fake_global):
    _add_session(1)
    forwarder = GlobalForwarder(fake_global.url)
    forwarder.forward_once()
    received_count = len(fake_global.received)
    assert forwarder.forward_once() == 0
    assert len(fake_global.received) == received_count


def test_送れなかった作業は_次の見回りで送り直す(fake_global):
    _add_session(1)
    forwarder = GlobalForwarder(fake_global.url)
    fake_global.status_code = 500
    assert forwarder.forward_once() == 0 and forwarder._last_error
    fake_global.status_code = 200
    assert forwarder.forward_once() == 1


def test_サーバーが止まっていても_例外にしない():
    _add_session(1)
    forwarder = GlobalForwarder("http://127.0.0.1:9")
    assert forwarder.forward_once() == 0
    assert forwarder.status()["last_error"]


def test_利用者ごとに_作業の番号が重ならない(fake_global, tmp_path, monkeypatch):
    # 2人の個人用ML(別々のDB)が、どちらも「作業1」を送る
    for user, db_name in (("hayashi", "hayashi.db"), ("kyarasu", "kyarasu.db")):
        monkeypatch.setattr(backend_settings, "DATA_DB_PATH", tmp_path / db_name)
        _add_session(1, user=user)
        GlobalForwarder(fake_global.url).forward_once()
    session_ids = [body["id"] for path, body in fake_global.received if path == "/api/ingest/session"]
    assert len(set(session_ids)) == 2
    assert all(session_id % SESSION_ID_BLOCK == 1 for session_id in session_ids)
    assert global_session_id("hayashi", 1) == global_session_id("hayashi", 1)


def test_利用者を指定すると_その人の作業だけ送る(fake_global):
    _add_session(1, user="hayashi")
    _add_session(2, user="kyarasu")
    assert GlobalForwarder(fake_global.url, user_id="kyarasu").forward_once() == 1
    assert {body["user_id"] for _, body in fake_global.received} == {"kyarasu"}


def test_窓が多いときは_分けて送る(fake_global):
    _add_session(1, windows=450)
    GlobalForwarder(fake_global.url).forward_once()
    window_counts = [len(body["windows"]) for path, body in fake_global.received if path == "/api/ingest/windows"]
    assert window_counts == [200, 200, 50]


def test_大きすぎる作業の番号は断る():
    with pytest.raises(ValueError, match="大きすぎます"):
        global_session_id("hayashi", SESSION_ID_BLOCK)
