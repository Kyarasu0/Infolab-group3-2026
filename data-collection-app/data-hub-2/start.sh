#!/usr/bin/env bash
# data-hub-2 を起動する(初回は、先に setup.sh を実行する)
#
# 使い方(どこから実行してもよい):
#   data-hub-2/start.sh          # この PC だけで使う(画面: http://localhost:5180)
#   LAN=1 data-hub-2/start.sh    # 同じネットワークのスマホなどからも開ける
# 止めるときは Ctrl+C(裏で動かした、バックエンドも一緒に止まる)
#
# 環境変数:
#   COLLECT_AUTOSTART=1      スタート・作業終わりで、collect-2 の計測を動かす(センサのあるラズパイ。省略すると、計測なしで、フォームだけ試せる)
#   COLLECT_MAC              MacBook の機種名(例: "MacBook Air M2 13インチ")。計測の記録に残る(省略してよい)
#   COLLECT_DIR              collect-2 のフォルダ(既定: data-collection-app/collect-2)
#   DATA_HUB2_BACKEND_PORT   バックエンドのポート(既定 8010。data-hub は 8000、ml は 8001・8002)
#   DATA_HUB2_FRONTEND_PORT  画面のポート(既定 5180)
#   DATA_HUB2_DB             データベースの場所(既定: data-hub-2/data/data-hub-2.db)
#
# 【全体の流れ】
# 1. 初回準備の確認
# 2. バックエンドを裏で起動する(止めるときに、一緒に止める)
# 3. 画面(Vite)を起動する
set -euo pipefail

[[ -d "$HOME/apps/node/bin" ]] && export PATH="$HOME/apps/node/bin:$PATH"

# 1. 初回準備の確認
cd "$(dirname "${BASH_SOURCE[0]}")"
if [[ ! -d .venv ]] || [[ ! -d 1-Frontend/node_modules ]]; then
  echo "[start] 初回の準備が済んでいません。先に data-hub-2/setup.sh を実行してください" >&2
  exit 1
fi
BACKEND_PORT="${DATA_HUB2_BACKEND_PORT:-8010}"
FRONTEND_PORT="${DATA_HUB2_FRONTEND_PORT:-5180}"
HOST=$([[ "${LAN:-0}" == "1" ]] && echo 0.0.0.0 || echo 127.0.0.1)      # 画面の公開先。バックエンドは、画面の中継(/api)から使うので、この PC の中だけ

# 2. バックエンドを裏で起動する
PYTHONPATH=2-Backend .venv/bin/uvicorn server:app --app-dir 2-Backend --host 127.0.0.1 --port "$BACKEND_PORT" &
BACKEND_PID=$!
trap 'kill "$BACKEND_PID" 2>/dev/null || true' EXIT
[[ "${COLLECT_AUTOSTART:-0}" == "1" ]] && echo "[start] 計測(collect-2)を動かします" || echo "[start] 計測は動かしません(試し用。センサのある PC では COLLECT_AUTOSTART=1)"

# 3. 画面(Vite)を起動する
cd 1-Frontend
DATA_HUB2_BACKEND_PORT="$BACKEND_PORT" npx vite --host "$HOST" --port "$FRONTEND_PORT"
