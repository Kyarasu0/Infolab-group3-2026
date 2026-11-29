#!/usr/bin/env bash
# 追加理由: センシングアプリを、決まった手順で停止できる入口が無かったため
# センシングアプリを止める。記録中の CSV は、1行ごとに書き出されているので、そのまま止めてよい。使い方: sensing_application/stop.sh
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
PID_FILE=".sensing.pid"
if [[ ! -f "$PID_FILE" ]] || ! kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  rm -f "$PID_FILE"
  echo "[sensing] 動いていません"
  exit 0
fi
PID="$(cat "$PID_FILE")"
kill -TERM "$PID" 2>/dev/null || true           # 裏で動かしたものは、Ctrl+C(INT)を無視するので、TERM で止める
for _ in $(seq 1 20); do
  kill -0 "$PID" 2>/dev/null || break
  sleep 0.5
done
if kill -0 "$PID" 2>/dev/null; then
  kill -9 "$PID" 2>/dev/null || true
  echo "[sensing] 止まらなかったので、強制的に止めました(PID $PID)"
else
  echo "[sensing] 止めました(PID $PID)"
fi
rm -f "$PID_FILE"
