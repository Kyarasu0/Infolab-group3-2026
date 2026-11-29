#!/usr/bin/env bash
# 2回目以降用: データ収集アプリをまとめて起動する(初回は、先に setup.sh を実行する)
#
# 使い方(どこから実行してもよい):
#   data-collection-app/start.sh          # all: センサのないPCで試す用(data-hub と ml-personal)
#   data-collection-app/start.sh pi       # ラズパイ側: collect(計測)と data-hub と ml-personal
#   data-collection-app/start.sh server   # サーバー側: ml-global(まだ空なので、何も起動しない)
# 止めるときは Ctrl+C(裏で動かしたものも一緒に止まる)
#
# 環境変数:
#   COLLECT_NAME    計測する人の名前。data-hub に登録した利用者IDと同じにする(pi のときに必須)
#   COLLECT_MAC     MacBook の機種(例: "MacBook Air M2 13インチ")
#   NOTIFY_ENABLED  0 で自動の通知を止める(既定 0。学習データを集める間は 0)
#   ML_BACKEND_PORT ml-personal の API のポート(既定 8001。data-hub は 8000 固定なので、重ならないようにしている)
#
# 【全体の流れ】
# 1. 引数と、初回準備の確認
# 2. data-hub を起動する(アンケートの画面は http://localhost:8000/app)
# 3. collect で計測を始める(pi のときだけ)
# 4. ml-personal を起動する(止めるときに、裏のものも止める)

set -euo pipefail

# 1. 引数と、初回準備の確認
ROLE="${1:-all}"
if [[ "$ROLE" != "all" && "$ROLE" != "pi" && "$ROLE" != "server" ]]; then
  echo "使い方: start.sh [all|pi|server]" >&2
  exit 1
fi
cd "$(dirname "${BASH_SOURCE[0]}")"
if [[ "$ROLE" == "server" ]]; then
  echo "[start] ml-global はまだ空なので、起動するものはありません"
  exit 0
fi
if [[ ! -d raspberry-pi/data-hub/.venv ]]; then
  echo "[start] 初回の準備が済んでいません。先に data-collection-app/setup.sh を実行してください" >&2
  exit 1
fi
if [[ "$ROLE" == "pi" && -z "${COLLECT_NAME:-}" ]]; then
  echo "[start] COLLECT_NAME(計測する人の名前)を指定してください。例: COLLECT_NAME=kawano $0 pi" >&2
  exit 1
fi
PIDS=()
trap 'for pid in "${PIDS[@]:-}"; do kill "$pid" 2>/dev/null || true; done' EXIT

# 2. data-hub を起動する
(cd raspberry-pi/data-hub && NOTIFY_ENABLED="${NOTIFY_ENABLED:-0}" .venv/bin/python main.py) &
PIDS+=($!)
echo "[start] data-hub 起動: http://localhost:8000/docs"

# 3. collect で計測を始める(裏で動き続ける。止めるときは collect.py stop)
if [[ "$ROLE" == "pi" ]]; then
  (cd raspberry-pi/collect && python3 collect.py start --name "$COLLECT_NAME" --mac "${COLLECT_MAC:-}")
fi

# 4. ml-personal を起動する(画面は http://localhost:5173)
export ML_BACKEND_PORT="${ML_BACKEND_PORT:-8001}"
raspberry-pi/ml-personal/start.sh
