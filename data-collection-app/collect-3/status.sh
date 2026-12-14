#!/usr/bin/env bash
# 計測中か、直近の窓の結果、データ量、最近の警告を表示する。使い方: collect-3/status.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
exec python3 collect.py status
