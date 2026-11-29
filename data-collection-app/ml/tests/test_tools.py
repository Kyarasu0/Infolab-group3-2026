"""試験用のデータ複製ツールのテスト"""
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

from functions import backend_settings, data_store

SPEC = importlib.util.spec_from_file_location("multiply_windows", Path(__file__).resolve().parents[1] / "tools" / "multiply_windows.py")
tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tool)


def test_N倍にしても_時刻と番号が重ならず_元のDBは変わらない(tmp_path, monkeypatch):
    monkeypatch.setattr(backend_settings, "DATA_DB_PATH", tmp_path / "ml.db")
    data_store.save_windows("kawano", [{"window_start": "2026-11-30T10:00:00+09:00", "window_end": "2026-11-30T10:01:00+09:00", "speed": "5.2"}])
    data_store.save_session({"id": 1, "user_id": "kawano", "status": "ended", "started_at_ms": 1000, "ended_at_ms": 9000, "answers": [
        {"phase": "start", "answered_at_ms": 1000, "fatigue": 1, "stress": 1}, {"phase": "end", "answered_at_ms": 9000, "fatigue": 2, "stress": 1}]})
    before = (tmp_path / "ml.db").read_bytes()

    counts = tool.multiply(tmp_path / "ml.db", tmp_path / "ml-test.db", 3)
    assert counts == {"windows": 3, "sessions": 3, "answers": 6}
    assert (tmp_path / "ml.db").read_bytes() == before                        # 元は変えない
    with sqlite3.connect(tmp_path / "ml-test.db") as db:
        starts = [row[0] for row in db.execute("SELECT window_start FROM windows ORDER BY window_start")]
        assert len(set(starts)) == 3 and starts[1].startswith("2026-12-01") and starts[2].startswith("2026-12-02")
        assert json.loads(db.execute("SELECT values_json FROM windows ORDER BY window_start LIMIT 1 OFFSET 1").fetchone()[0])["window_start"] == starts[1]
        assert [row[0] for row in db.execute("SELECT session_id FROM sessions ORDER BY session_id")] == [1, 1_000_001, 2_000_001]
        assert db.execute("SELECT answered_at_ms FROM answers WHERE session_id = 1000001 AND phase = 'end'").fetchone()[0] == 9000 + tool.DAY_MS


def test_倍数は1以上(tmp_path):
    with pytest.raises(ValueError):
        tool.multiply(tmp_path / "a.db", tmp_path / "b.db", 0)


def test_答えを振り分けると_複製の終了時の答えが変わり_最後の窓だけずれる(tmp_path, monkeypatch):
    monkeypatch.setattr(backend_settings, "DATA_DB_PATH", tmp_path / "ml.db")
    data_store.save_windows("kawano", [{"window_start": f"2026-11-30T10:0{i}:00+09:00", "window_end": f"2026-11-30T10:0{i + 1}:00+09:00", "speed": "10"} for i in range(5)])
    data_store.save_session({"id": 1, "user_id": "kawano", "status": "ended", "started_at_ms": 1000, "ended_at_ms": 9000, "answers": [
        {"phase": "start", "answered_at_ms": 1000, "fatigue": 3, "stress": 3}, {"phase": "end", "answered_at_ms": 9000, "fatigue": 4, "stress": 4}]})
    tool.multiply(tmp_path / "ml.db", tmp_path / "ml-test.db", 3, spread_states=True, jitter=0.0)
    with sqlite3.connect(tmp_path / "ml-test.db") as db:
        end = lambda sid: db.execute("SELECT fatigue, stress FROM answers WHERE session_id = ? AND phase = 'end'", (sid,)).fetchone()
        start = lambda sid: db.execute("SELECT fatigue, stress FROM answers WHERE session_id = ? AND phase = 'start'", (sid,)).fetchone()
        assert (end(1), end(1_000_001), end(2_000_001)) == ((4, 4), (5, 1), (1, 5))     # 元はそのまま、複製は 疲労だけ・ストレスだけ
        assert start(1) == (3, 3) and start(1_000_001) == (1, 1)                          # 複製の開始時は、低くする
        speeds = [json.loads(v)["speed"] for (v,) in db.execute("SELECT values_json FROM windows ORDER BY window_start")]
    assert speeds[:5] == ["10"] * 5                                                     # 元の窓は、変わらない
    assert speeds[5:9] == [10.0] * 4 and speeds[9] == pytest.approx(16.0)               # 複製(疲労): 最後の窓だけ 1.6 倍


FAKE = importlib.util.spec_from_file_location("fake_dataset", Path(__file__).resolve().parents[1] / "tools" / "fake_dataset.py")
fake = importlib.util.module_from_spec(FAKE)
FAKE.loader.exec_module(fake)


def _dump(path):
    with sqlite3.connect(path) as db:
        return [list(db.execute(f"SELECT * FROM {table} ORDER BY 1, 2, 3")) for table in ("windows", "sessions", "answers")]


def test_捏造データは_同じ種なら同じで_窓は答えの間に入り_重ならない(tmp_path):
    counts = fake.generate(tmp_path / "a.db", sessions=12, seed=3)
    fake.generate(tmp_path / "b.db", sessions=12, seed=3)
    assert _dump(tmp_path / "a.db") == _dump(tmp_path / "b.db") and counts["sessions"] == 12
    with sqlite3.connect(tmp_path / "a.db") as db:
        starts = [row[0] for row in db.execute("SELECT window_start FROM windows")]
        assert len(starts) == len(set(starts)) == counts["windows"]
        for session_id, started, ended in db.execute("SELECT session_id, started_at_ms, ended_at_ms FROM sessions"):
            phases = [row[0] for row in db.execute("SELECT phase FROM answers WHERE session_id = ? ORDER BY answered_at_ms", (session_id,))]
            assert phases[0] == "start" and phases[-1] == "end" and set(phases[1:-1]) <= {"break"} and ended > started


def test_捏造データは_選定で_AEとSVMとクラスタリングのすべてを学習できる数になる(tmp_path, monkeypatch):
    monkeypatch.setattr(backend_settings, "DATA_DB_PATH", tmp_path / "fake.db")
    fake.generate(tmp_path / "fake.db", sessions=30, seed=0)
    from functions import process_loader
    layer = process_loader.load_process("01_selection_layer")
    report = layer.select(None, layer.load_settings()).report
    assert report["parts"]["autoencoder"] and report["parts"]["svm"] and len(report["parts"]["clustering"]) == 3
    assert report["windows"]["normal"] >= 60 and min(report["windows"]["abnormal"].values()) >= 6
    assert report["continuous_works"]["low_to_low"] > 0 and report["continuous_works"]["high_to_high"] > 0


def test_疲労とストレスで_特徴量が逆向きにずれる(tmp_path):
    """疲労: 打鍵数が減る / ストレス: 打鍵数が増える(後ろほど強い)"""
    import numpy as np
    rng = np.random.default_rng(0)
    base = np.mean([fake._window(rng, {}, 0.0)["n_events"] for _ in range(300)])
    tired = np.mean([fake._window(rng, {"fatigue": 1.0}, 1.0)["n_events"] for _ in range(300)])
    stressed = np.mean([fake._window(rng, {"stress": 1.0}, 1.0)["n_events"] for _ in range(300)])
    assert tired < base < stressed


def test_デモの学習は_本物のDBを使いそうなら止める(tmp_path):
    """functions を、環境変数の設定の前に読み込んでしまうと、本物のDBを使ってしまう。それを、止める"""
    import importlib
    runner_spec = importlib.util.spec_from_file_location("demo_runner", Path(__file__).resolve().parents[1] / "tools" / "demo_runner.py")
    demo_runner = importlib.util.module_from_spec(runner_spec)
    runner_spec.loader.exec_module(demo_runner)
    with pytest.raises(SystemExit, match="デモ用のDB"):
        demo_runner.learn(tmp_path / "another.db", show_in_ui=False)
