"""
AI の代わりに仮の疲労度を送るダミーの推定器（動作確認用）

川野くんの AI ができるまでの代わり。一定間隔で、データが届いている全員について
「連続作業時間が長いほど疲労度が上がる」という単純なルールで疲労度を作り、
決めた形式（推定結果）で Backend に送る。

使い方:
    python dummy_estimator.py                    # 60秒ごとに推定を送る
    python dummy_estimator.py --interval 10 --ramp 3   # 10秒ごと、3分で疲労度が最大になる（確認用）

標準ライブラリだけで動く。
"""

import argparse
import json
import random
import time
import urllib.error
import urllib.request


def get(url: str):
    with urllib.request.urlopen(url, timeout=5) as res:
        return json.loads(res.read())


def post(url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=5) as res:
        return json.loads(res.read())


def fake_fatigue(work_minutes: float, on_break: bool, ramp: float) -> float:
    """連続作業時間に比例して 0.15 → 1.0 まで上がる。休憩中は低い値。少し揺らぎを入れる"""
    base = 0.15 if on_break else 0.15 + 0.85 * min(1.0, work_minutes / ramp)
    return round(min(1.0, max(0.0, base + random.uniform(-0.05, 0.05))), 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--interval", type=float, default=60, help="推定を送る間隔（秒）")
    ap.add_argument("--ramp", type=float, default=90, help="何分の連続作業で疲労度が最大になるか")
    args = ap.parse_args()

    while True:
        try:
            now_ms = int(time.time() * 1000)
            records = []
            for u in get(args.url + "/api/v1/users"):
                st = get(f"{args.url}/api/v1/users/{u['user_id']}/status")
                if not st["has_recent_data"]:
                    continue  # 今データが届いていない人は推定しない
                fatigue = fake_fatigue(st["work_minutes"] or 0, st["on_break"], args.ramp)
                records.append({"user_id": u["user_id"], "estimated_at_ms": now_ms,
                                "fatigue": fatigue, "model": "common"})
                print(time.strftime("%H:%M:%S"), f"{u['user_id']}: 連続作業 {st['work_minutes']}分 "
                      f"→ 疲労度 {fatigue}（しきい値 {st['threshold']}）")
            if records:
                post(args.url + "/api/v1/estimates", {"records": records})
        except (urllib.error.URLError, TimeoutError) as e:
            print(time.strftime("%H:%M:%S"), "サーバにつながりません:", e)
        time.sleep(args.interval)


if __name__ == "__main__":
    main()