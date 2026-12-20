#!/usr/bin/env bash
# 2回目以降用: データ収集アプリをまとめて起動する(初回は、先に setup.sh を実行する)
#
# 使い方(どこから実行してもよい):
#   data-collection-app/start.sh            # all: センサのないPCで試す用(data-hub と data-hub-2 と ml(個人用))。計測は動かさない
#   data-collection-app/start.sh pi         # ラズパイ側: data-hub と data-hub-2 と ml(個人用)。data-hub の作業開始で collect、data-hub-2 のスタートで collect-2 の計測が自動で動く
#   data-collection-app/start.sh server     # サーバー側: ml(全体用)だけ
# 止めるときは Ctrl+C、または stop.sh(裏で動かしたものも一緒に止まる)
#
# 個人用と全体用は、同じ ml を使う。ML_ROLE(personal / global)で、動きが変わる:
#   個人用: アンケートの作業終了を見て、AE と SVM を学習する(データは ml/data/ml.db)
#   全体用: 全員のデータをまとめて、サブタイプをクラスタリングする(データは ml/data/ml-global.db)
#
# 環境変数:
#   COLLECT_MAC     MacBook の機種(例: "MacBook Air M2 13インチ")。計測の記録に残る(省略してよい)
#   COLLECT_SENSOR  使うセンサ(adxl345 / adxl355。既定 adxl345)。collect・collect-2 の --sensor に渡す。センサはラズパイごとに決まるので、起動時に指定する
#                   例: COLLECT_SENSOR=adxl355 data-collection-app/start.sh pi(ADXL355 は collect・collect-2 のフォルダに adxl355.py が要る)
#   ML_GLOBAL_URL   全体用MLのURL(例: http://10.1.128.93:8002)。付けると、ml(個人用)が窓と答えを、data-hub-2 が計測のファイル(ml/data/<フォーム>/)を、全体用へ自動で送る
#   NOTIFY_ENABLED  0 で自動の通知を止める(既定 0。学習データを集める間は 0)
#   ML_BACKEND_PORT ml の API のポート(既定: 個人用 8001、全体用 8002。data-hub は 8000 固定なので、重ならない)
#   ML_USER_ID      個人用で、対象の利用者ID(省略すると、そのPCに入っている全員)
#   DATA_HUB2_BACKEND_PORT / DATA_HUB2_FRONTEND_PORT  data-hub-2 のポート(既定 8010 / 5180)
#
# collect(data-hub 用)と collect-2(data-hub-2 用。保存先を指定できる)は、どちらもセンサを読む。
# センサは同時に1つのプログラムしか読めないので、片方が計測中のあいだは、もう片方は始められない(data-hub-2 は、断って理由を出す)
#
# 【全体の流れ】
# 1. 引数と、初回準備の確認
# 2. サーバー側: ml(全体用)を起動して終わる
# 3. ラズパイ側: data-hub と data-hub-2 を起動し、URL を表示する
# 4. ml(個人用)を起動する(止めるときに、裏のものも止める)

set -euo pipefail

# 管理者権限が無いラズパイでは、Node.js を ~/apps/node に置く(あれば、使う)
[[ -d "$HOME/apps/node/bin" ]] && export PATH="$HOME/apps/node/bin:$PATH"

# 1. 引数と、初回準備の確認
ROLE="${1:-all}"
if [[ "$ROLE" != "all" && "$ROLE" != "pi" && "$ROLE" != "server" ]]; then
  echo "使い方: start.sh [all|pi|server]" >&2
  exit 1
fi
cd "$(dirname "${BASH_SOURCE[0]}")"
if [[ ! -d ml/.venv ]] || [[ "$ROLE" != "server" && ! -d data-hub/.venv ]]; then
  echo "[start] 初回の準備が済んでいません。先に data-collection-app/setup.sh を実行してください" >&2
  exit 1
fi
# data-hub の Python 環境が壊れていたら(フォルダを移動したときなど)、分かる案内を出して止める
if [[ "$ROLE" != "server" ]] && ! data-hub/.venv/bin/pip --version >/dev/null 2>&1; then
  echo "[start] data-hub の Python 環境(.venv)が動きません。フォルダを移動・コピーしたときに、起きます。" >&2
  echo "        data-collection-app/setup.sh を、もう一度実行してください(自動で作り直します)" >&2
  exit 1
fi
PIDS=()
trap 'for pid in "${PIDS[@]:-}"; do kill "$pid" 2>/dev/null || true; done' EXIT
# 前に起動したものが残っていたら、起動しない(残っていると、一部だけが古いまま動き、画面が「通信に失敗」になる。林: 12/13)
port_open() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }   # そのポートで、もう何かが待ち受けているか(ss の無い Mac でも動く)
if [[ "$ROLE" != "server" ]]; then
  busy=""
  for port in 8000 "${ML_BACKEND_PORT:-8001}" 5173 "${DATA_HUB2_BACKEND_PORT:-8010}" "${DATA_HUB2_FRONTEND_PORT:-5180}"; do
    port_open "$port" && busy+="$port "
  done
  if [[ -n "$busy" ]]; then
    echo "[start] 次のポートがもう使われています: ${busy}" >&2
    echo "        前に起動したものが残っているかもしれません。data-collection-app/stop.sh で止めてから、起動し直してください" >&2
    exit 1
  fi
fi

# 2. サーバー側: 全体用の ml
if [[ "$ROLE" == "server" ]]; then
  IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
  echo "=================================================="
  echo "  学習の画面(全体用): http://${IP:-localhost}:5173"
  echo "  API の仕様(全体用) : http://localhost:${ML_BACKEND_PORT:-8002}/docs"
  echo "=================================================="
  ML_LAN=1 ML_ROLE=global ml/start.sh
  exit 0
fi

# 3. ラズパイ側: data-hub(pi のときは、作業開始・終了のボタンで collect が動く・止まる。窓は5分ごとに ml へ送られる)
export ML_BACKEND_PORT="${ML_BACKEND_PORT:-8001}"
COLLECT_AUTOSTART=$([[ "$ROLE" == "pi" ]] && echo 1 || echo 0) ML_PERSONAL_URL="http://localhost:${ML_BACKEND_PORT}" \
  NOTIFY_ENABLED="${NOTIFY_ENABLED:-0}" bash -c 'cd data-hub && exec .venv/bin/python main.py' &
PIDS+=($!)
# data-hub-2(フォームの作成・入力)。画面(5180)は同じネットワークから開け、バックエンドは、この PC の中だけで動く
DATA_HUB2_FRONTEND_PORT="${DATA_HUB2_FRONTEND_PORT:-5180}"
if [[ -d data-hub-2/.venv && -d data-hub-2/1-Frontend/node_modules ]]; then
  COLLECT_AUTOSTART=$([[ "$ROLE" == "pi" ]] && echo 1 || echo 0) LAN=1 DATA_HUB2_FRONTEND_PORT="$DATA_HUB2_FRONTEND_PORT" \
    data-hub-2/start.sh > /tmp/data-hub-2.log 2>&1 &
  DH2_PID=$!
  PIDS+=($DH2_PID)
  DATA_HUB2_URL_NOTE=""
  # 起動できたかを確かめる(バックエンドと画面のポートが開くまで、最大30秒待つ)。できなければ、理由を見えるところに出す
  dh2_ok=0
  for _ in $(seq 1 60); do
    if ! kill -0 "$DH2_PID" 2>/dev/null; then break; fi
    if port_open "${DATA_HUB2_BACKEND_PORT:-8010}" && port_open "$DATA_HUB2_FRONTEND_PORT"; then dh2_ok=1; break; fi
    sleep 0.5
  done
  if [[ "$dh2_ok" != 1 ]]; then
    echo "[start] data-hub-2 が起動できませんでした。ログ(/tmp/data-hub-2.log)の最後:" >&2
    tail -n 8 /tmp/data-hub-2.log | sed 's/^/        /' >&2
    DATA_HUB2_URL_NOTE="(起動できませんでした。上の理由を見て、stop.sh で止めてから起動し直してください)"
  fi
else
  DATA_HUB2_URL_NOTE="(data-hub-2 の準備が済んでいません。setup.sh を実行してください)"
fi
IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo "=================================================="
echo "  アンケート(スマホ): http://${IP:-localhost}:8000/app"
echo "  アンケート(この PC): http://localhost:8000/app"
echo "  data-hub-2(フォーム作成・入力): http://${IP:-localhost}:${DATA_HUB2_FRONTEND_PORT}${DATA_HUB2_URL_NOTE:+ ${DATA_HUB2_URL_NOTE}}"
echo "  学習の画面        : http://${IP:-localhost}:5173(同じ Wi-Fi の別の PC・スマホからも開ける)"
echo "  API の仕様        : http://${IP:-localhost}:8000/docs (アンケート側)、http://${IP:-localhost}:${ML_BACKEND_PORT}/docs (ML 側)"
echo "  data-hub-2 の記録 : ml/data/<フォームの保存先>/(計測のデータと、sessions.json)。起動のログ: /tmp/data-hub-2.log"
[[ "$ROLE" == "pi" ]] && echo "  ※ 作業開始(data-hub)・スタート(data-hub-2)のあと、5秒は MacBook に触れず、合図のあと30秒、普段どおりに文章を打ってください(計測の準備)"
echo "  ※ 他の端末から開けないときは、ラズパイのファイアウォールを、同じ LAN にだけ開ける(README の「ファイアウォール」)"
echo "  止めるとき: data-collection-app/stop.sh(別の画面から、または Ctrl+C)"
echo "=================================================="

# 4. ml(個人用)を起動する
ML_LAN=1 ML_ROLE=personal ml/start.sh
