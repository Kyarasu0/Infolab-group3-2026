"""
Raspberry Pi の代わりにダミーデータを送るスクリプト（動作確認用）

使い方:
    python dummy_sender.py                       # 10秒ごとに1件ずつ送り続ける（Ctrl+C で終了）
    python dummy_sender.py --fast --count 30     # 待たずに30件まとめて送る
    python dummy_sender.py --url http://192.168.0.10:8000 --user hayashi --device pi-01

標準ライブラリだけで動くので、Raspberry Pi 側の送信処理の参考にもなる。
"""

import argparse
import json
import random
import time
import urllib.error
import urllib.request

WINDOW_SEC = 10


def make_record(user_id: str, device_id: str, started_at_ms: int) -> dict:
    typing = random.random() > 0.2  # 2割くらいは打っていない10秒
    count = random.randint(25, 70) if typing else 0
    return {
        "user_id": user_id,
        "device_id": device_id,
        "started_at_ms": started_at_ms,
        "duration_sec": WINDOW_SEC,
        "vib_per_sec": count / WINDOW_SEC,
        "vib_count": count,
        "magnitude": round(random.uniform(0.2, 0.6), 3) if typing else 0.0,
        "noise_level": round(random.uniform(0.005, 0.02), 4),
        "spectral_centroid_hz": round(random.uniform(80, 200), 1) if typing else None,
        "peak_freq_hz": round(random.uniform(40, 150), 1) if typing else None,
    }


def post(url: str, records: list[dict]) -> dict:
    data = json.dumps({"records": records}).encode()
    req = urllib.request.Request(
        url + "/api/v1/windows", data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=5) as res:
        return json.loads(res.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--user", default="hayashi")
    ap.add_argument("--device", default="pi-01")
    ap.add_argument("--fast", action="store_true", help="待たずにまとめて送る")
    ap.add_argument("--count", type=int, default=30, help="--fast のときに送る件数")
    args = ap.parse_args()

    if args.fast:
        start = int(time.time() * 1000) - args.count * WINDOW_SEC * 1000
        recs = [make_record(args.user, args.device, start + i * WINDOW_SEC * 1000) for i in range(args.count)]
        print("送信:", post(args.url, recs))
        print("同じデータを再送:", post(args.url, recs), "← duplicates に数えられ、保存されない")
        return

    pending: list[dict] = []  # 送れなかったデータをためておく
    while True:
        started = int(time.time() * 1000)
        time.sleep(WINDOW_SEC)
        pending.append(make_record(args.user, args.device, started))
        try:
            print(time.strftime("%H:%M:%S"), post(args.url, pending), f"({len(pending)}件)")
            pending.clear()
        except urllib.error.HTTPError as e:
            # 形式の誤りなど（422）は再送しても直らないので、内容を表示して捨てる
            print(time.strftime("%H:%M:%S"), "サーバがデータを拒否:", e.code, e.read().decode())
            pending.clear()
        except (urllib.error.URLError, TimeoutError) as e:
            print(time.strftime("%H:%M:%S"), "送信失敗。次回まとめて再送します:", e)


if __name__ == "__main__":
    main()