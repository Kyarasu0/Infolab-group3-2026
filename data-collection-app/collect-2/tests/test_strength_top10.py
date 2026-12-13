"""強さの上位10%(strength_top10_g)は、打鍵の数に関わらず出す(以前は、100回未満だと空欄だった)"""
import numpy as np
import pytest

from test_overlapping_windows import load_module


@pytest.fixture
def module(monkeypatch):
    return load_module(monkeypatch)


def _features(module, peaks):
    times = np.arange(len(peaks)) * 0.2                                       # 0.2秒おき(続いた区間になる)
    feats = [(p, 150.0, 0.1) for p in peaks]                                  # (ピーク, 周波数の重心, 低域の割合)
    row, _ = module.window_features(times, feats, 300)
    return row


def test_打鍵が100回未満でも_上位10パーセントの平均が出る(module):
    peaks = list(np.linspace(0.1, 1.0, 40))                                   # 40回 → 上位10% = 4個
    top4 = sorted(peaks, reverse=True)[:4]
    assert _features(module, peaks)["strength_top10_g"] == round(float(np.mean(top4)), 5)


def test_打鍵が10回未満でも_最低1個_最大値が出る(module):
    assert _features(module, [0.2, 0.5, 0.3])["strength_top10_g"] == 0.5
    assert _features(module, [0.4])["strength_top10_g"] == 0.4


def test_打鍵が0回なら空欄(module):
    assert _features(module, [])["strength_top10_g"] == ""


def test_打鍵が100回以上でも_今までと同じ値(module):
    peaks = list(np.linspace(0.1, 1.0, 100))                                  # 100回 → 上位10% = 10個(ceil でも、今までの len//10 と同じ)
    assert _features(module, peaks)["strength_top10_g"] == round(float(np.mean(sorted(peaks, reverse=True)[:10])), 5)


def test_設定から_最小の打鍵数は無くなった(module):
    assert "min_events_top10" not in module.CFG
