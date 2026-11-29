#!/usr/bin/env bash
# 追加理由: センシング(collect)が動いているかを、すぐ見られるようにするため
# 計測中か、直近の窓の結果、データ量、最近の警告を表示する。使い方: collect/status.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
exec python3 collect.py status
