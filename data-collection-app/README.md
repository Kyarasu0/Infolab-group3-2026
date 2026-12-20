# data-collection-app

打鍵の振動から、疲労・ストレスを推定するための、データ収集と学習のアプリです。

```text
data-collection-app/
├── collect/      計測(中西): collect.py と adxl345.py。センサの付いた Raspberry Pi で動く
├── data-hub/     アンケートと、窓・答えの結び付け(林)。作業の開始・休憩・終了のボタンで、collect を動かす
├── collect-2/    collect と同じ5分の窓の計測(保存先を指定できる)。data-hub-2 が動かす
├── data-hub-2/   フォームを作って(開始前・終了後アンケート)、スタート → 計測(collect-2)→ 作業終わり → 入力。画面は 5180
├── ml/           機械学習(川野)。個人用でも全体用でも、同じものを使う(ML_ROLE で切り替え)
├── setup.sh      初回だけ
├── start.sh      2回目以降の起動(pi / server / all)
└── stop.sh       start.sh で起動したものを、まとめて止める(計測も止める)
```

## 起動
```bash
data-collection-app/setup.sh            # 初回だけ
data-collection-app/start.sh pi         # ラズパイ側: data-hub + data-hub-2 + ml(個人用)。data-hub の「作業開始」で collect、data-hub-2 の「スタート」で collect-3 が動く
data-collection-app/start.sh server     # サーバー側: ml(全体用)
data-collection-app/start.sh            # センサのないPCで試す(data-hub + data-hub-2 + ml(個人用)。計測は動かさない)
```
起動すると、アンケート・data-hub-2(フォーム作成・入力。`http://<ラズパイのIP>:5180`)・学習の画面・API 仕様の URL が表示されます。
collect と collect-2 は、どちらもセンサを読むので、片方が計測中のあいだは、もう片方は始められません。

## データの流れ
1. 作業開始ボタン → `collect` が計測を始める。5分ごとの窓が、`data-hub` と `ml` に送られる(データが少ない窓は送らない)。
2. 休憩ボタン → 計測を止める。「作業を再開する」で、始め直す。
3. 作業終了(ボタン、または自動終了)→ `ml` が、選定 → 学習 → 予測の判定を、自動で動かす(`ml/processes/README.md`)。

人のコード(`data-hub/`)に足した部分は、`..._by_Kyarasu` のファイルと、「追加理由」のコメントで分けてあります。

## ラズパイで動かす(SSH でつないで起動する)
```bash
# 1. ラズパイに入る(Mac のターミナルから)
ssh <ユーザー名>@<ラズパイのIP>

# 2. 初回だけ: リポジトリを取ってきて、準備する(python3-venv と nodejs / npm が要る)
git clone https://github.com/Kyarasu0/Infolab-group3-2026.git
cd Infolab-group3-2026/data-collection-app
./setup.sh pi                  # センサの通信ライブラリ(smbus2)と numpy が無いと、注意が出る

# 3. 切断しても止まらないように、tmux の中で起動する
tmux new -s app                # (tmux が無ければ sudo apt install tmux)
./start.sh pi                  # 起動すると、URL が表示される
#   切り離す: Ctrl+b を押して、d      戻る: tmux attach -t app      止める: tmux の中で Ctrl+C

# 4. 初回だけ: 利用者を登録する(ID は、計測の名前になる)。別の ssh の画面か、Ctrl+b c で開いた新しい窓で実行する
curl -X POST http://localhost:8000/api/v1/users -H "Content-Type: application/json" -d '{"user_id":"kawano","display_name":"川野"}'
```
- アンケートは、スマホで `http://<ラズパイのIP>:8000/app`(起動時に表示される)。学習の画面は、`http://<ラズパイのIP>:5173`。
- 更新するときは、`git pull` して、もう一度 `./setup.sh pi`、`./start.sh pi`。
- センサは I2C を有効にして、`i2cdetect -y 1` で `53` が出ることを確かめる(`collect/` の PDF を参照)。ラズパイの時刻が、ネットで合っていること。
- 止めるとき: `./stop.sh`(SSH をつなぎ直した別の画面からでも使える)。
- **他の端末(スマホ・Mac)から開けないとき**: ラズパイのファイアウォール(ufw)が止めている。**同じ LAN(192.168.11.0/24)の端末にだけ**開ける(インターネット側には開けない)。
  ```bash
  # 「Anywhere」で開けてしまった場合は、先に消す(IPv4 と IPv6 の両方が消える)
  sudo ufw delete allow 8000/tcp ; sudo ufw delete allow 5173/tcp ; sudo ufw delete allow 8003/tcp ; sudo ufw delete allow 8001/tcp
  # 同じ LAN からだけ、開ける(アンケート 8000、学習の画面 5173、data-hub-2 の画面 5180、センシングアプリ 8003、ML の API 8001)
  for p in 8000 5173 5180 8003 8001; do sudo ufw allow from 192.168.11.0/24 to any port $p proto tcp; done
  sudo ufw status numbered      # 「192.168.11.0/24」からだけの許可になっていることを確かめる
  ```
- ログ: 計測は `collect/start_by_Kyarasu.log` と `collect/data/<名前>/`、サーバ側は tmux の画面に出る。
