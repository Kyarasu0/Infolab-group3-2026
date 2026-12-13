"""collect.py の代わり（林のテスト用）。本物と同じく、start で準備をしてから裏の計測（run）を起動し、状態ファイルに pid を残す。
すでに run が動いていれば「すでに計測中です」と言って何もしない。stop は run を止める。"""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path.cwd()
STATE = HERE / ".collect_state.json"
CALIB_SEC = float(os.environ.get("FAKE_CALIB_SEC", "0.6"))


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except (OSError, TypeError):
        return False


def load():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


cmd = sys.argv[1]
with open(HERE / "calls.txt", "a", encoding="utf-8") as f:
    f.write(cmd + "\n")
with open(HERE / "args.txt", "a", encoding="utf-8") as f:       # 受け取った引数（--sensor の確認用）
    f.write(" ".join(sys.argv[1:]) + "\n")
if cmd == "start":
    st = load()
    if st and alive(st.get("pid")):
        print("すでに計測中です（test）。止めるには python3 collect.py stop", flush=True)
        sys.exit(0)
    print("キャリブレーション：5秒間、MacBook とセンサに触れないでください", flush=True)
    time.sleep(CALIB_SEC)
    print("続けて、ノイズ除去の基準を決めます。合図のあと30秒間、普段どおりに文章を打ってください", flush=True)
    print("  ▶ 打ってください", flush=True)
    time.sleep(CALIB_SEC)
    print("  ■ 終了。手を止めてください", flush=True)
    print("  打鍵 40 回から基準を決定：大きさの上限 800 mg、周波数の重心 150〜300 Hz", flush=True)
    run = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True)
    STATE.write_text(json.dumps({"name": sys.argv[3], "started": "2026-12-06T00:00:00+09:00", "pid": run.pid}), encoding="utf-8")
    print("\n計測を始めました。", flush=True)
elif cmd == "stop":
    st = load()
    if not st or not alive(st.get("pid")):
        print("計測は動いていません")
        sys.exit(0)
    os.kill(st["pid"], signal.SIGTERM)
    print("計測を止めました")
