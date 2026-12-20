"""collect-2 v0.4: 打鍵の数え方(立ち上がりで数える)と、打鍵の強さから決める閾値

ADXL355 のようにノイズが小さいと、静止時から決めた閾値(約2 mg)では、前の打鍵の揺れが閾値まで下がりきらないうちに
次の打鍵が来て、2回が1回に数えられていた(12/13 の確認で検出率 57%)。合成した揺れで、v0.4 の数え方を確かめる。
"""
import numpy as np

from test_overlapping_windows import load_module

FS = 1000.0


def _typing(times, amp=0.08, tau=0.06, weak=None, seconds=None):
    """打鍵ごとに、減衰する振動(ゆっくり下がる揺れ)を足した3軸の加速度。weak: 弱い揺れ(トラックパッドなど)の時刻と大きさ"""
    n = int((seconds or (max(times) + 1.0)) * FS)
    t = np.arange(n) / FS
    rng = np.random.default_rng(0)
    xyz = np.zeros((n, 3)); xyz[:, 2] = 1.0
    xyz += rng.normal(0, 0.0004, (n, 3))                                        # 静止時ノイズ 約0.7 mg(ADXL355 相当)
    for k in times:
        m = t >= k
        d = t[m] - k
        xyz[m, 2] += amp * np.exp(-d / tau) * np.sin(2 * np.pi * 140 * d)
    for k, a in (weak or []):
        m = (t >= k) & (t < k + 0.05)
        d = t[m] - k
        xyz[m, 0] += a * np.exp(-d / 0.01) * np.sin(2 * np.pi * 120 * d)
    return t, xyz


def test_速い打鍵を1回ずつ数える(monkeypatch):
    module = load_module(monkeypatch)
    times = list(np.arange(0.5, 3.0, 0.12))                                     # 0.12 秒ごと(寿司打のような速さ)
    t, xyz = _typing(times)
    hp, mag, env = module.preprocess(xyz, FS)
    found = t[module.detect(t, env, 0.002)]
    hit = [any(abs(f - k) < 0.03 for f in found) for k in times]
    assert sum(hit) >= len(times) - 1, (len(found), len(times))


def test_閾値は打鍵の強さから決まり_弱い揺れは数えない(monkeypatch):
    module = load_module(monkeypatch)
    times = list(np.arange(0.5, 28.0, 0.3))
    weak = [(k + 0.15, 0.004) for k in times[::3]]                              # 4 mg の弱い揺れ(打鍵の間)
    t, xyz = _typing(times, weak=weak, seconds=30.0)
    ref = module.typing_reference(t, xyz, FS, 0.002)
    assert ref["detect_version"] == module.DETECT_VERSION
    assert ref["noise_threshold_g"] == 0.002 and ref["threshold_g"] > 0.005     # 静止時の閾値より上がる
    assert abs(ref["ref_events"] - len(times)) <= 2                             # 弱い揺れは数えない


def test_強い振動が少なければ_静止時の閾値のまま(monkeypatch):
    module = load_module(monkeypatch)
    t, xyz = _typing([1.0, 2.0, 3.0], seconds=5.0)
    ref = module.typing_reference(t, xyz, FS, 0.002)
    assert ref["threshold_g"] == 0.002 and ref["strong_events"] < module.CFG["min_strong_events"]


def test_離したときの振動を数えない(monkeypatch):
    """ゆっくり打つと、押した 0.1〜0.2秒後に、離したときの振動が来る(12/20 の確認: 50回打って 91回)。孤立した2つ組の後ろを除く"""
    module = load_module(monkeypatch)
    slow = []
    for k in np.arange(0.5, 10.5, 1.0):                                         # 1秒に1回: 押した → 0.12秒後に離した
        slow += [k, k + 0.12]
    flags = module.release_flags(slow)
    assert flags == [False, True] * 10


def test_速い打鍵は離したときとみなさない(monkeypatch):
    module = load_module(monkeypatch)
    fast = list(np.arange(0.5, 3.0, 0.12))                                      # 寿司打のような速さ(短い間隔が続く)
    assert not any(module.release_flags(fast)[:-1])                             # 続けて打っている途中は除かない(最後は、休みの直前なので除く)
    word = [0.5, 0.62, 0.74, 0.86, 0.98, 2.0]                                   # 単語を打って、最後のキーを離した(0.98)あと、休み
    assert module.release_flags(word) == [False, False, False, False, True, False]
