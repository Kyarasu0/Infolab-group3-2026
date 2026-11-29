#!/usr/bin/env bash
# 2回目以降用: データ収集アプリをまとめて起動する(初回は、先に setup.sh を実行する)
#
# 使い方(どこから実行してもよい):
#   data-collection-app/start.sh          # all: センサのないPCで試す用(data-hub と ml-personal)
#   data-collection-app/start.sh pi       # ラズパイ側: data-hub と ml-personal。アンケートの「作業開始」で、collect(計測)も自動で動く
#   data-collection-app/start.sh server   # サーバー側: ml-global(まだ空なので、何も起動しない)
# 止めるときは Ctrl+C(裏で動かしたものも一緒に止まる)
#
# 環境変数:
#   COLLECT_MAC     MacBook の機種(例: "MacBook Air M2 13インチ")。計測の記録に残る(省略してよい)
#   NOTIFY_ENABLED  0 で自動の通知を止める(既定 0。学習データを集める間は 0)
#   ML_BACKEND_PORT ml-personal の API のポート(既定 8001。data-hub は 8000 固定なので、重ならないようにしている)
#
# 【全体の流れ】
# 1. 引数と、初回準備の確認
# 2. data-hub を起動する(アンケートの画面は http://localhost:8000/app)
# 3. 起動したあと、アンケートと学習の画面の URL を表示する(pi のときは、作業開始で collect が動くように設定する)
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
PIDS=()
trap 'for pid in "${PIDS[@]:-}"; do kill "$pid" 2>/dev/null || true; done' EXIT

# 2. data-hub を起動する(pi のときは、作業開始・終了のボタンで collect が動く・止まる。窓は5分ごとに ml-personal へ送られる)
export ML_BACKEND_PORT="${ML_BACKEND_PORT:-8001}"
COLLECT_AUTOSTART=$([[ "$ROLE" == "pi" ]] && echo 1 || echo 0) ML_PERSONAL_URL="http://localhost:${ML_BACKEND_PORT}" \
  NOTIFY_ENABLED="${NOTIFY_ENABLED:-0}" bash -c 'cd raspberry-pi/data-hub && exec .venv/bin/python main.py' &
PIDS+=($!)

# 3. URL を表示する(スマホから開くときは、同じ Wi-Fi の、この PC の IP を使う)
IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo "=================================================="
echo "  アンケート(スマホ): http://${IP:-localhost}:8000/app"
echo "  アンケート(この PC): http://localhost:8000/app"
echo "  学習の画面        : http://localhost:5173"
echo "  API の仕様        : http://localhost:8000/docs (アンケート側)、http://localhost:${ML_BACKEND_PORT}/docs (ML 側)"
[[ "$ROLE" == "pi" ]] && echo "  ※ 作業開始のあと、5秒は MacBook に触れず、合図のあと30秒、普段どおりに文章を打ってください(計測の準備)"
echo "=================================================="

# 4. ml-personal を起動する
raspberry-pi/ml-personal/start.sh
