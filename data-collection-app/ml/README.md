# ml(機械学習。個人用・全体用で共通)

キーボード入力から、疲労・ストレスの度合いを推定する機械学習の置き場です。

## 推定の流れ
```text
入力(任意の次元) → オートエンコーダー(通常時を学習。再構成誤差で乖離を検知)
  → 乖離あり → SVM(stress / fatigue) → クラスタリング(状態ごとのサブタイプ)
  → 乖離なし → normal
```
どのモデルをどの順につなぎ、SVMに何を入れるか(圧縮後 / 復号後 / 残差 / 圧縮後+残差 / 元の値)は、
`scenarios/*.md` で決めます。次元数・層数なども、シナリオの `parameters` で上書きできます。

## フォルダ構成
```text
ml/
├── data/                 # 取り込んだデータ(ml.db)と、学習データ。形式は data/README.md
├── processes/            # 作業終了を見て動く処理(番号は呼ぶ順)。00 オーケストレーター → 01 選定 → 02 学習 → 03 予測の判定(processes/README.md)
├── models/               # 1フォルダ1モデル。パラメータはJSONに切り出し(各パラメータの意味は models/README.md)
│   ├── autoencoder/      #   autoencoder.py / autoencoder.json
│   ├── svm/              #   svm_classifier.py / svm.json
│   └── clustering/       #   clustering_model.py / clustering.json
├── scenarios/            # モデルの順番とパラメータを決めるシナリオ(JSON)と、実行・比較のコード
├── experiments/          # 記録者: 評価して、結果を記録する(詳細は experiments/README.md)
│   ├── evaluation_plans/ #   評価計画(k交差検証・holdoutなど。kの値はここのJSON)
│   ├── records/          #   実験の記録(1実行1JSON。git管理外)
│   └── recorder/         #   分割・交差検証・記録のプログラム
├── 3-Shared/             # フロントとバックの両方が読むもの(api-list.json など)
├── 2-Backend/            # FastAPI。server.py / api/(1 API = 1ファイル = 1関数) / functions/
├── 1-Frontend/           # React。学習状況・シナリオ比較・実験の実行と記録の表示(1-Frontend/README.md)
├── tests/                # pytest(合成データを使用)
└── artifacts/            # 学習済みモデルと結果(自動生成・git管理外)
```

## シナリオmdの書き方(`scenarios/*.md`)
```md
# 02-latent-to-svm
AEで圧縮した潜在ベクトルをSVMに入れ、その後サブタイプをクラスタリングする

- 乖離ゲート: あり

## データ
- 高いとみなす点: 4

## 評価
- 計画: kfold-5

## 前処理
- 関数: なし

## パイプライン
1. AutoEncoder(latent_dim = 4, hidden_layers = 2)[input | features: normal_features, labels: null][output | latent, decoded, residual, anomaly_score]
2. SVM(C = 3)[input | features: latent, labels: fatigue_point, stress_point][output | state]
3. Clustering[input | features: latent, labels: null][output | subtype]
```
- 書いた順に学習する。`モデル名(名前 = 値, ...)` で、そのモデルの既定値を上書きする(同じモデルの引数は、1回だけ書ける)
- モデル名は、`AutoEncoder`(`AE`)・`DAGMM`(教師なしの異常検知。AE の代わりに、乖離ゲートと乖離スコアを担う)・`SVM`・`Clustering`(大文字小文字は問わない)
- 値は、整数・小数・`true`/`false`・`null`・文字列を、自動で見分ける
- 誤りは、行番号つきのエラーになる(読むのは `scenarios/scenario_markdown_parser.py`)
- `[input | features: ..., labels: ...]`: そのモデルに入れるもの。`features` は `features`(全部の窓)・`normal_features`(通常の窓だけ。AEのみ)・前のモデルの output の名前を1つ。`labels` は `fatigue_point, stress_point` の列か、`null`(教師なし)
- `[output | ...]`: そのモデルが出す名前(AE: latent・decoded・residual・anomaly_score、SVM: state、Clustering: subtype)。次のモデルの `features` に、名前で渡す
- 検査(行番号つきのエラー): 同じ列を features と labels の両方に書く(答えを入力に使うリーク)、SVM に `labels: null`、AE に labels、前のモデルが出していない名前を features に書く
- features に `fatigue_point`・`stress_point` を書くと、答えを入力の列に足す(予測のときも答えが要るので、検知モードには選べない)。以前の設定 `answers_as_svm_input` は、なくした
- `[input | ...][output | ...]` は省略できる(省略したモデルは検査しない)
- `## データ`: `データセット`・`高いとみなす点`・`特徴量`(列の名前)。どれも省略できる(省略すると、いつもの DB と、`process_settings.json` の値)。`データセット` は `ml/data/` からの相対パスで、`.db` ファイル(例: `data-version1/ml_kyarasu.db`)か、フォルダ(例: `data-version1`。中の .db をまとめて読む。作業の番号は、ユーザーごとに決まる大きな番号にして重ならないようにする)。元のファイルは書き換えない。`data/` の外や、無いファイルはエラー
- `## 評価`: `計画` に、評価計画の名前(`experiments/evaluation_plans/` のJSON。`kfold-3`・`kfold-5`・`kfold-10`)を書く。選べるのは、**k分割交差検証**のものだけ(`holdout-30` や、無い名前はエラー)。省略すると、`process_settings.json` の `evaluation_plan`(`kfold-5`)。作業(連続作業)の数が k に足りなければ、k を小さくして分ける
- 画面の「データと評価」に、使うデータ(データセット・高いとみなす点・特徴量)、評価方法(k・層化・乱数の種)、分割ごとの学習と評価の件数(評価の中の通常と異常、異常の状態ごと)が出る。件数は、いまの学習データを、計画の分け方で分けて数える(`GET /api/scenarios/{name}/evaluation`。学習はしない)
- `## 前処理`: `関数` に、使う前処理関数の名前(`preprocessing/` のファイル名。カンマ区切り)か、`なし` を書く。省略すると、使わない(レポートに「なし」と残る)。`preprocessing/`(`models/` と並ぶ、前処理関数の置き場)は、まだ無いので、いまは `なし` だけ書ける。無い関数の名前はエラー
- `<- 入力`(古い書き方。`[input | features: ...]` と一緒には書けない。コード上は input): `raw` / `latent` / `decoded` / `residual` / `latent_and_residual`(AE以外は、AEより後ろの段でのみ使える)
- `clustering` は `svm` の後に置く(状態ごとにサブタイプを分けるため)
- `乖離ゲート`(コード上は anomaly_gate): AEの乖離が閾値未満なら normal とし、SVMに渡さない(書かないと、あり)
- 引数に書かない値は、`models/*/*.json` の既定値を使う

## グラフ(画面)
データ(`data/training_data.npz`)と学習済みモデルがあるときだけ、画面に次のグラフが出ます(無いときは「データがありません」などの理由を表示)。
- **散布図**: 分類器に入る特徴量を、主成分分析で2次元にした図(色 = 状態、形 = サブタイプ)。学習に使わなかった評価用データ(7:3の3割)を使う
- **再構成誤差の分布**: 状態ごとの誤差の割合と、乖離の閾値。オートエンコーダーを使うシナリオのみ
- **データの概要**: 件数と、特徴量ごとの平均(状態別)。特徴量の数は問わない
- そのほか: シナリオ比較(棒)・学習曲線(折れ線)・モデルの構成

## 個人用と全体用
同じ `ml/` を、環境変数 `ML_ROLE` で使い分けます。

| | 個人用(`personal`。既定) | 全体用(`global`) |
|---|---|---|
| 動くもの | AE と SVM(シナリオ1 → 評価 → 保存) | 全員の異常な窓を、状態ごとにクラスタリング(ウォード法(仮)) |
| データ | その人の窓・答え(`data/ml.db`) | 全員分(`data/ml-global.db`) |
| 既定のポート | 8001(`data-collection-app/start.sh`) | 8002 |

- 個人用は、1台に1人を想定します(`ML_USER_ID` で、対象の人を指定できます)。
- 全体用には、個人用から、作業終了のたびにデータが送られます(「全体用MLへ送る」を参照)。全体用の `data/ml-global.db` に、取り込み API で入ります。

## データの取り込みと、自動の学習
アンケート側(data-hub)が、5分の窓と、開始・休憩・終了の答えを、取り込み API(`/api/ingest/windows`、`/api/ingest/session`)に送ります(`data/ml.db` に保存)。
作業が**終了**(終了ボタン、または自動終了)になると、見張り(オーケストレーター)が見つけて、**選定 → 学習 → 予測の判定**を自動で動かします(休憩では動きません)。
学習モードのときだけ動きます。状態は `GET /api/process/status`、今すぐ1回動かすのは `POST /api/process/run` です。
詳しい決まり(窓の振り分け・k・しきい値)は、`processes/README.md` を見てください。
## 全体用MLへ送る(個人用 → 全体用)
個人用で、環境変数 `ML_GLOBAL_URL` に全体用MLのURLを入れると、**作業が終了するたび**に、その作業の窓と答えを、全体用の `/api/ingest/windows` と `/api/ingest/session` へ送ります(モードに関係なく送ります)。
```bash
ML_GLOBAL_URL=http://サーバーのアドレス:8002 data-collection-app/start.sh pi
```
- `ML_GLOBAL_URL` は、URLなら何でもよい(IPアドレス、Tailscale の名前(例: `http://サーバー名.<tailnet名>.ts.net:8002`)、`tailscale serve` の `https://...`)。アドレスが変わっても、設定を変えるだけでよい
- 省略すると、送らない。全体用(`ML_ROLE=global`)は、送らない
- 送れなかった作業は、「送った」と覚えず、`ML_FORWARD_INTERVAL_SEC` 秒(既定 30)ごとの見回りで、もう一度送る(全体用は、重ねて保存しない)
- 作業の番号は、利用者ごとに 1 から始まるので、全員分を入れる全体用では重なる。送るときに、`crc32(利用者ID) × 1,000,000 + 元の番号` にする(元の番号は、1,000,000 で割った余り)
- 個人用だけを起動した場合は、`ML_USER_ID` で対象の人を絞れる(送るのも、その人の作業だけ)

## 全体用サーバー(Jetson)の設定メモ(2026-12-20)
全体用ML(`start.sh server`)は、Jetson Xavier NX(JetPack 5.1 / R35.6)で動かしている。

| 項目 | 内容 |
|---|---|
| つなぎ方 | `ssh infolab-group3@10.1.128.93`(VPN経由。ユーザー名 `infolab-group3`、デバイス名 `infolab-group3-jetson`) |
| 置き場所 | `~/data-collection-app/`(PCから `rsync` で送った。`.venv`・`node_modules`・`ml/data/*.db`・`*.npz` は送っていない) |
| 全体用の画面 / API | `http://10.1.128.93:5173` / `http://10.1.128.93:8002`(`/docs`、`/api/health`) |
| 各ラズパイ(pi)の送り先 | `ML_GLOBAL_URL=http://10.1.128.93:8002 ./start.sh pi`(各ラズパイの `~/.bashrc` に `export` しておくと毎回打たなくてよい) |

起動(Jetsonに入ってから。SSHを切っても動き続ける。**再起動すると止まるので、もう一度**):
```bash
cd ~/data-collection-app && (setsid nohup ./start.sh server > /tmp/server.log 2>&1 < /dev/null &)
tail /tmp/server.log          # 起動のログ
curl localhost:8002/api/health   # {"status":"ok","mode":"train"} なら動いている
```
止めるときは `~/data-collection-app/stop.sh`。

**最初につまずいた点**
- **ディスクが 16GB で満杯だった**: SDカードは 64GB なのに、OSのパーティション(`mmcblk0p1`)が 16GB のままだった。`sudo parted /dev/mmcblk0 resizepart 1 100%` と `sudo resize2fs /dev/mmcblk0p1` で、58GB に広げた(起動したまま、中身は消えない。後ろに空きが続いていることを `parted ... print free` で確かめてから行う)
- **Node.js が無い**: Vite 8 は Node 20.19 以上が要る。管理者権限なしで、`node-v22.x-linux-arm64.tar.xz` を `~/apps/node` に展開した(`start.sh`・`setup.sh` は、`~/apps/node/bin` を自動で PATH に足す)
- **`python3-venv` と `curl` が無い**: `sudo apt-get install -y python3-venv python3-pip curl`。`ml/start.sh` は、起動を待つのに `curl` を使う(無いと180秒後に「起動しませんでした」で止まる)
- **Python は 3.8**: ml の依存は numpy・scikit-learn・fastapi だけ(torch は不要)で、3.8 で動いた
- 全体用は、`ml/data/training_data.npz` が無い状態で始まる。ラズパイから作業のデータが届いて、全体用のDBに入るまで、学習はできない

### data-hub-2 の計測ファイルも、全体用へ送る
data-hub-2(寿司打などのフォーム)の記録は、ラズパイの `ml/data/<フォーム>/` に書かれます。`ML_GLOBAL_URL` を付けて起動すると、data-hub-2 のバックエンドが、そのフォルダの中のファイル(`sessions.json`・`windows.csv`・`events.csv`・`meta.json`・`log.txt`・`raw/*.npz`)を、全体用の `PUT /api/ingest/file?path=<フォーム>/<利用者>/<日付>/...` へ送り、全体用の `ml/data/` の同じ場所に置きます(全体用だけが受け取る)。
- **計測(collect-2)を邪魔しない**: 作業が計測中のあいだは送らない。最後の書き換えから30秒たっていないファイルは送らない。collect-2 のファイルは、読むだけで書き換えない
- 送れなかったら、「送った」と覚えず、`DATA_HUB2_UPLOAD_INTERVAL_SEC`(既定60秒)ごとの見回りで、もう一度送る。変わったファイル(大きさか時刻)は、送り直す
- 送った記録は、`data-hub-2/data/upload-state.json`(消すと、全部をもう一度送る)
- 受け取る側は、場所を検査する(`..`・絶対パス・隠しファイル・フォルダの外・`.db` などは断る。置けるのは `.json .csv .npz .txt`)

## 学習済みモデルの構成JSON
学習すると `artifacts/<シナリオ名>/architecture.json` ができ、各層の入出力数・パラメータ数・重みの統計、
SVMのサポートベクター数、クラスタ数が見られます(API: `GET /scenarios/{name}/architecture`)。

## 起動
```bash
ml/setup.sh              # 初回だけ: Python環境(.venv)とnpmの依存を用意する(何度実行してもよい)
ml/start.sh              # 2回目以降: バックエンドとフロントをまとめて起動(学習モード)
ml/start.sh predict      # 予測モードで起動
```
- フロント: http://localhost:5173 / バックエンド: http://localhost:8000(`ML_BACKEND_PORT` で変えられる)。止めるときは Ctrl+C
- 別々に起動するとき:
  ```bash
  cd ml
  PYTHONPATH=. .venv/bin/uvicorn server:app --app-dir 2-Backend --port 8000   # バックエンド
  cd 1-Frontend && npm run dev                                                 # フロント
  ```
- テスト: `PYTHONPATH=. .venv/bin/python -m pytest tests -q`
- 環境変数: `ML_MODE`(起動時のモード。既定 train)、`ML_ROLE`、`ML_USER_ID`、`ML_BACKEND_PORT`、`ML_DEFAULT_SCENARIO`、`ML_DATA_DB`、`ML_TRAINING_DATA`、`ML_ARTIFACTS_DIR`、`ML_RECORDS_DIR`、`ML_ORCHESTRATOR`(0 で見張りを動かさない)、`ML_ORCHESTRATOR_INTERVAL_SEC`、`ML_GLOBAL_URL`、`ML_FORWARD_INTERVAL_SEC`、`ML_ALLOWED_ORIGINS`

## 実験の記録(experiments/)
シナリオ・評価計画・パラメータを選んで評価し、結果を `reports/` に、1実行につき、JSON(画面が読む)と md のレポート(人が読む)で残します
(フロントの「実験」から実行。同じ条件の記録があれば、実行せず「過去の結果を表示 / もう一度実行」を選べます)。
- **評価計画** `experiments/evaluation_plans/*.json`: `kfold`(`k`・`stratified`・`seed`)か `holdout`(`test_ratio`・`seed`)
  - 通常データとラベル付きデータは、別々に分割する。kfold は、ラベルの比率をそろえる(層化)
  - TODO: 人・日ごとの `group_id` を同じfoldに入れる分割は、データ形式が決まってから対応する
- **パラメータ**: モデルの既定JSON → シナリオの `parameters` → 実行時の上書き、の順に重ねる。記録には、実際に使った全パラメータが残る
- **実行キー**: 合成後パラメータ・pipeline・評価計画・データのハッシュから作る。同じなら「実行済み」とみなす
- **記録の中身**: 日時・シナリオ・全パラメータ・評価計画・データ情報(件数・ハッシュ)・gitのcommit・foldごとの指標と平均±標準偏差・学習時間・メモ
- 交差検証は「設定の良し悪し」を測るもので、予測用モデルは作らない。予測用のモデルを作る(データの7割で学習し、残り3割で評価して、保存する)のは `POST /api/train`

## API(3-Shared/api-list.json)
API一覧は `3-Shared/api-list.json` に1か所だけ書き、フロントとバックの両方が読みます(KyamomeChickの `3-Shared/api-list.json` と同じ方式)。
- バックエンド: `server.py` が一覧を読み、各APIを `2-Backend/api/<handler_file>` の `<name>` 関数に、`method` と `path` で登録する。`mode` に合わないモードで呼ばれたら409
- フロント: `functions/api-client.ts` の `callApi(name, パスの値, 本文)` が、名前からメソッドとパスを引く。フロントに `/api/...` を直接書かない
- APIを足すとき: 一覧に1件足し(`description` に一言の説明)、`2-Backend/api/` に同じ名前のファイルと関数を作る。`tests/test_api_registry.py` が食い違いを見つける

| name | モード | 用途 |
|---|---|---|
| `get_mode` / `put_mode` | 両方 | モードの確認・切り替え(`{"mode": "train" or "predict"}`) |
| `post_train` / `post_compare` | 学習のみ | 全データでの学習・全シナリオ比較(別スレッドで実行) |
| `post_experiment_run` | 学習のみ | 評価して記録する(実行済みなら `{"status":"exists"}` と過去の記録。`force: true` で再実行) |
| `get_current_job` | 両方 | 進捗(エポックごとの損失) |
| `get_scenarios` `get_scenario_result` `get_scenario_architecture` `get_scenario_parameters` | 両方 | 一覧・指標と学習曲線・層ごとの構成・パラメータ |
| `get_evaluation_plans` `get_experiment_records` `get_experiment_record` | 両方 | 評価計画・実験の記録の一覧と詳細 |
| `get_parameter_descriptions` | 両方 | パラメータの日本語名と説明(画面の入力欄に表示) |
| `get_scenario_scatter` `get_scenario_error_distribution` `get_data_summary` | 両方 | グラフ用の値(散布図・再構成誤差の分布・データの概要)。データと学習済みモデルがあるときだけ返る |
| `post_predict` | 予測のみ | 予測。**通知用バックエンドから呼ばれる想定** |

モードに合わないAPIは `409` を返します。

### `POST /api/predict`(通知用バックエンド向けの契約)
```json
// リクエスト: scenario は省略可(省略時は ML_DEFAULT_SCENARIO)。samples は何次元でもよいが、学習時と同じ特徴量数
{ "scenario": "02-latent-to-svm", "samples": [[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]] }

// レスポンス
{ "scenario": "02-latent-to-svm",
  "results": [ { "state": "stress",            // "normal" / "stress" / "fatigue"
                 "subtype": 1,                 // サブタイプ番号(normalのときは null)
                 "anomaly_score": 3.2,         // 通常時からの乖離(AEを使わないシナリオでは null)
                 "state_probabilities": { "fatigue": 0.1, "stress": 0.9 } } ] }
```
エラー: `400` 特徴量数が学習時と違う / `404` 未知のシナリオ / `409` 予測モードでない・未学習
