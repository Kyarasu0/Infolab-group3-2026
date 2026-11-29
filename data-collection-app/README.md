# data-collection-app

打鍵の振動から、疲労・ストレスを推定するための、データ収集と学習のアプリです。

```text
data-collection-app/
├── collect/      計測(中西): collect.py と adxl345.py。センサの付いた Raspberry Pi で動く
├── data-hub/     アンケートと、窓・答えの結び付け(林)。作業の開始・休憩・終了のボタンで、collect を動かす
├── ml/           機械学習(川野)。個人用でも全体用でも、同じものを使う(ML_ROLE で切り替え)
├── setup.sh      初回だけ
└── start.sh      2回目以降の起動(pi / server / all)
```

## 起動
```bash
data-collection-app/setup.sh            # 初回だけ
data-collection-app/start.sh pi         # ラズパイ側: data-hub + ml(個人用)。「作業開始」で collect が動く
data-collection-app/start.sh server     # サーバー側: ml(全体用)
data-collection-app/start.sh            # センサのないPCで試す(data-hub + ml(個人用)。collect は動かさない)
```
起動すると、アンケート・学習の画面・API 仕様の URL が表示されます。

## データの流れ
1. 作業開始ボタン → `collect` が計測を始める。5分ごとの窓が、`data-hub` と `ml` に送られる(データが少ない窓は送らない)。
2. 休憩ボタン → 計測を止める。「作業を再開する」で、始め直す。
3. 作業終了(ボタン、または自動終了)→ `ml` が、選定 → 学習 → 予測の判定を、自動で動かす(`ml/processes/README.md`)。

人のコード(`data-hub/`)に足した部分は、`..._by_Kyarasu` のファイルと、「追加理由」のコメントで分けてあります。
