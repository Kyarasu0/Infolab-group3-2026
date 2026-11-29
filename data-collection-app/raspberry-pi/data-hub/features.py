"""
生データ（x・y・z、単位 g）から、10秒ごとの集計値を計算する

★ 打鍵の検出方法を変えるときは、このファイルだけを差し替える ★
  ・ALGO_VERSION を新しい名前に変える（例："threshold-v1" → "nakanishi-v1"）
  ・window_values() の引数と戻り値の形はそのままにする
  ・差し替えたら POST /api/v1/raw/reaggregate で、過去の生データから集計値を作り直せる

今の方法（threshold-v1）は raw_check.py・noise_check.py と同じ考え方:
  1. 0.1秒の移動平均を引いて、重力などのゆっくりした成分を除く
  2. 3軸をまとめた揺れの大きさ [mg] にする
  3. しきい値を超えたところを「山（打鍵の振動）」として数える（50ms 以内に続く超えは同じ山）
"""

import os
from typing import Optional

import numpy as np

ALGO_VERSION = "threshold-v1"
THRESHOLD_MG = float(os.getenv("AGG_THRESHOLD_MG", 171))   # 打鍵とみなす揺れの大きさ [mg]


def params() -> dict:
    """集計値と一緒に記録する、検出方法の設定"""
    return {"algo": ALGO_VERSION, "threshold_mg": THRESHOLD_MG}


# ---------------- 部品 ----------------
def vibration_mg(xyz: np.ndarray, fs: float):
    """重力などを除いた各軸の値（hp）と、3軸をまとめた揺れの大きさ [mg]（mag）を返す"""
    w = max(1, int(0.1 * fs))
    kernel = np.ones(w) / w
    slow = np.column_stack([
        np.convolve(np.pad(xyz[:, i], (w // 2, w - 1 - w // 2), mode="edge"), kernel, mode="valid")
        for i in range(3)
    ])
    hp = xyz - slow
    return hp, np.sqrt((hp ** 2).sum(axis=1)) * 1000


def find_peaks(mag: np.ndarray, fs: float, threshold_mg: float):
    """山の始まりの位置と、その山の高さ（50ms 以内の最大）[mg] を返す"""
    above = np.flatnonzero(mag > threshold_mg)
    if len(above) == 0:
        return np.array([], int), np.array([], float)
    gap = int(0.05 * fs)
    starts = above[np.insert(np.diff(above) > gap, 0, True)]
    heights = np.array([mag[s:s + gap + 1].max() for s in starts])
    return starts, heights


def spectrum_of_peaks(hp: np.ndarray, starts: np.ndarray, fs: float, n: int = 64):
    """各山の直後 n サンプル（約80ms）の周波数成分を平均し、スペクトル重心とピーク周波数 [Hz] を返す"""
    segs = [hp[s:s + n] for s in starts if s + n <= len(hp)]
    if not segs:
        return None, None
    win = np.hanning(n)[:, None]
    power = np.mean([(np.abs(np.fft.rfft(seg * win, axis=0)) ** 2).sum(axis=1) for seg in segs], axis=0)
    freq = np.fft.rfftfreq(n, 1 / fs)
    power, freq = power[1:], freq[1:]          # 0Hz（直流）は除く
    if power.sum() <= 0:
        return None, None
    centroid = float((freq * power).sum() / power.sum())
    return round(centroid, 1), round(float(freq[np.argmax(power)]), 1)


# ---------------- 集計（aggregator.py から呼ばれる） ----------------
def window_values(t: np.ndarray, xyz: np.ndarray, fs: float, w_start: float, window_sec: float) -> Optional[dict]:
    """
    1つの10秒の集計値を計算する。

    引数:
      t          : 各サンプルの時刻（UNIX秒）。10秒の前後も少し含む（移動平均を途切れさせないため）
      xyz        : 各サンプルの x・y・z [g]（t と同じ長さ）
      fs         : 計測の回数 [Hz]
      w_start    : その10秒の開始時刻（UNIX秒）
      window_sec : 区切りの長さ [秒]
    戻り値:
      その10秒にサンプルがなければ None。あれば次の項目の dict
      vib_count, vib_per_sec, magnitude [mg], noise_level [mg],
      spectral_centroid_hz, peak_freq_hz, coverage（10秒のうちデータがあった割合）
    """
    hp, mag = vibration_mg(xyz, fs)
    inside = (t >= w_start) & (t < w_start + window_sec)
    if not inside.any():
        return None
    idx = np.flatnonzero(inside)
    lo, hi = idx[0], idx[-1] + 1
    starts, heights = find_peaks(mag[lo:hi], fs, THRESHOLD_MG)
    count = len(starts)
    quiet = np.ones(hi - lo, bool)                       # 山以外の部分（静止時ノイズの目安）
    for s in starts:
        quiet[max(0, s - int(0.02 * fs)): s + int(0.1 * fs)] = False
    noise = float(np.median(mag[lo:hi][quiet])) if quiet.any() else float(np.median(mag[lo:hi]))
    centroid, peak_f = spectrum_of_peaks(hp[lo:hi], starts, fs)
    return {
        "vib_count": count,
        "vib_per_sec": round(count / window_sec, 2),
        "magnitude": round(float(np.percentile(heights, 90)), 1) if count else 0.0,   # 上位寄りの山の高さ [mg]
        "noise_level": round(noise, 1),
        "spectral_centroid_hz": centroid,
        "peak_freq_hz": peak_f,
        "coverage": round(int(inside.sum()) / (fs * window_sec), 3),
    }
