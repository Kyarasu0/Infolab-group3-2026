#!/usr/bin/env bash
# 初回の準備: Python の環境(.venv)と、フロントの依存(npm)を入れる
#
# 使い方(どこから実行してもよい): data-hub-2/setup.sh
set -euo pipefail

# 管理者権限が無いラズパイでは、Node.js を ~/apps/node に置く(あれば、使う)
[[ -d "$HOME/apps/node/bin" ]] && export PATH="$HOME/apps/node/bin:$PATH"

# 1. 作業フォルダの確認
cd "$(dirname "${BASH_SOURCE[0]}")"

# 2. Python環境(.venv)を作り、依存を入れる(フォルダを移動したあとで壊れていたら、作り直す)
if [[ -d .venv ]] && ! .venv/bin/pip --version >/dev/null 2>&1; then
  echo "[setup] Python 環境(.venv)が壊れているので、作り直します"
  rm -rf .venv
fi
[[ -d .venv ]] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
echo "[setup] Python環境: OK"

# 3. フロントエンドのnpmの依存を入れる
(cd 1-Frontend && npm install --no-audit --no-fund)
echo "[setup] フロントエンド: OK"
