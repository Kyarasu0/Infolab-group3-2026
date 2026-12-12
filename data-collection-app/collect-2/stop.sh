#!/usr/bin/env bash
# 計測を止める(途中の窓を、全部保存してから止まる)。使い方: collect-2/stop.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
exec python3 collect.py stop
