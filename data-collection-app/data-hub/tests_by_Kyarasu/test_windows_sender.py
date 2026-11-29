"""窓を送る条件と、2回送らないことのテスト"""
import csv

import pytest

import ml_forward_by_Kyarasu
import windows_sender_by_Kyarasu as sender

COLS = ["window_start", "window_end", "samples", "coverage", "n_events", "speed"]


def _row(start, samples=200000, coverage=1.0, events=300, speed=5.0):
    return {"window_start": start, "window_end": start, "samples": samples, "coverage": coverage, "n_events": events, "speed": speed}


def test_データが少ない窓は理由つきで断る():
    assert sender.judge_window_by_Kyarasu(_row("a")) is None
    assert "samples" in sender.judge_window_by_Kyarasu(_row("a", samples=50))
    assert "coverage" in sender.judge_window_by_Kyarasu(_row("a", coverage=0.3))
    assert "休憩" in sender.judge_window_by_Kyarasu(_row("a", events=2))
    assert sender.judge_window_by_Kyarasu(_row("a", speed="")) == "特徴量が空"
    assert "休憩" in sender.judge_window_by_Kyarasu(_row("a", events=3, speed=""))      # 打鍵が少ないときは、原因(打鍵が少ない)を先に伝える


@pytest.fixture
def env(tmp_path, monkeypatch):
    day = tmp_path / "collect_data" / "kawano" / "2026-11-30"
    day.mkdir(parents=True)
    monkeypatch.setattr(sender, "COLLECT_DATA_DIR", tmp_path / "collect_data")
    monkeypatch.setattr(sender, "STATE_FILE", tmp_path / "state.json")
    forwarded, imported = [], []
    monkeypatch.setattr(ml_forward_by_Kyarasu, "enqueue_windows_by_Kyarasu", lambda user, rows: forwarded.append((user, rows)))
    return day / "windows.csv", forwarded, imported


def _write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLS)
        writer.writeheader()
        writer.writerows(rows)


def test_条件を満たす窓だけ送り_2回目は送らない(env):
    path, forwarded, imported = env
    _write(path, [_row("2026-11-30T10:00:00"), _row("2026-11-30T10:05:00", events=0), _row("2026-11-30T10:10:00")])
    hub = lambda user, rows: imported.append((user, rows))
    first = sender.send_new_windows_by_Kyarasu("kawano", import_to_hub=hub)
    assert first["sent"] == 2 and len(first["skipped"]) == 1
    assert [r["window_start"] for r in forwarded[0][1]] == ["2026-11-30T10:00:00", "2026-11-30T10:10:00"]
    assert sender.send_new_windows_by_Kyarasu("kawano", import_to_hub=hub)["sent"] == 0
    # 新しい窓が増えたら、その分だけ送る
    _write(path, [_row("2026-11-30T10:00:00"), _row("2026-11-30T10:05:00", events=0), _row("2026-11-30T10:10:00"), _row("2026-11-30T10:15:00")])
    assert sender.send_new_windows_by_Kyarasu("kawano", import_to_hub=hub)["sent"] == 1


def test_林のDBへの保存に失敗したら_送った扱いにせず_次にやり直す(env):
    path, forwarded, _ = env
    _write(path, [_row("2026-11-30T10:00:00")])
    def broken(user, rows):
        raise RuntimeError("DB が使えない")
    with pytest.raises(RuntimeError):
        sender.send_new_windows_by_Kyarasu("kawano", import_to_hub=broken)
    assert forwarded == []
    assert sender.send_new_windows_by_Kyarasu("kawano", import_to_hub=lambda u, r: None)["sent"] == 1


def test_個人用MLには_数値を数にして送る(env):
    path, forwarded, imported = env
    _write(path, [_row("2026-11-30T10:00:00")])
    sender.send_new_windows_by_Kyarasu("kawano", import_to_hub=lambda user, rows: imported.append(rows))
    sent = forwarded[0][1][0]
    assert sent["speed"] == 5.0 and sent["n_events"] == 300 and sent["window_start"] == "2026-11-30T10:00:00"
