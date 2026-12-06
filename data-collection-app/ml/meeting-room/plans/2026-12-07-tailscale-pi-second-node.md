# ラズパイを、チームの tailnet に「2つ目の tailscaled」でつなぐ計画

状態: **計画のみ(まだ実装しない)** / 関連: INF-36(Tailscale)、`ml/TAILSCALE.md`

## 背景
- 個人用ML(ラズパイ)から、全体用ML(サーバー)へ、作業終了のデータを送る(`ML_GLOBAL_URL`)。外のネットワークからも送れるように、チームの tailnet を使う。
- Tailscale は **端末単位**。端末を tailnet に入れると、標準の設定では、tailnet の全端末が、その端末の全ポートに届く。
- 学校メールで新しくチームの tailnet を作る(決定)。
- ラズパイは、すでに個人の tailnet(`100.99.2.11`)に入っていて、`tailscale serve` で KDT(`127.0.0.1:3939`)を tailnet に出している。**ラズパイ本体をチームの tailnet に入れると、チームの全員が、KDT にも届いてしまう。**
- ラズパイで待ち受けているもの(`ss -ltnp`): 22(SSH)、8000(data-hub と思われる)、8001(個人用ML)、5173(画面の開発サーバー)が 0.0.0.0 / 全部。3939(KDT)が 127.0.0.1。
- ラズパイには Docker が入っていない。

## 要件
1. ラズパイから、全体用MLへ送れる(送るだけ。ラズパイ側の公開は要らない)
2. チームの他のメンバーから、ラズパイの KDT・SSH・8000・8001・5173 に、届かない
3. 今の個人 tailnet と、KDT の公開(`tailscale serve`)は、変えない
4. 個人用ML のコードは、変えない(環境変数だけ足す)
5. 管理者権限(root)が、できるだけ要らない

## 検討した案
| 案 | 中身 | 判断 |
|---|---|---|
| ラズパイ本体を、チームの tailnet に入れる | いちばん簡単 | ACL で絞らないと、KDT などに届く。今の個人 tailnet と、入れ替えになる |
| 全体用サーバーだけを、Node sharing で、個人 tailnet に共有する | ラズパイは今のまま | 共有を受ける側の手間と、人数の上限の確認が要る。要件は満たす。**予備案** |
| Tailscale だけのコンテナ(sidecar) | 別のネットワーク空間 | Docker が無いので、見送り |
| **2つ目の `tailscaled`(userspace-networking)** | 別プロセスで、チームの tailnet に入る | **この計画で採用の方向** |

## 採用する案: 2つ目の tailscaled
### 仕組み
- 今ある `tailscaled` はそのまま。別のソケット・別の状態の置き場で、2つ目を、`--tun=userspace-networking` で動かす。
- userspace-networking は、OS のネットワーク(IP・経路)を触らない。外から入る道が、できない。待ち受けるものも、何も置かない。
- チームの tailnet からは、「もう1台の端末」として見えるが、触れるポートがない。
- 送信は、2つ目が開ける HTTP プロキシ(`localhost:1055`)を通す。個人用MLの起動に `HTTPS_PROXY=http://127.0.0.1:1055` と `NO_PROXY=localhost,127.0.0.1` を足す(送信は標準ライブラリの `urllib` で、環境変数のプロキシが効く見込み)。
- 今ある `tailscaled`(個人 tailnet、KDT の `serve`)は、何も変わらない。

### 起動のイメージ(未検証)
```bash
tailscaled --tun=userspace-networking \
  --socket=$HOME/.tailscale-team/ts.sock --statedir=$HOME/.tailscale-team \
  --port=41642 --outbound-http-proxy-listen=localhost:1055
tailscale --socket=$HOME/.tailscale-team/ts.sock up \
  --authkey=<チームの auth key> --hostname=pi-<名前>
```
- `--port` は、今ある `tailscaled` との衝突を避けるためにずらす
- 常駐は、KDT と同じ `systemctl --user` のサービスにする(`~/.config/systemd/user/`)
- auth key は、チャットやリポジトリに置かず、ラズパイの環境ファイル(権限 600)に置く

### チームの tailnet 側(人の操作)
- 管理画面で、`tag:pi` を付けた auth key を作る
- ACL: `tag:pi` から、全体用サーバー(`tag:ml-global`)の 443 だけを許可する。`tag:pi` への入口は、許可しない
- 全体用サーバーは、`tailscale serve --bg 8002` で出す(`ml/TAILSCALE.md`)

## 実装の前に確認すること
1. 一般ユーザーで、`tailscaled` を userspace で起動できるか(ラズパイの OS・権限)
2. `urllib` が、`HTTPS_PROXY` を通して、https の全体用に送れるか(プロキシへの CONNECT)
3. 2つの `tailscaled` が、同じラズパイで、同時に動くか(ポート・状態の置き場の衝突がないか)
4. 無料枠の人数(公式の説明では、Personal プランで 6 ユーザー。最新は https://tailscale.com/pricing で確認)
5. 上の3つが通らないとき: 予備案(全体用サーバーの Node sharing)に切り替える

## 実装するときの手順(案)
1. ラズパイで、確認項目 1〜3 を、小さく試す(個人用MLは触らない)
2. `systemctl --user` のサービスファイルと、`ml/TAILSCALE.md` の手順を書く
3. チームの tailnet を作り、auth key と ACL を、人が登録する
4. ラズパイで、2つ目を起動し、`ML_GLOBAL_URL` と `HTTPS_PROXY` を設定する
5. `ml/TAILSCALE.md` の「通しの確認」を行う
6. KDT・SSH・8000・8001・5173 に、チームの別の端末から届かないことを、確かめる

## 決まっていないこと
- 全体用サーバーが置かれる場所と、端末の名前
- チームのメンバーが、ラズパイの何かを見る必要があるか(今は、要らないとして計画)
