"""collect-2: 窓を重ねて切り出す(センサの代わりに、合成した振動を返す偽の Reader で、実際にループを回す)

窓 6秒・ずらす間隔 3秒 にして、数秒だけ動かす(窓を重ねる設定は、既定では使わない。試験用の機能として、動きを確かめておく)。
"""
import csv
import importlib.util
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

COLLECT_2 = Path(__file__).resolve().parents[1] / "collect.py"
RATE, SCALE = 800, 1 / 256


def load_module(monkeypatch, window_sec=6, hop_sec=3):
    monkeypatch.setenv("COLLECT_WINDOW_SEC", str(window_sec))
    monkeypatch.setenv("COLLECT_HOP_SEC", str(hop_sec))
    spec = importlib.util.spec_from_file_location("collect2_under_test", COLLECT_2)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeReader:
    """センサの代わり: 800Hz で、小さな雑音と、0.2秒ごとの打鍵の振動(減衰する波)を、時刻から決まる値で返す"""
    def __init__(self, log, sensor):
        self.rate, self.range, self.SCALE, self.errors = RATE, 4, SCALE, 0

    def start(self):
        self.wall0 = time.time()

    def now(self):
        return time.time()

    def get(self, t_from, t_to):
        t = np.arange(np.ceil(t_from * RATE), np.floor(t_to * RATE)) / RATE
        phase = (t % 0.2)[:, None]
        ring = 0.4 * np.exp(-phase * 60) * np.sin(2 * np.pi * 120 * phase) * np.array([1.0, 0.6, 0.3])
        xyz = np.array([0.0, 0.0, 1.0]) + ring + np.random.default_rng(0).normal(0, 0.004, (len(t), 3))
        return t, np.round(xyz / SCALE).astype(np.int32), float(RATE), 0

    def trim(self, t_keep):
        pass

    def stop(self):
        pass


def write_state(module, tmp_path, name="tester"):
    calibration = {"threshold_g": 0.05, "gravity": [0.0, 0.0, 1.0], "noise_mg": 5.0, "effective_rate_hz": RATE,
                   "amp_max_g": None, "centroid_lo_hz": None, "centroid_hi_hz": None, "floor_ref_g": None}
    state = {"name": name, "data_dir": str(tmp_path / "out"), "mac": "", "note": "", "sensor": "adxl345",
             "started": "2026-01-01T00:00:00+00:00", "calibration": calibration, "config": {}, "version": "test"}
    Path(module.STATE).write_text(json.dumps(state), encoding="utf-8")


def run_for(module, seconds):
    """cmd_run を、メインスレッドで動かし、数秒後に SIGTERM(stop と同じ)で止める"""
    saved = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGINT)}
    timer = threading.Timer(seconds, lambda: os.kill(os.getpid(), signal.SIGTERM))
    timer.start()
    try:
        module.cmd_run(None)
    finally:
        timer.cancel()
        import gc
        gc.enable()
        for sig, handler in saved.items():
            signal.signal(sig, handler)


@pytest.fixture
def run_result(tmp_path, monkeypatch):
    module = load_module(monkeypatch)
    monkeypatch.setattr(module, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(module, "DATA", str(tmp_path / "default-data"))
    monkeypatch.setattr(module, "Reader", FakeReader)
    write_state(module, tmp_path)
    run_for(module, 12.5)
    day = next((tmp_path / "out" / "tester").iterdir())
    return module, tmp_path, day


def read_rows(path):
    return list(csv.DictReader(open(path, encoding="utf-8")))


def starts_in_seconds(rows):
    from datetime import datetime
    return [datetime.fromisoformat(row["window_start"]).timestamp() for row in rows]


def test_窓は_ずらす間隔ごとに始まり_窓の長さだけ続く(run_result):
    _, _, day = run_result
    rows = read_rows(day / "windows.csv")
    starts = starts_in_seconds(rows)
    assert len(rows) >= 3
    assert all(abs((b - a) - 3.0) < 1e-6 for a, b in zip(starts, starts[1:]))              # 3秒ずつずれる
    assert all(int(s) % 3 == 0 for s in starts)                                              # 時計の時刻にそろう
    from datetime import datetime
    complete = [row for row in rows if float(row["coverage"]) > 0.99]
    assert complete and all(datetime.fromisoformat(r["window_end"]).timestamp() - datetime.fromisoformat(r["window_start"]).timestamp() == 6 for r in rows)


def test_隣の窓は半分重なり_打鍵が見える(run_result):
    _, _, day = run_result
    complete = [row for row in read_rows(day / "windows.csv") if float(row["coverage"]) > 0.99]
    assert len(complete) >= 1 and all(int(row["n_events"]) >= 20 for row in complete)      # 6秒に、0.2秒ごと = 約30回


def test_途中の窓も_止めるときに全部保存する(run_result):
    _, _, day = run_result
    rows = read_rows(day / "windows.csv")
    assert [float(row["coverage"]) for row in rows][-1] < 0.99                              # 最後の窓は途中まで
    assert any(float(row["coverage"]) < 0.99 for row in rows[-2:])


def test_打鍵は二重に書かれず_生データも重ならない(run_result):
    module, tmp_path, day = run_result
    events = read_rows(day / "events.csv")
    times = [row["time"] for row in events]
    assert len(times) == len(set(times)) and len(times) > 30                                # 同じ打鍵が、2つの窓に書かれない
    chunks = sorted((day / "raw").glob("*.npz"))
    assert len(chunks) >= 3
    total = 0
    spans = []
    for path in chunks:
        saved = np.load(path)
        total += len(saved["xyz"])
        spans.append((float(saved["t0"]), float(saved["t0"]) + float(saved["t_rel"][-1])))
    assert all(spans[i][1] <= spans[i + 1][0] + 0.01 for i in range(len(spans) - 1))        # 時間が重ならない
    assert abs(total / RATE - (spans[-1][1] - spans[0][0])) < 0.2                             # すき間もない(約12秒ぶん)


def test_保存先の置き場を指定でき_指定しなければ既定の場所(tmp_path, monkeypatch):
    module = load_module(monkeypatch)
    monkeypatch.setattr(module, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(module, "DATA", str(tmp_path / "default-data"))
    monkeypatch.setattr(module, "Reader", FakeReader)
    write_state(module, tmp_path)
    state = json.loads(Path(module.STATE).read_text(encoding="utf-8"))
    del state["data_dir"]
    Path(module.STATE).write_text(json.dumps(state), encoding="utf-8")
    run_for(module, 4)
    assert (tmp_path / "default-data" / "tester").is_dir() and not (tmp_path / "out").exists()


@pytest.mark.parametrize("window, hop", [(300, 0), (300, 301), (300, -1)])
def test_ずらす間隔が窓の長さを超えたり0以下だと_断る(monkeypatch, window, hop):
    module = load_module(monkeypatch, window, hop)
    with pytest.raises(SystemExit, match="ずらす間隔"):
        module.check_window_settings()


def test_既定では_5分の窓を5分ごとに切る_重ならない(monkeypatch):
    monkeypatch.delenv("COLLECT_WINDOW_SEC", raising=False)
    monkeypatch.delenv("COLLECT_HOP_SEC", raising=False)
    spec = importlib.util.spec_from_file_location("collect2_default", COLLECT_2)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert (module.CFG["window_sec"], module.CFG["window_hop_sec"]) == (300, 300)
