#!/usr/bin/env bash
# 初回用: 各プログラムの準備をする(何度実行してもよい)
#
# 使い方(どこから実行してもよい):
#   data-collection-app/setup.sh            # all: センサのないPCで試す用(data-hub + data-hub-2 + ml)
#   data-collection-app/setup.sh pi         # ラズパイ側: collect・collect-2 の点検 + data-hub + data-hub-2 + ml(個人用)
#   data-collection-app/setup.sh server     # サーバー側: ml(全体用)
# 終わったら、起動は start.sh を使う
#
# 【全体の流れ】
# 1. 引数の確認
# 2. ラズパイ側: collect の点検(pi のときだけ)
# 3. ラズパイ側: data-hub と data-hub-2 の準備
# 4. 個人用でも全体用でも同じ ml を使うので、ml の準備をする

set -euo pipefail

# 管理者権限が無いラズパイでは、Node.js を ~/apps/node に置く(あれば、使う)
[[ -d "$HOME/apps/node/bin" ]] && export PATH="$HOME/apps/node/bin:$PATH"

# 1. 引数の確認
ROLE="${1:-all}"
if [[ "$ROLE" != "all" && "$ROLE" != "pi" && "$ROLE" != "server" ]]; then
  echo "使い方: setup.sh [all|pi|server]" >&2
  exit 1
fi
cd "$(dirname "${BASH_SOURCE[0]}")"

# 2. collect の点検(センサ付きのラズパイだけ)
if [[ "$ROLE" == "pi" ]]; then
  python3 -c "import numpy" 2>/dev/null || echo "[setup] 注意: collect に numpy が必要です(pip install numpy)" >&2
  python3 -c "import smbus2" 2>/dev/null || python3 -c "import smbus" 2>/dev/null \
    || echo "[setup] 注意: センサの通信に smbus2 が必要です(pip install smbus2)" >&2
  echo "[setup] collect・collect-2 の点検: 完了(collect.py と adxl345.py は、それぞれ同じフォルダのまま使います)"
fi

# 3. data-hub の準備(ラズパイ側)
if [[ "$ROLE" == "all" || "$ROLE" == "pi" ]]; then
  (
    cd data-hub
    if [[ -d .venv ]] && ! .venv/bin/pip --version >/dev/null 2>&1; then     # フォルダを移動すると壊れる。作り直す
      echo "[setup] data-hub の Python 環境(.venv)が壊れているので、作り直します"
      rm -rf .venv
    fi
    [[ -d .venv ]] || python3 -m venv .venv
    .venv/bin/pip install -q -r requirements.txt
  )
  echo "[setup] data-hub: OK"
  data-hub-2/setup.sh
  echo "[setup] data-hub-2: OK"
fi

# 4. ml の準備(個人用・全体用で共通)
ml/setup.sh
echo "[setup] 完了。起動は data-collection-app/start.sh"
