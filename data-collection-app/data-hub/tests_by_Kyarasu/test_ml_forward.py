"""個人用ML への送信と、送信待ち(送れなかったときに残す)のテスト"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import ml_forward_by_Kyarasu as forward


@pytest.fixture
def outbox(tmp_path, monkeypatch):
    monkeypatch.setattr(forward, "OUTBOX_FILE", tmp_path / "outbox.json")
    return tmp_path / "outbox.json"


def _fake_ml():
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, received


def test_MLが止まっている間は残し_動いたら古い順に送る(outbox, monkeypatch):
    monkeypatch.setattr(forward, "ML_URL", "http://127.0.0.1:9")      # つながらない
    forward.enqueue_windows_by_Kyarasu("kawano", [{"window_start": "a"}])
    forward.enqueue_windows_by_Kyarasu("kawano", [{"window_start": "b"}])
    assert len(json.loads(outbox.read_text())) == 2
    server, received = _fake_ml()
    monkeypatch.setattr(forward, "ML_URL", f"http://127.0.0.1:{server.server_port}")
    assert forward.flush_by_Kyarasu() == 2
    assert [p["windows"][0]["window_start"] for _, p in received] == ["a", "b"]
    assert json.loads(outbox.read_text()) == []
    server.shutdown()
