"""計測の準備(ノイズ設定)の段階の読み取りと、collect.py との連携(偽の collect.py で確認する)"""
import sys
import time

import pytest

from functions import calibration_status as calibration
from tests.conftest import make_feature, make_form, make_user

LOG = [
    "キャリブレーション：5秒間、MacBook とセンサに触れないでください",
    "続けて、ノイズ除去の基準を決めます。合図のあと30秒間、普段どおりに文章を打ってください",
    "  ▶ 打ってください",
    "  終了。手を止めてください",
    "  打鍵 120 回から基準を決定：大きさの上限 300 mg、周波数の範囲 40〜220 Hz",
    "計測を始めました",
]


def test_ログの行から_準備の段階が順に進む():
    key = 1001
    calibration.mark_preparing(key)
    assert calibration.status(key)["phase"] == "preparing"
    phases = []
    for line in LOG:
        calibration.apply_line(key, line)
        phases.append(calibration.status(key)["phase"])
    assert phases == ["quiet", "typing_soon", "typing", "analyzing", "ok", "ok"]
    assert calibration.status(key)["events"] == 120


def test_打鍵が少ないとlow_失敗はerror_警告は残る():
    calibration.mark_preparing(1002)
    calibration.apply_line(1002, "  ⚠ 打鍵が 5 回しか検出できなかったため、一部は使わずに計測します")
    assert (calibration.status(1002)["phase"], calibration.status(1002)["events"]) == ("low", 5)
    calibration.mark_preparing(1003)
    calibration.apply_line(1003, "キャリブレーション：5秒間")
    calibration.apply_line(1003, "  静止時ノイズ が ノイズが大きめ です")
    assert calibration.status(1003)["phase"] == "quiet" and "揺れ" in calibration.status(1003)["warning"]
    calibration.apply_line(1004, "センサが見つかりません")
    assert calibration.status(1004)["phase"] == "error"


def test_準備の合図の長さと_状態が無いときの形():
    assert calibration.status(424242)["phase"] == "none"
    assert calibration.status(424242)["durations"] == {"quiet": 5, "countdown": 3, "typing": 30}
    assert calibration.status(1001, enabled=False)["phase"] == "none"


@pytest.fixture
def fake_collect(tmp_path, monkeypatch):
    """collect.py の代わりに、準備のログを出すだけのプログラム(COLLECT_AUTOSTART=1 で、計測を動かす)"""
    script = tmp_path / "fake_collect.py"
    script.write_text(
        "import sys, time\n"
        f"open({str(tmp_path / 'args.txt')!r}, 'a').write(' '.join(sys.argv[1:]) + chr(10))\n"      # 受け取った引数を残す(--data-dir の確認用)
        "if sys.argv[1] == 'start':\n"
        + "".join(f"    print({line!r}, flush=True); time.sleep(0.05)\n" for line in LOG)
        + "    sys.stdout.flush()\n", encoding="utf-8")
    monkeypatch.setenv("COLLECT_AUTOSTART", "1")
    monkeypatch.setenv("COLLECT_COMMAND", f"{sys.executable} {script}")
    return script


def _wait_for_phase(client, session_id, phase, seconds=10):
    deadline = time.time() + seconds
    while time.time() < deadline:
        body = client.get(f"/api/sessions/{session_id}/calibration").json()
        if body["phase"] == phase:
            return body
        time.sleep(0.1)
    raise AssertionError(f"{phase} にならなかった: {body}")


def test_計測を動かすと_collectのログから準備が進み_やり直しと終了もできる(client, fake_collect):
    form = make_form(client, "計測つき", before=None, after=[make_feature(client)["id"]], data_folder="measured")
    make_user(client, "tester")
    session = client.post("/api/sessions", json={"form_id": form["id"], "user_id": "tester"}).json()
    assert session["collect_enabled"] is True
    assert _wait_for_phase(client, session["id"], "ok")["events"] == 120
    from functions import backend_settings
    args = (backend_settings.ML_DATA_DIR.parent / "args.txt").read_text(encoding="utf-8")
    assert f"--name tester" in args and f"--data-dir {backend_settings.ML_DATA_DIR / 'measured'}" in args       # フォームごとの保存先を、collect-2 に渡す

    again = client.post(f"/api/sessions/{session['id']}/recalibrate")
    assert again.status_code == 200
    _wait_for_phase(client, session["id"], "ok")
    assert client.post(f"/api/sessions/{session['id']}/end").json()["status"] == "answering"


def test_計測の起動に失敗しても_作業はそのまま進められ_画面にerrorが出る(client, monkeypatch):
    monkeypatch.setenv("COLLECT_AUTOSTART", "1")
    monkeypatch.setenv("COLLECT_COMMAND", "/nonexistent/program")
    form = make_form(client, "失敗", before=None, after=[make_feature(client)["id"]])
    make_user(client, "tester")
    session = client.post("/api/sessions", json={"form_id": form["id"], "user_id": "tester"}).json()
    body = _wait_for_phase(client, session["id"], "error")
    assert "計測を始められませんでした" in body["detail"]
    assert client.post(f"/api/sessions/{session['id']}/end").status_code == 200


def test_環境の基準を使ったときは_タイピングを省いて_そのまま準備ができる():
    key = 2001
    calibration.mark_preparing(key)
    assert calibration.apply_line(key, "キャリブレーション：5秒間、MacBook とセンサに触れないでください") is None
    assert calibration.apply_line(key, "  環境の基準を使います（直近5回の中央値）。30秒のタイピングは省きます") == "ok"
    status = calibration.status(key)
    assert status["phase"] == "ok" and status["events"] is None and "環境の基準を使いました" in status["warning"]


def test_環境の基準と違うときは_理由を残して_タイピングの準備へ進む():
    key = 2002
    calibration.mark_preparing(key)
    calibration.apply_line(key, "キャリブレーション：5秒間、MacBook とセンサに触れないでください")
    assert calibration.apply_line(key, "  ⚠ 環境の基準と違います（静止時ノイズ 45.0 mg（基準 33.0 mg）、傾き 6.0° ずれ（許容 5°））。今回は、タイピングの準備をします") is None
    status = calibration.status(key)
    assert status["phase"] == "quiet" and "静止時ノイズ 45.0 mg（基準 33.0 mg）、傾き 6.0° ずれ（許容 5°）" in status["warning"]
    calibration.apply_line(key, "続けて、ノイズ除去の基準を決めます。合図のあと30秒間、普段どおりに文章を打ってください")
    assert calibration.status(key)["phase"] == "typing_soon"
    assert calibration.apply_line(key, "  打鍵 51 回から基準を決定：大きさの上限 800 mg") == "ok"
    assert "基準を取り直しました" in calibration.status(key)["warning"]                 # 最後の画面にも、理由が残る
