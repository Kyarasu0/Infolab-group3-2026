# 予測モードの API（Backend1：data-hub ⇄ Backend2：個人用ML）

学習モードと予測モードを切り替えたときに、データがどう流れるか、どの API を使うかをまとめたものです（林、2026-12-06）。

## 全体の流れ

```
センサ（collect.py）──5分ごとの窓──▶ data-hub（林, :8000）
                                         │ ① 学習用：POST /api/ingest/windows（今までどおり。どちらのモードでも送る）
                                         │ ② 予測用：POST /api/predict/windows（予測モードのときだけ）
                                         ▼
                                    個人用ML（川野, :8001）
                                         │ ③ 疲れ・ストレスありと判定したら
                                         ▼
                              data-hub の POST /api/v1/notify ──▶ Discord・ターミナルに通知
```

- **モードの本体は個人用ML**にあります（すでにある `GET/PUT /api/mode`）。data-hub は、それを10秒ごとに読みに行くだけです。
- 起動時のモードは `ML_MODE` で決まります。例：`ML_MODE=predict ./start.sh pi`
- 動かしている間は、アンケートの画面の上の「切り替える」から変えられます。これは data-hub の `PUT /api/v1/mode` を呼び、そのまま ML の `PUT /api/mode` に伝わります。
- 予測モードでも、①（学習用の保存）は続けます。答え（開始・休憩・終了）も、今までどおり ML に送ります。

## ② POST /api/predict/windows（data-hub → 個人用ML）【川野くんが作る】

data-hub が、新しい窓が届くたびに送ります。送るのは、予測モードで、作業中で、休憩中でないときだけです。

**送る中身**
```json
{
  "user_id": "hayashi",
  "session_id": 12,
  "windows": [
    {"window_start": "2026-12-06T10:00:00+09:00", "window_end": "2026-12-06T10:05:00+09:00",
     "coverage": 1.0, "samples": 240000, "n_events": 250, "speed": 4.2, "...": "windows.csv の残りの列"}
  ],
  "notify_url": "http://localhost:8000/api/v1/notify"
}
```
- `windows` は `/api/ingest/windows` と同じ形です（windows.csv の行。数の列は数、空欄は null）。ふつうは1件ですが、まとめて届くこともあります。
- 特徴量の列（`process_settings.json` の `feature_keys`）を取り出して `/api/predict` と同じ予測にかけるのは、ML 側でお願いします。

**返してほしい中身**（200）
```json
{"results": [{"window_end": "2026-12-06T10:05:00+09:00", "state": "fatigue", "subtype": 1,
              "anomaly_score": 0.83, "state_probabilities": {"fatigue": 0.7, "stress": 0.2, "both": 0.1}}]}
```
- data-hub は、返ってきた `state` をログ（`[predict] hayashi: 予測 1 件 → ['fatigue']`）に出すだけで、通知は出しません。通知は③で出します。
- 予測は「今」の状態を知るためのものです。そのため、送れなかった窓（ML が止まっていた、など）は、後から送り直しません。①の学習用は、今までどおり送り直します。
- 待つ時間は20秒までです（`PREDICT_TIMEOUT_SEC`）。

## ③ POST /api/v1/notify（個人用ML → data-hub）

②で受け取った `notify_url` に送ってください。

```json
{"user_id": "hayashi", "state": "fatigue", "session_id": 12,
 "window_end": "2026-12-06T10:05:00+09:00", "subtype": 1, "fatigue": 0.83}
```
| 項目 | 必須 | 意味 |
|---|---|---|
| `user_id` | ○ | 利用者 |
| `state` | | `fatigue` / `stress` / `both`。文面が変わる。`normal` のときは呼ばないでください |
| `session_id` | | ②で受け取った作業の番号。その作業がもう終わっていたら、通知しない |
| `fatigue` / `stress` | | 0〜1 の推定値（記録用。文面に疲労度が付く） |
| `subtype` / `window_end` | | 記録用 |
| `message` | | 文面を自分で決めるとき |
| `force` | | `true` なら、下の確認をせずに出す（試験用） |

**返る中身**
- 出したとき：`{"delivered": true, "notification_id": 5, "delivered_at_ms": ...}`
- 出さなかったとき：`{"delivered": false, "reason": "..."}`
  - 理由は次の4つです。作業中でない／休憩中／予測に使った作業がもう終わっている／前の AI の通知から20分たっていない（`NOTIFY_AI_COOLDOWN_MIN`）
  - 窓は5分ごとに届くので、ML 側で間隔を考えなくても、通知が連続しないようにしています。

通知には、ほかの通知と同じく「休憩した／まだ大丈夫」のリンクが付きます。押された結果は `GET /api/v1/users/{user_id}/notification_outcomes` で見られます。

## モードの API（data-hub）

| API | 中身 |
|---|---|
| `GET /api/v1/mode` | `{"mode": "train" か "predict", "ml_reachable": true}`。ML が止まっていると `{"mode": null, "ml_reachable": false}` |
| `PUT /api/v1/mode` | `{"mode": "predict"}`。ML が学習中なら 409、ML が止まっていたら 503 |
