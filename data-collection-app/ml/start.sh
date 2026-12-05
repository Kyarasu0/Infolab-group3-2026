#!/usr/bin/env bash
# 2回目以降用: バックエンド(FastAPI)とフロントエンド(Vite)を、まとめて起動する
# 初回は、先に setup.sh を実行する
#
# 使い方(どこから実行してもよい):
#   ml/start.sh            # 学習モードで起動
#   ml/start.sh predict    # 予測モードで起動
# 止めるときは Ctrl+C(バックエンドも一緒に止まる)
#
# 環境変数: ML_LAN(1 で、同じネットワークの別の PC・スマホからも、API と学習の画面を開ける。既定 0)、
#           ML_ROLE(personal=個人用 / global=全体用。既定 personal)、ML_USER_ID(個人用で、対象の利用者ID。省略すると全員)、
#           ML_BACKEND_PORT(既定: 個人用 8000、全体用 8002)。そのほかの ML_* は README.md を参照
# 全体用(global)のときは、データ・学習データ・成果物の置き場を、個人用と別にする
#
# 【全体の流れ】
# 1. 引数と、作業フォルダ・初回準備の確認
# 2. バックエンドを裏で起動し、動くまで待つ
# 3. フロントエンドを起動する(終了時にバックエンドも止める)

set -euo pipefail

# 管理者権限が無いラズパイでは、Node.js を ~/apps/node に置く(あれば、使う)
[[ -d "$HOME/apps/node/bin" ]] && export PATH="$HOME/apps/node/bin:$PATH"

# 1. 引数と、作業フォルダ・初回準備の確認
MODE="${1:-train}"
if [[ "$MODE" != "train" && "$MODE" != "predict" ]]; then
  echo "使い方: start.sh [train|predict]" >&2
  exit 1
fi
cd "$(dirname "${BASH_SOURCE[0]}")"
if [[ ! -d .venv || ! -d 1-Frontend/node_modules ]]; then
  echo "[start] 初回の準備が済んでいません。先に ml/setup.sh を実行してください" >&2
  exit 1
fi
# Python 環境が壊れていたら(フォルダを移動したときなど)、分かる案内を出して止める
if ! .venv/bin/pip --version >/dev/null 2>&1; then
  echo "[start] Python 環境(.venv)が動きません。フォルダを移動・コピーしたときに、起きます。" >&2
  echo "        data-collection-app/setup.sh を、もう一度実行してください(自動で作り直します)" >&2
  exit 1
fi
export ML_ROLE="${ML_ROLE:-personal}"
if [[ "$ML_ROLE" == "global" ]]; then
  export ML_BACKEND_PORT="${ML_BACKEND_PORT:-8002}"
  export ML_DATA_DB="${ML_DATA_DB:-$PWD/data/ml-global.db}"
  export ML_TRAINING_DATA="${ML_TRAINING_DATA:-$PWD/data/training_data_global.npz}"
  export ML_ARTIFACTS_DIR="${ML_ARTIFACTS_DIR:-$PWD/artifacts-global}"
else
  export ML_BACKEND_PORT="${ML_BACKEND_PORT:-8000}"
fi   # フロントの中継先(vite.config.ts)も、これを読む

# 2. バックエンドを裏で起動し、動くまで待つ
# ML_LAN=1 のときは、同じネットワークの別の PC・スマホからも、API を開けるようにする(既定は、この PC だけ)
LAN="${ML_LAN:-${ML_FRONTEND_LAN:-0}}"
BIND_HOST=$([[ "$LAN" == "1" ]] && echo 0.0.0.0 || echo 127.0.0.1)
ML_MODE="$MODE" PYTHONPATH=. .venv/bin/uvicorn server:app --app-dir 2-Backend --host "$BIND_HOST" --port "$ML_BACKEND_PORT" &
BACKEND_PID=$!
trap 'kill "$BACKEND_PID" 2>/dev/null || true' EXIT
# ラズパイは、torch の読み込みに時間がかかるので、最大 ML_START_TIMEOUT_SEC 秒(既定 180)待つ
for _ in $(seq 1 "${ML_START_TIMEOUT_SEC:-180}"); do
  curl -sf "http://localhost:${ML_BACKEND_PORT}/api/health" >/dev/null && break
  sleep 1
done
curl -sf "http://localhost:${ML_BACKEND_PORT}/api/health" >/dev/null \
  || { echo "[start] バックエンドが起動しませんでした" >&2; exit 1; }
echo "[start] バックエンド起動: http://localhost:${ML_BACKEND_PORT}(${MODE}モード)"

# 3. フロントエンドを起動する(http://localhost:5173)
cd 1-Frontend
# ML_LAN=1 のときは、学習の画面も、同じネットワークの別の PC・スマホから開けるようにする(ラズパイに SSH でつないで起動するとき)
if [[ "$LAN" == "1" ]]; then npm run dev -- --host; else npm run dev; fi
