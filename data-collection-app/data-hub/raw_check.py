"""
raw_check.py : Backend に保存された生データを1秒ごとに見て、打鍵の揺れが記録されているか確かめる

使い方（Mac で、サーバを動かしたまま別のターミナルで）:
    python raw_check.py                                   # いちばん新しい計測を表示
    python raw_check.py --session 20261115_180638_pi-01   # 計測を指定して表示

表示の見方:
    最大     : その1秒間でいちばん大きかった揺れ [mg]（重力などのゆっくりした成分は除く）
    山の数   : しきい値（初期値 171mg、ノイズ計測の閾値）を超えた回数 ≒ 打鍵の振動の回数
    グラフ   : 最大の大きさを # の数で表示（# 1個 = 50mg）
"""
import argparse
import json
import urllib.error
import urllib.request
from datetime import datetime

import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://localhost:8000")
ap.add_argument("--session", help="計測の名前（省略すると、いちばん新しい計測）")
ap.add_argument("--threshold", type=float, default=171, help="打鍵とみなす揺れの大きさ [mg]")
a = ap.parse_args()


def get(path):
    with urllib.request.urlopen(a.url + path, timeout=10) as res:
        return json.loads(res.read())


# どの計測を見るか決める
sessions = get("/api/v1/raw/sessions")
if not sessions:
    raise SystemExit("生データがまだ保存されていません")
if a.session:
    s = next((x for x in sessions if x["session_id"] == a.session), None)
    if s is None:
        raise SystemExit(f"計測 {a.session} が見つかりません")
else:
    s = max(sessions, key=lambda x: x["first_start_ms"])
n_seq = s["chunks"] + s["missing_seq"]
print(f"計測：{s['session_id']}　利用者：{s['user_id']}　{s['chunks']}件"
      f"（抜け {s['missing_seq']}件・取りこぼし {s['fifo_overflow']}回）\n")

# 1秒分ずつ取り出して、つなげる
chunks = []
for seq in range(n_seq):
    try:
        chunks.append(get(f"/api/v1/raw/{s['session_id']}/{seq}"))
    except urllib.error.HTTPError:
        print(f"  seq {seq}：データなし（抜け）")
xyz = np.column_stack([np.concatenate([c[k] for c in chunks]) for k in ("x", "y", "z")])
owner = np.concatenate([[i] * c["count"] for i, c in enumerate(chunks)])
fs = float(np.median([c["sample_rate_hz"] for c in chunks]))

# 重力などのゆっくりした成分を除き、3軸をまとめた揺れの大きさ [mg] にする（noise_check.py と同じ考え方）
w = max(1, int(0.1 * fs))
kernel = np.ones(w) / w
slow = np.column_stack([np.convolve(np.pad(xyz[:, i], (w // 2, w - 1 - w // 2), mode="edge"), kernel, mode="valid")
                        for i in range(3)])
mag = np.sqrt(((xyz - slow) ** 2).sum(axis=1)) * 1000

# しきい値を超えた「山」を数える（50ms 以内に続く超えは同じ山とみなす）
above = np.flatnonzero(mag > a.threshold)
peaks = above[np.insert(np.diff(above) > int(0.05 * fs), 0, True)] if len(above) else above

print(f"{'時刻':<10}{'seq':>4}{'最大mg':>8}{'山の数':>6}  グラフ（# 1個 = 50mg）")
for i, c in enumerate(chunks):
    m = mag[owner == i]
    n_peaks = int(np.sum(owner[peaks] == i)) if len(peaks) else 0
    clock = datetime.fromtimestamp(c["start_time_ms"] / 1000).strftime("%H:%M:%S")
    bar = "#" * min(40, int(m.max() // 50))
    print(f"{clock:<10}{c['seq']:>4}{m.max():>8.0f}{n_peaks:>6}  {bar}")

print(f"\n合計：山の数 {len(peaks)} 回（しきい値 {a.threshold:g}mg）")
