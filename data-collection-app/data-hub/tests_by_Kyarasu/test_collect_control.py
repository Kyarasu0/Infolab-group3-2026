"""作業開始・終了のボタンで、計測が始まり・止まることのテスト(collect.py の代わりに、試験用のスクリプトを使う)"""
import time
from pathlib import Path

import pytest

import collect_control_by_Kyarasu as control
import windows_sender_by_Kyarasu as sender

FAKE = Path(__file__).with_name("fake_collect.py")


@pytest.fixture
def fake(monkeypatch, tmp_path):
    for name in ("called_start.txt", "called_stop.txt"):
        FAKE.with_name(name).unlink(missing_ok=True)
    monkeypatch.setenv("COLLECT_AUTOSTART", "1")
    monkeypatch.setenv("COLLECT_COMMAND", f"python3 {FAKE}")
    monkeypatch.setattr(control, "COLLECT_DIR", tmp_path)
    monkeypatch.setattr(sender, "COLLECT_DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(sender, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(sender, "INTERVAL_SEC", 0.2)
    monkeypatch.setattr(sender, "_import_to_hub", lambda *a: None)
    yield
    sender.stop_sender_by_Kyarasu("kawano")
    for name in ("called_start.txt", "called_stop.txt"):
        FAKE.with_name(name).unlink(missing_ok=True)


def _wait(path, seconds=5):
    for _ in range(int(seconds / 0.1)):
        if path.exists():
            return True
        time.sleep(0.1)
    return False


def test_作業開始で計測が始まり_作業終了で止まる(fake):
    assert control.start_collect_by_Kyarasu("kawano") is True
    assert _wait(FAKE.with_name("called_start.txt"))
    assert FAKE.with_name("called_start.txt").read_text() == "start --name kawano --mac  --sensor adxl345"   # 林: COLLECT_SENSOR を渡すようにしたため(省略時は adxl345)
    assert control.stop_collect_by_Kyarasu("kawano") is True
    assert _wait(FAKE.with_name("called_stop.txt"))


def test_環境変数が1でなければ何もしない(monkeypatch):
    monkeypatch.setenv("COLLECT_AUTOSTART", "0")
    assert control.start_collect_by_Kyarasu("kawano") is False
    assert control.stop_collect_by_Kyarasu("kawano") is False


def test_休憩の再開が早すぎても_止まるのを待ってから始める(fake):
    control.start_collect_by_Kyarasu("kawano")
    assert _wait(FAKE.with_name("called_start.txt"))
    FAKE.with_name("called_start.txt").unlink()
    control.stop_collect_by_Kyarasu("kawano")
    control.start_collect_by_Kyarasu("kawano")                    # 止めている最中に、再開
    assert _wait(FAKE.with_name("called_stop.txt"))
    assert _wait(FAKE.with_name("called_start.txt"))              # 止まったあとに、始まる


def test_計測を始める前に_センシングアプリを止める(fake, tmp_path, monkeypatch):
    sensing = tmp_path / "sensing_application"
    sensing.mkdir()
    (sensing / "stop.sh").write_text(f"#!/usr/bin/env bash\ntouch {tmp_path}/sensing_stopped\n")
    monkeypatch.setattr(control, "SENSING_DIR", sensing)
    control.start_collect_by_Kyarasu("kawano")
    assert _wait(FAKE.with_name("called_start.txt")) and _wait(tmp_path / "sensing_stopped")
