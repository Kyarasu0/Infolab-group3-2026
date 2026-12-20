"""記録したら、そのフォームのフォルダを、全体用ML(Jetson)へ rsync で送る(DATA_HUB2_SYNC_TO があるときだけ)"""
import os
import stat

from functions import backend_settings, sync_service
from tests.conftest import make_feature, make_form


def _fake_rsync(tmp_path, monkeypatch, fail=False):
    """rsync の代わりに、呼ばれた引数を1行ずつ残す(fail なら、失敗を返す)"""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "rsync.log"
    script = bin_dir / "rsync"
    script.write_text(f"#!/bin/sh\necho \"$@\" >> {log}\n" + ("echo 'Permission denied' >&2; exit 255\n" if fail else ""))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return log


def _record(client, folder="sushida-x"):
    form = make_form(client, f"寿司打 {folder}", after=[make_feature(client, f"疲労 {folder}", "scale")["id"]], data_folder=folder)
    (backend_settings.ML_DATA_DIR / folder).mkdir(parents=True, exist_ok=True)
    client.post("/api/users", json={"user_id": "tester", "display_name": "テスト"})
    session = client.post("/api/sessions", json={"form_id": form["id"], "user_id": "tester", "before_values": {}}).json()
    client.post(f"/api/sessions/{session['id']}/end")
    feature_id = str(form["after_features"][0]["id"])
    assert client.post(f"/api/sessions/{session['id']}/answers", json={"values": {feature_id: 3}}).status_code in (200, 201)


def test_送り先があれば_記録したフォームのフォルダを送る(client, tmp_path, monkeypatch):
    log = _fake_rsync(tmp_path, monkeypatch)
    monkeypatch.setenv("DATA_HUB2_SYNC_TO", "jetson:~/ml/data/")
    _record(client)
    assert sync_service.wait_idle()
    line = log.read_text().strip()
    assert line.endswith(f"{backend_settings.ML_DATA_DIR / 'sushida-x'}/ jetson:~/ml/data/sushida-x/")
    status = client.get("/api/health").json()["sync"]
    assert status["enabled"] and "sushida-x" in status["sent"] and status["pending"] == []


def test_送り先が無ければ_送らない(client, tmp_path, monkeypatch):
    log = _fake_rsync(tmp_path, monkeypatch)
    monkeypatch.delenv("DATA_HUB2_SYNC_TO", raising=False)
    _record(client)
    assert sync_service.wait_idle()
    assert not log.exists()


def test_送れなかったら_残して_理由を出す(client, tmp_path, monkeypatch):
    _fake_rsync(tmp_path, monkeypatch, fail=True)
    monkeypatch.setenv("DATA_HUB2_SYNC_TO", "jetson:~/ml/data")
    _record(client, "sushida-y")
    deadline = __import__("time").time() + 10
    while sync_service.status()["last_error"] is None and __import__("time").time() < deadline:
        __import__("time").sleep(0.05)
    status = sync_service.status()
    assert "sushida-y" in status["pending"] and "Permission denied" in status["last_error"]
    with sync_service._lock:                       # ほかのテストに、残さない
        sync_service._pending.clear()
        sync_service._last.update(error=None, error_at=None)


def test_起動したとき_記録のあるフォームのフォルダを全部送る(client, tmp_path, monkeypatch):
    log = _fake_rsync(tmp_path, monkeypatch)
    _record(client, "sushida-a")                    # 送り先が無いうちに記録(送られない)
    _record(client, "sushida-b")
    assert sync_service.wait_idle() and not log.exists()
    monkeypatch.setenv("DATA_HUB2_SYNC_TO", "jetson:~/ml/data")
    import server
    from fastapi.testclient import TestClient
    with TestClient(server.app):                    # 起動(lifespan)
        assert sync_service.wait_idle()
    sent = log.read_text()
    assert "jetson:~/ml/data/sushida-a/" in sent and "jetson:~/ml/data/sushida-b/" in sent
