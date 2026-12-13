"""作業終了のあと、すぐ次の作業を始めても、準備（触れない・30秒打つ）が飛ばされないことのテスト（12/6 に林の Pi で起きた）"""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import calibration
import collect_control_by_Kyarasu as control
import windows_sender_by_Kyarasu as sender

FAKE = Path(__file__).with_name("fake_collect_lin.py")


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("COLLECT_AUTOSTART", "1")
    monkeypatch.setenv("COLLECT_COMMAND", f"{sys.executable} {FAKE}")
    monkeypatch.setattr(control, "COLLECT_DIR", tmp_path)
    monkeypatch.setattr(control, "SENSING_DIR", tmp_path / "no_sensing_app")
    monkeypatch.setattr(sender, "start_sender_by_Kyarasu", lambda u: None)
    monkeypatch.setattr(sender, "stop_sender_by_Kyarasu", lambda u: None)
    yield tmp_path
    state = tmp_path / ".collect_state.json"
    if state.exists():                                   # 裏の計測の代わりのプロセスを、残さない
        try:
            os.kill(json.loads(state.read_text())["pid"], 15)
        except (OSError, ValueError, KeyError):
            pass


def wait_phase(user, phases, seconds=15):
    for _ in range(int(seconds / 0.05)):
        phase = calibration.status(user)["phase"]
        if phase in phases:
            return phase
        time.sleep(0.05)
    return calibration.status(user)["phase"]


def phases_until_final(user, seconds=15):
    seen = []
    for _ in range(int(seconds / 0.05)):
        phase = calibration.status(user)["phase"]
        if not seen or seen[-1] != phase:
            seen.append(phase)
        if phase in calibration.FINAL:
            break
        time.sleep(0.05)
    return seen


def test_前の計測が残っていても_止めてから_準備をやり直す(env):
    # 前の計測（run）が、止まりきらずに残っている
    run = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True)
    threading.Thread(target=run.wait, daemon=True).start()   # 本物と同じく、止まったら消えるように（このテストの子なので、片付ける）
    (env / ".collect_state.json").write_text(json.dumps({"name": "rc_left", "pid": run.pid}), encoding="utf-8")
    control.start_collect_by_Kyarasu("rc_left")
    seen = phases_until_final("rc_left")
    assert "quiet" in seen and "typing" in seen and seen[-1] == "ok"
    assert run.poll() is not None                       # 前の計測は止まった
    assert (env / "calls.txt").read_text().split() == ["stop", "start"]


def test_準備の途中で作業終了したら_準備ごと止まり_次は最初から準備する(env, monkeypatch):
    monkeypatch.setenv("FAKE_CALIB_SEC", "1.5")
    control.start_collect_by_Kyarasu("rc_mid")
    assert wait_phase("rc_mid", ("quiet",)) == "quiet"
    control.stop_collect_by_Kyarasu("rc_mid")
    control._stopping["rc_mid"].join(timeout=20)
    time.sleep(2)                                        # 止めていなければ、ここで裏の計測が勝手に始まる
    assert control._collect_pid() is None
    monkeypatch.setenv("FAKE_CALIB_SEC", "0.3")
    control.start_collect_by_Kyarasu("rc_mid")
    seen = phases_until_final("rc_mid")
    assert "quiet" in seen and seen[-1] == "ok"


def test_すでに計測中と言われたら_準備できたことにしない():
    calibration.mark_preparing("rc_line")
    calibration.apply_line("rc_line", "すでに計測中です（rc_line、2026-12-06T02:40:00+09:00 から）。止めるには python3 collect.py stop")
    assert calibration.status("rc_line")["phase"] == "error"


def _start_args(env):
    return next(l for l in (env / "args.txt").read_text(encoding="utf-8").splitlines() if l.startswith("start "))


def test_センサを指定しなければ_adxl345をcollectに渡す(env, monkeypatch):
    monkeypatch.delenv("COLLECT_SENSOR", raising=False)
    control.start_collect_by_Kyarasu("rc_s345")
    assert phases_until_final("rc_s345")[-1] == "ok"
    assert _start_args(env).endswith("--sensor adxl345")


def test_COLLECT_SENSORで指定したセンサをcollectに渡す(env, monkeypatch):
    monkeypatch.setenv("COLLECT_SENSOR", " ADXL355 ")          # 大文字・空白があっても、そろえる
    control.start_collect_by_Kyarasu("rc_s355")
    assert phases_until_final("rc_s355")[-1] == "ok"
    assert _start_args(env).endswith("--sensor adxl355")
