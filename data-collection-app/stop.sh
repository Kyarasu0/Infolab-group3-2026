#!/usr/bin/env bash
# start.sh で起動したものを、まとめて止める(計測の collect も、止める)
#
# 使い方(どこから実行してもよい。ラズパイに SSH でつなぎ直したあとでも使える):
#   data-collection-app/stop.sh
#
# 【全体の流れ】
# 1. 計測(collect・collect-2・collect-3 の collect.py)を、途中の窓を保存して止める
# 2. この data-collection-app の中で動いている、start.sh・data-hub・ml(API と学習の画面)を探す
#    (別の場所の同じ名前のプログラムや、いま使っているシェルは、止めない)
# 3. 止まるのを待ち、止まらなければ強制的に止める
# 4. 使っていたポートが空いたことを確かめる

set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
ROOT="$PWD"

# 1. 計測を止める(動いていなければ、「動いていません」と出るだけ)
for folder in collect collect-2 collect-3; do
  if [[ -f $folder/.collect_state.json ]]; then
    (cd "$folder" && python3 collect.py stop) || true
  fi
done

# 2. 止める相手を探す: 作業フォルダが、この中にあって、命令が、起動したものと同じ形のもの
protected=" $$ "
parent=$PPID
while [[ -n "$parent" && "$parent" != 0 && "$parent" != 1 ]]; do    # いま使っているシェルなど、自分の親は、止めない
  protected+="$parent "
  parent="$(awk '{print $4}' "/proc/$parent/stat" 2>/dev/null)"
done
targets=()
for proc in /proc/[0-9]*; do
  pid="${proc#/proc/}"
  [[ "$protected" == *" $pid "* ]] && continue
  cwd="$(readlink "$proc/cwd" 2>/dev/null)" || continue
  [[ "$cwd" == "$ROOT" || "$cwd" == "$ROOT"/* ]] || continue
  cmd="$(tr '\0' ' ' < "$proc/cmdline" 2>/dev/null)"
  case "$cmd" in
    *start.sh*|*"main.py"*|*"uvicorn server:app"*|*vite*|*"npm run dev"*|*"collect.py run"*) targets+=("$pid") ;;
  esac
done

# 3. 止める(まず、お願いして、10秒待っても残るものは、強制的に止める)
if ((${#targets[@]} == 0)); then
  echo "[stop] 動いているものは、ありませんでした"
else
  kill "${targets[@]}" 2>/dev/null || true
  for _ in $(seq 1 20); do
    alive=()
    for pid in "${targets[@]}"; do [[ -d "/proc/$pid" ]] && alive+=("$pid"); done
    ((${#alive[@]} == 0)) && break
    sleep 0.5
  done
  if ((${#alive[@]} > 0)); then
    kill -9 "${alive[@]}" 2>/dev/null || true
    echo "[stop] 止まらないものがあったので、強制的に止めました: ${alive[*]}"
  fi
  echo "[stop] ${#targets[@]} 個のプログラムを止めました"
fi

# 4. ポートが空いたか確かめる(8000 アンケート、8001 ML 個人用、8002 ML 全体用、5173 学習の画面、8010 data-hub-2 のバックエンド、5180 data-hub-2 の画面)
busy="$(ss -ltn 2>/dev/null | awk '{print $4}' | grep -E ':(8000|8001|8002|5173|8010|5180)$' | tr '\n' ' ')"
if [[ -n "$busy" ]]; then
  echo "[stop] まだ使われているポートがあります: $busy(別のプログラムが使っているかもしれません)"
else
  echo "[stop] 完了。ポートは、すべて空きました"
fi
