#!/usr/bin/env bash
# 初回用: Python環境とnpmの依存を用意する(何度実行してもよい)
#
# 使い方(どこから実行してもよい):
#   ml/setup.sh
# 終わったら、起動は start.sh を使う
#
# 【全体の流れ】
# 1. 作業フォルダの確認
# 2. Python環境(.venv)を作り、依存を入れる
# 3. フロントエンドのnpmの依存を入れる
# 4. データの有無を知らせる

set -euo pipefail

# 管理者権限が無いラズパイでは、Node.js を ~/apps/node に置く(あれば、使う)
[[ -d "$HOME/apps/node/bin" ]] && export PATH="$HOME/apps/node/bin:$PATH"

# 1. 作業フォルダの確認
cd "$(dirname "${BASH_SOURCE[0]}")"

# 2. Python環境(.venv)を作り、依存を入れる(torchはCPU版。数分かかります)
# フォルダを移動・コピーすると、.venv の中の命令(uvicorn など)が、古い場所を指して、動かなくなる。壊れていたら、作り直す
if [[ -d .venv ]] && ! .venv/bin/pip --version >/dev/null 2>&1; then
  echo "[setup] Python 環境(.venv)が壊れているので、作り直します(フォルダを移動したときなどに、起きます)"
  rm -rf .venv
fi
[[ -d .venv ]] || python3 -m venv .venv
.venv/bin/pip install -q --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt
echo "[setup] Python環境: OK"

# 3. フロントエンドのnpmの依存を入れる
(cd 1-Frontend && npm install)
# ラズパイ(arm64)など、ロックファイルを作った PC と CPU が違うと、vite の部品が入らないことがある。動かなければ、入れ直す
if ! (cd 1-Frontend && npx --no-install vite --version >/dev/null 2>&1); then
  echo "[setup] vite が動かないので、npm の依存を入れ直します(この CPU 用の部品を入れるため)"
  (cd 1-Frontend && rm -rf node_modules package-lock.json && npm install)
fi
echo "[setup] npmの依存: OK"

# 4. データの有無を知らせる
if [[ ! -f data/training_data.npz ]]; then
  echo "[setup] 注意: data/training_data.npz がありません。学習・実験は、データを置くまでエラーになります(data/README.md)"
fi
echo "[setup] 完了。起動は ml/start.sh"
