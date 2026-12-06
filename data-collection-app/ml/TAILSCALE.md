# Tailscale で、個人用ML と 全体用ML をつなぐ

個人用ML(ラズパイ)から、全体用ML(サーバー)へ、作業終了のデータを送る(`ML_GLOBAL_URL`)。
同じネットワークの外からもつなげるように、チームの tailnet(Tailscale の、チーム用の部屋)に、全員の端末を入れる。

## 1. tailnet を作る(アカウントの操作は、人が行う)
1. 学校メールで、Tailscale のアカウントを作る(https://login.tailscale.com)。これが、チームの tailnet になる
2. 「Users」から、メンバーを招待する(無料の Personal プランは、公式の説明で 6 ユーザーまで。**最新の人数は https://tailscale.com/pricing で確認する**)
3. 人数が足りなければ、全体用サーバー1台だけを、「Machines」→ 端末の「Share」で、各メンバーに共有する(Node sharing)
4. メンバーが抜けたとき、枠が戻るかは、1人を削除して「Users」の人数で確認する

## 2. 端末を入れる
各端末(全体用サーバー・各自のラズパイ・data-hub を動かす PC)で:
```bash
sudo tailscale up            # 表示された URL を、ブラウザで開いてログインする
tailscale status             # 同じ tailnet の端末が見える
tailscale ip -4              # この端末の 100.x.y.z
```
端末の名前は、`<ホスト名>.<tailnet名>.ts.net`(MagicDNS)で呼べる。Tailscale の管理画面の「DNS」で、MagicDNS がオンか確認する。

## 3. 全体用ML を、tailnet に出す
全体用サーバーで:
```bash
ml/start.sh server                      # 全体用ML(:8002)。自分の PC だけで聞く(127.0.0.1)
tailscale serve --bg 8002               # tailnet の中に、https://<全体用の名前>.<tailnet名>.ts.net/ として出す
tailscale serve status                  # 出ている URL を確認
```
- `tailscale serve` は、tailnet の端末だけが見える(インターネットには出さない。`tailscale funnel` は使わない)
- `ML_LAN=1` は、同じ Wi-Fi の端末にも見えてしまうので、この方法では要らない
- 全体用ML の API には、認証が無い。tailnet に入っている人だけが触れる、という前提で使う(必要なら、管理画面の ACL で、端末を絞る)

## 4. 個人用ML を、全体用に向ける
各自のラズパイで:
```bash
ML_GLOBAL_URL=https://<全体用の名前>.<tailnet名>.ts.net ML_USER_ID=<自分のID> ml/start.sh pi
# 動くかの確認(ラズパイから)
curl -s "$ML_GLOBAL_URL/api/health"       # {"status":"ok","mode":...}
```
- `ML_GLOBAL_URL` は、IP でも MagicDNS の名前でも、`tailscale serve` の https の URL でもよい(コードは、文字列として使うだけ)
- 検知モードのサブタイプ(`POST /api/subtype`)も、同じ `ML_GLOBAL_URL` を使う
- 作業終了のデータは、送れなかったら、次の見回り(30秒ごと)で、もう一度送る。全体用が止まっていても、個人用は止まらない

## 5. 通しの確認
1. 作業を1つ終了する(アンケートの終了ボタン) → 約30秒後、全体用の `GET /api/ingest/summary` に、自分の `user_id` の窓・作業・答えが増える
2. 全体用の画面(全体用ML)で、「個人学習」→ 自分を選び、シナリオを「dataから学習する」
3. 全体用で「全体学習」→ 学習して、「検知」に切り替える
4. 個人用を検知モードにし、窓が来たとき、異常ならクラスタ番号つきで、通知が出る
