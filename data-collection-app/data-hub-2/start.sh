#!/usr/bin/env bash
# data-hub-2 を起動する(初回は、先に setup.sh を実行する)
#
# 使い方(どこから実行してもよい):
#   data-hub-2/start.sh          # この PC だけで使う(画面: http://localhost:5180)
#   LAN=1 data-hub-2/start.sh    # 同じネットワークのスマホなどからも開ける
# 止めるときは Ctrl+C(バックエンドと画面の両方が止まる。どちらかが止まったときも、もう片方を止める)
#
# 環境変数:
#   COLLECT_AUTOSTART=1      スタート・作業終わりで、collect-3 の計測を動かす(センサのあるラズパイ。省略すると、計測なしで、フォームだけ試せる)
#   COLLECT_MAC              MacBook の機種名(例: "MacBook Air M2 13インチ")。計測の記録に残る(省略してよい)
#   COLLECT_DIR              collect-3 のフォルダ(既定: data-collection-app/collect-3)
#   DATA_HUB2_BACKEND_PORT   バックエンドのポート(既定 8010。data-hub は 8000、ml は 8001・8002)
#   DATA_HUB2_FRONTEND_PORT  画面のポート(既定 5180)
#   DATA_HUB2_DB             データベースの場所(既定: data-hub-2/data/data-hub-2.db)
#
# 【全体の流れ】
# 1. 初回準備の確認と、前に起動したものが残っていないかの確認(残っていると、画面だけ動いて「通信に失敗(502)」になる)
# 2. バックエンドを裏で起動する
# 3. 画面(Vite)を裏で起動し、どちらかが止まるまで待つ(片方だけ残らないように、もう片方も止める)
set -euo pipefail

[[ -d "$HOME/apps/node/bin" ]] && export PATH="$HOME/apps/node/bin:$PATH"

# 1. 初回準備の確認
cd "$(dirname "${BASH_SOURCE[0]}")"
if [[ ! -d .venv ]] || [[ ! -d 1-Frontend/node_modules ]]; then
  echo "[start] 初回の準備が済んでいません。先に data-hub-2/setup.sh を実行してください" >&2
  exit 1
fi
BACKEND_PORT="${DATA_HUB2_BACKEND_PORT:-8010}"
FRONTEND_PORT="${DATA_HUB2_FRONTEND_PORT:-5180}"
HOST=$([[ "${LAN:-0}" == "1" ]] && echo 0.0.0.0 || echo 127.0.0.1)      # 画面の公開先。バックエンドは、画面の中継(/api)から使うので、この PC の中だけ
# 前に起動したものが残っていたら、起動しない(林: 12/13、残った画面だけが動き、バックエンドが無くて 502 になったため)
port_open() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }   # そのポートで、もう何かが待ち受けているか(ss の無い Mac でも動く)
for port in "$BACKEND_PORT" "$FRONTEND_PORT"; do
  if port_open "$port"; then
    echo "[start] ポート ${port} がもう使われています。前に起動したものが残っているかもしれません。" >&2
    echo "        data-collection-app/stop.sh で止めてから、起動し直してください" >&2
    exit 1
  fi
done

# 2. バックエンドを裏で起動する
PYTHONPATH=2-Backend .venv/bin/uvicorn server:app --app-dir 2-Backend --host 127.0.0.1 --port "$BACKEND_PORT" &
BACKEND_PID=$!
FRONTEND_PID=""
trap 'kill $BACKEND_PID $FRONTEND_PID 2>/dev/null || true' EXIT
trap 'exit 143' INT TERM            # 止められたら、EXIT の後片付け(両方を止める)をしてから終わる
[[ "${COLLECT_AUTOSTART:-0}" == "1" ]] && echo "[start] 計測(collect-3)を動かします" || echo "[start] 計測は動かしません(試し用。センサのある PC では COLLECT_AUTOSTART=1)"

# 3. 画面(Vite)を裏で起動し、どちらかが止まるまで待つ
#    (以前は画面を前で動かしていたので、この start.sh が止められても、画面だけが残ることがあった)
cd 1-Frontend
DATA_HUB2_BACKEND_PORT="$BACKEND_PORT" ./node_modules/.bin/vite --host "$HOST" --port "$FRONTEND_PORT" --strictPort &
FRONTEND_PID=$!
#    (wait -n は Mac の bash 3.2 に無いので、どちらかが止まるまで、1秒ごとに確かめる)
while kill -0 "$BACKEND_PID" 2>/dev/null && kill -0 "$FRONTEND_PID" 2>/dev/null; do
  sleep 1
done
set +e
if kill -0 "$BACKEND_PID" 2>/dev/null; then wait "$FRONTEND_PID"; else wait "$BACKEND_PID"; fi
status=$?
set -e
echo "[start] data-hub-2 のバックエンドか画面が止まったので、もう片方も止めます(終了コード $status)" >&2
exit "$status"
