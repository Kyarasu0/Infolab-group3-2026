"""collect-2: 環境の基準を使って、30秒のタイピングを省く(start --reference)

静止の短い確認(ノイズ・重力の向き)が、基準に近ければ、タイピングを省く。違えば、従来どおり、タイピングの準備をする。
基準が無い・壊れているときも、従来どおり。センサの代わりに、決まった静止の測定結果を返す。
"""
import argparse
import json

import pytest

from test_overlapping_windows import load_module

REFERENCE = {"threshold_g": 0.16, "noise_threshold_g": 0.158, "detect_version": "0.4", "noise_mg": 33.0, "floor_ref_g": 0.02, "gravity": [0.49, 0.01, 0.93], "gravity_g": 1.05, "effective_rate_hz": 1600.0,
             "amp_max_g": 0.8, "centroid_lo_hz": 140.0, "centroid_hi_hz": 250.0, "peak_median_g": 0.3, "based_on": 5}


def _quiet(noise_mg=33.5, gravity=(0.49, 0.01, 0.93)) -> dict:
    return {"threshold_g": 0.158, "noise_mg": noise_mg, "floor_ref_g": 0.021, "gravity": list(gravity), "gravity_g": 1.05, "effective_rate_hz": 1590.0, "fifo_overflow": 0}


@pytest.fixture
def module(tmp_path, monkeypatch):
    module = load_module(monkeypatch)
    monkeypatch.setattr(module, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(module, "ntp_synced", lambda: True)
    monkeypatch.setattr(module.time, "sleep", lambda seconds: None)

    class FakeProcess:                                                         # 裏の計測(run)は、起動しない
        pid = 424242
        def __init__(self, *args, **kwargs): pass
        def poll(self): return None

    monkeypatch.setattr(module.subprocess, "Popen", FakeProcess)
    return module


def _args(tmp_path, reference="") -> argparse.Namespace:
    return argparse.Namespace(name="tester", mac="", note="", data_dir=str(tmp_path / "out"), sensor="adxl345", bandpass=None, reference=reference)


def _write_reference(tmp_path, **changes) -> str:
    path = tmp_path / "reference.json"
    path.write_text(json.dumps({**REFERENCE, **changes}), encoding="utf-8")
    return str(path)


def _run(module, monkeypatch, tmp_path, quiet, reference, capsys):
    typing_calls = []
    monkeypatch.setattr(module, "quiet_measure", lambda sec, sensor: dict(quiet))
    monkeypatch.setattr(module, "record", lambda sec, sensor: typing_calls.append(sec) or (_ for _ in ()).throw(RuntimeError("タイピングの計測に入った")))
    try:
        module.cmd_start(_args(tmp_path, reference))
    except RuntimeError:
        pass
    return typing_calls, capsys.readouterr().out


def test_基準に近ければ_タイピングを省き_基準を計測に渡す(module, monkeypatch, tmp_path, capsys):
    typing_calls, out = _run(module, monkeypatch, tmp_path, _quiet(), _write_reference(tmp_path), capsys)
    assert typing_calls == [] and "環境の基準を使います（直近5回の中央値）" in out and "打ってください" not in out
    calibration = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))["calibration"]
    assert calibration["from_reference"] is True and calibration["reference_based_on"] == 5
    assert (calibration["threshold_g"], calibration["amp_max_g"], calibration["centroid_lo_hz"]) == (0.16, 0.8, 140.0)       # 基準の値
    assert (calibration["noise_mg"], calibration["effective_rate_hz"]) == (33.5, 1590.0)                                    # 今回の静止の測定の値
    assert (calibration["noise_threshold_g"], calibration["detect_version"]) == (0.158, "0.4")                               # 数え方の版も引き継ぐ


@pytest.mark.parametrize("old", [{"detect_version": None}, {"detect_version": "0.3"}])
def test_前の版の数え方で作った基準は使わず_タイピングの準備をする(module, monkeypatch, tmp_path, capsys, old):
    # v0.3 の基準は、閾値が静止時のノイズだけで決まっている(ADXL355 では約2 mg と低すぎ、速い打鍵を取りこぼす)。そのまま使わない
    typing_calls, out = _run(module, monkeypatch, tmp_path, _quiet(), _write_reference(tmp_path, **old), capsys)
    assert typing_calls == [30.0] and "前の版の数え方" in out and "打ってください" in out


@pytest.mark.parametrize("quiet,reason", [
    (_quiet(noise_mg=45.0), "静止時ノイズ"),                                    # 基準 33 mg の ±25%(24.8〜41.3)の外
    (_quiet(gravity=(0.20, 0.01, 0.98)), "傾き"),                               # 傾きが 5° より大きくずれた(貼り直した・PC の角度が違う)
])
def test_基準と違えば_従来どおりタイピングの準備をする(module, monkeypatch, tmp_path, capsys, quiet, reason):
    typing_calls, out = _run(module, monkeypatch, tmp_path, quiet, _write_reference(tmp_path), capsys)
    assert typing_calls == [30.0] and "環境の基準と違います" in out and reason in out and "打ってください" in out


def test_基準が無い_壊れている_足りないときも_従来どおり(module, monkeypatch, tmp_path, capsys):
    broken = tmp_path / "broken.json"
    broken.write_text("{ここは壊れている", encoding="utf-8")
    for reference in ("", str(tmp_path / "nothing.json"), str(broken), _write_reference(tmp_path, amp_max_g=None)):
        typing_calls, out = _run(module, monkeypatch, tmp_path, _quiet(), reference, capsys)
        assert typing_calls == [30.0], reference
        assert ("基準を読めません" in out or "足りない項目" in out) == (reference != "")


def test_許容範囲の内側と外側の境目(module):
    ok, _ = module.check_against_reference(_quiet(noise_mg=33.0 * 1.24), REFERENCE)
    assert ok
    ok, why = module.check_against_reference(_quiet(noise_mg=33.0 * 1.26), REFERENCE)
    assert not ok and "静止時ノイズ" in why
    ok, why = module.check_against_reference(_quiet(noise_mg=33.0 * 0.70), REFERENCE)                       # 小さすぎるのも、違う(センサの接触が変わった)
    assert not ok


def test_閾値決めの計測は_静止だけ測り_タイピングの準備をしない(module, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(module, "quiet_measure", lambda sec, sensor: _quiet())
    monkeypatch.setattr(module, "record", lambda sec, sensor: (_ for _ in ()).throw(RuntimeError("タイピングの計測に入った")))
    args = _args(tmp_path); args.tuning = True
    module.cmd_start(args)
    out = capsys.readouterr().out
    assert "閾値決めの計測です" in out and "打ってください" not in out and "計測を始めました" in out
    calibration = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))["calibration"]
    assert calibration["tuning"] is True and calibration["threshold_g"] == 0.158


@pytest.mark.parametrize("quiet,warned", [(_quiet(), False), (_quiet(gravity=(0.20, 0.01, 0.98)), True)])
def test_閾値を決めた環境は_静止がずれても_その閾値を使い_タイピングの準備をしない(module, monkeypatch, tmp_path, capsys, quiet, warned):
    typing_calls, out = _run(module, monkeypatch, tmp_path, quiet, _write_reference(tmp_path, tuned=True, threshold_g=0.0046), capsys)
    assert typing_calls == [] and "環境の閾値を使います" in out and "4.6 mg" in out
    assert ("閾値を決めたときと違います" in out) is warned
    calibration = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))["calibration"]
    assert calibration["tuned"] is True and calibration["threshold_g"] == 0.0046
