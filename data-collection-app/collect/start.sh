#!/usr/bin/env bash
# 追加理由: センシング(collect)だけを、アンケートを使わずに、手で始めるときの入口が無かったため
#
# 計測を始める(collect.py start の入口)。アンケートの「作業開始」で動かすときは、このファイルは使わない
# (data-collection-app/start.sh pi が、作業開始ボタンで、自動で始める)。
#
# 使い方(どこから実行してもよい):
#   collect/start.sh <名前>                  例: collect/start.sh kyarasu
#   COLLECT_MAC="MacBook Air M2 13インチ" collect/start.sh kyarasu    # 機種を記録に残すとき
# 始めたら、静止5秒+タイピング30秒の準備のあと、裏で計測が続く。止めるのは collect/stop.sh、状態は collect/status.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
if [[ $# -lt 1 ]]; then
  echo "使い方: collect/start.sh <名前>(例: kyarasu)" >&2
  exit 1
fi
exec python3 collect.py start --name "$1" --mac "${COLLECT_MAC:-}"
