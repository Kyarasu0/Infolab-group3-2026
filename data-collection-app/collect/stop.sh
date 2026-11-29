#!/usr/bin/env bash
# 追加理由: センシング(collect)だけを、手で止めるときの入口が無かったため
# 計測を止める(途中の窓を保存してから止まる)。使い方: collect/stop.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
exec python3 collect.py stop
