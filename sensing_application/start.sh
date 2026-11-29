#!/usr/bin/env bash
# 追加理由: センシングアプリを、決まった手順で起動・停止できる入口(start.sh / stop.sh)が無かったため
#
# センシングアプリ(ADXL345 を800Hzで読んで、ブラウザにリアルタイムで見せる)を、裏で起動する。
#   sensing_application/start.sh            # 起動する(ラズパイで)。URL を表示する
#   sensing_application/start.sh --sim      # センサなしで、疑似データを流す(画面の確認用)
#   sensing_application/stop.sh             # 止める
# 環境変数: SENSING_PORT(既定 8003。data-collection-app のアンケート 8000・ML 8001 と重ならない値)
#
# 【注意】センサは、同時に1つのプログラムしか読めない。data-collection-app の計測(collect)が動いているあいだは、
#         このアプリを起動しない(起動を断る)。逆に、アンケートの「作業開始」で collect を始めるときは、
#         このアプリを自動で止める。
# 【注意】起動すると、すぐに raw_logs/ へ生データ(CSV)を記録する(1時間で約100MB)。使い終わったら止める。

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
PORT="${SENSING_PORT:-8003}"
PID_FILE=".sensing.pid"
LOG_FILE="sensing.log"

# 1. すでに動いていれば、何もしない
if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "[sensing] すでに動いています(PID $(cat "$PID_FILE"))。止めるには sensing_application/stop.sh"
  exit 0
fi

# 2. collect が、センサを使っていたら、断る(--sim のときは、センサを使わないので、よい)
if [[ "${1:-}" != "--sim" ]]; then
  COLLECT_STATE="../data-collection-app/collect/.collect_state.json"
  if [[ -f "$COLLECT_STATE" ]]; then
    COLLECT_PID="$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('pid') or '')" "$COLLECT_STATE" 2>/dev/null || true)"
    if [[ -n "$COLLECT_PID" ]] && kill -0 "$COLLECT_PID" 2>/dev/null; then
      echo "[sensing] data-collection-app の計測(collect、PID $COLLECT_PID)が、センサを使っています。" >&2
      echo "          先に data-collection-app/collect/stop.sh で止めてください(同時には使えません)" >&2
      exit 1
    fi
  fi
fi

# 3. ポートが使われていたら、断る
if ss -ltn 2>/dev/null | awk '{print $4}' | grep -qE ":${PORT}$"; then
  echo "[sensing] ポート ${PORT} は、すでに使われています。SENSING_PORT で別の番号を指定してください" >&2
  exit 1
fi

# 4. 裏で起動する(SSH を切っても動き続ける)
(setsid nohup python3 server.py --port "$PORT" "$@" > "$LOG_FILE" 2>&1 & echo $! > "$PID_FILE")
sleep 2
if ! kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "[sensing] 起動に失敗しました。$LOG_FILE を見てください:" >&2
  tail -5 "$LOG_FILE" >&2
  rm -f "$PID_FILE"
  exit 1
fi
IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo "[sensing] 起動しました(PID $(cat "$PID_FILE"))"
echo "  センシングアプリ: http://${IP:-localhost}:${PORT}"
echo "  止めるとき      : sensing_application/stop.sh   ログ: sensing_application/$LOG_FILE"
echo "  ※ 他の端末から開けないときは、ラズパイで、同じ LAN にだけ開ける: sudo ufw allow from 192.168.11.0/24 to any port ${PORT} proto tcp"
