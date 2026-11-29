#!/usr/bin/env bash
# 初回用: 各プログラムの準備をする(何度実行してもよい)
#
# 使い方(どこから実行してもよい):
#   data-collection-app/setup.sh          # all: センサのないPCで試す用(data-hub + ml-personal)
#   data-collection-app/setup.sh pi       # ラズパイ側: collect の点検 + data-hub + ml-personal
#   data-collection-app/setup.sh server   # サーバー側: ml-global(まだ空なので、何もしない)
# 終わったら、起動は start.sh を使う
#
# 【全体の流れ】
# 1. 引数の確認
# 2. ラズパイ側: collect の点検(pi のときだけ)
# 3. ラズパイ側: data-hub と ml-personal の準備
# 4. サーバー側: ml-global の準備(まだ空)

set -euo pipefail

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
  echo "[setup] collect の点検: 完了(collect.py と adxl345.py は同じフォルダのまま使います)"
fi

# 3. data-hub と ml-personal の準備
if [[ "$ROLE" == "all" || "$ROLE" == "pi" ]]; then
  (
    cd raspberry-pi/data-hub
    [[ -d .venv ]] || python3 -m venv .venv
    .venv/bin/pip install -q -r requirements.txt
  )
  echo "[setup] data-hub: OK"
  raspberry-pi/ml-personal/setup.sh
fi

# 4. ml-global の準備
if [[ "$ROLE" == "server" ]]; then
  echo "[setup] ml-global はまだ空なので、準備するものはありません"
fi
echo "[setup] 完了。起動は data-collection-app/start.sh"
