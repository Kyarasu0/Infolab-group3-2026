"""collect-2: 作業の開始・終了の区切りを優先する(5分は、窓の長さにすぎない)

窓は、計測の開始時刻から数え、最後の窓は、止めた時刻で終わる。作業が違えば、窓も raw/ のファイルも、別になる。
センサの代わりに、合成した振動を返す偽の Reader で、実際にループを回す(窓 6秒、ずらす間隔は窓と同じ)。
"""
import json
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from test_overlapping_windows import FakeReader, RATE, load_module, read_rows, run_for, write_state


@pytest.fixture
def session_module(tmp_path, monkeypatch):
    module = load_module(monkeypatch, window_sec=6, hop_sec=6)
    monkeypatch.setattr(module, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(module, "DATA", str(tmp_path / "default-data"))
    monkeypatch.setattr(module, "Reader", FakeReader)
    return module


def _day(tmp_path) -> Path:
    return next((tmp_path / "out" / "tester").iterdir())


def _seconds(text: str) -> float:
    return datetime.fromisoformat(text).timestamp()


def test_窓は計測の開始から数え_最後の窓は止めた時刻で終わる(tmp_path, session_module):
    write_state(session_module, tmp_path)
    started = time.time()
    run_for(session_module, 8.5)                                                   # 6秒の窓が1つ + 途中の窓
    stopped = time.time()
    rows = read_rows(_day(tmp_path) / "windows.csv")
    assert len(rows) == 2
    first, last = rows
    assert abs(_seconds(first["window_start"]) - started) <= 2.5                    # 開始は、時計の6秒区切りではなく、計測の開始時刻
    assert abs(_seconds(first["window_end"]) - _seconds(first["window_start"]) - 6) <= 1.0 and float(first["coverage"]) > 0.9
    assert abs(_seconds(last["window_start"]) - _seconds(first["window_end"])) <= 1.0     # 窓は、続けて切る
    assert abs(_seconds(last["window_end"]) - stopped) <= 2.0                       # 最後の窓は、止めた時刻で終わる
    assert _seconds(last["window_end"]) - _seconds(last["window_start"]) < 5.5 and float(last["coverage"]) < 0.9


def test_同じ時計の窓に2つの作業が入っても_窓もファイルも別になり上書きされない(tmp_path, monkeypatch):
    module = load_module(monkeypatch, window_sec=300, hop_sec=300)                 # 既定の5分の窓。2回とも、同じ時計の5分区切りの中に入る
    monkeypatch.setattr(module, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(module, "Reader", FakeReader)
    write_state(module, tmp_path)
    run_for(module, 4)
    time.sleep(1.2)                                                                # 2つ目は、別の開始時刻になる(同じ秒で始まらない)
    run_for(module, 4)

    day = _day(tmp_path)
    rows = read_rows(day / "windows.csv")
    assert len(rows) == 2 and rows[0]["window_start"] != rows[1]["window_start"]    # 窓の開始が、作業ごとに違う
    assert _seconds(rows[0]["window_end"]) <= _seconds(rows[1]["window_start"]) + 1.0      # 窓が、作業をまたがない(混ざらない)
    files = sorted((day / "raw").glob("*.npz"))
    assert len(files) == 2                                                          # 作業ごとに、別のファイル(上書きされない)
    lengths = [len(np.load(path)["xyz"]) / RATE for path in files]
    assert all(2.5 <= length <= 5.5 for length in lengths)                         # どちらも、約4秒ぶんが残っている
    events = read_rows(day / "events.csv")
    for row in rows:                                                                # 打鍵は、自分の作業の窓の範囲にだけ入る
        start, end = _seconds(row["window_start"]) - 1, _seconds(row["window_end"]) + 1
        inside = [e for e in events if e["window_start"] == row["window_start"]]
        assert inside and all(start <= _seconds(e["time"]) <= end for e in inside)


def test_状態ファイルに_窓の数え始めを足し_ほかの項目は消さない(tmp_path, session_module):
    write_state(session_module, tmp_path)
    state = json.loads(Path(session_module.STATE).read_text(encoding="utf-8"))
    state["pid"] = 12345
    Path(session_module.STATE).write_text(json.dumps(state), encoding="utf-8")
    run_for(session_module, 2.5)
    after = json.loads(Path(session_module.STATE).read_text(encoding="utf-8"))
    assert after["measure_start_epoch"] > 1_700_000_000 and after["name"] == "tester"
    assert after["pid"] is None or after["pid"] == 12345          # 止めるときに、この計測の pid を消すのは、元からの動き。ほかの項目が消えていないこと
