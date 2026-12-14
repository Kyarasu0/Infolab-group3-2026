#!/usr/bin/env bash
# 計測を始める(collect-2 の collect.py start の入口)。5分の窓を、5分ごとに切る(collect と同じ。保存先を指定できる)
#
# 使い方(どこから実行してもよい):
#   collect-2/start.sh <名前> [保存先の置き場]
#   collect-2/start.sh kyarasu                              # 保存先: collect-2/data/kyarasu/<日付>/
#   collect-2/start.sh kyarasu ml/data/my-form              # 保存先: ml/data/my-form/kyarasu/<日付>/
#   COLLECT_MAC="MacBook Air M2 13インチ" collect-2/start.sh kyarasu    # 機種を記録に残すとき
#   COLLECT_SENSOR=adxl355 collect-2/start.sh kyarasu       # センサを ADXL355 にするとき(省略時は adxl345)
# 始めたら、静止5秒+タイピング30秒の準備のあと、裏で計測が続く。止めるのは collect-2/stop.sh、状態は collect-2/status.sh
# data-hub-2 の入力モードで、フォームを選んで「スタート」を押すと、このコマンドが自動で動く(このファイルは、手で動かすとき用)。
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
if [[ $# -lt 1 ]]; then
  echo "使い方: collect-2/start.sh <名前> [保存先の置き場]" >&2
  exit 1
fi
exec python3 collect.py start --name "$1" --mac "${COLLECT_MAC:-}" --sensor "${COLLECT_SENSOR:-adxl345}" ${2:+--data-dir "$2"}
