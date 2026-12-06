# data/

取得したデータの置き場です(今は空)。学習用は `training_data.npz` として置きます。

| キー | 中身 |
|---|---|
| `normal_x` | 通常時のタイピングの特徴量(オートエンコーダーの学習用)。形は (サンプル数, 特徴量数) |
| `labeled_x` | ストレス・疲労などの特徴量。`normal_x` と同じ特徴量数 |
| `labels` | `labeled_x` の状態ラベル(例: `stress`, `fatigue`) |

特徴量の数は自由です(3次元以上の配列は、サンプルごとに平坦化されます)。
別の場所のファイルを使うときは、環境変数 `ML_TRAINING_DATA` で指定します。

## 取り込んだデータ(`ml.db`)
アンケート側のサーバ(data-hub)から、5分の窓と、作業・答えが、自動で送られてきます。`ml.db`(SQLite)に保存されます(git では管理しません)。
場所は、環境変数 `ML_DATA_DB` で変えられます。件数は `GET /api/ingest/summary` で見られます。

| 表 | 中身 |
|---|---|
| `windows` | 5分の窓(collect.py の特徴量)。同じ人・同じ開始時刻は1件だけ |
| `sessions` | 作業(開始・終了の時刻、状態)。何度送られても上書き |
| `answers` | 開始・休憩・終了の答え(疲労・ストレス1〜5、眠気など)。同じ答えは1件だけ |

個人用の学習は、`user_id` で絞って使います。全体用は、絞らずに全員分を使います。

## データセット(`data-version<N>/`)
特徴量の組み合わせごとに、人ごとの `.db` を `data-version<N>/` にまとめます(`ml_<名前>.db`。git では管理しません)。
- `data-version1/`: `ml_hayashi.db`・`ml_nakanishi.db`・`ml_kyarasu.db`(特徴量は `processes/process_settings.json` の `feature_keys`)
- 特徴量を変えたデータ(例: 寿司打の結果を足す)は、`data-version2/` 以降に置く
- シナリオから、どのデータセットを使うか指定する仕組みは、これから作る。それまでは、今までどおり `ml.db` / `ml-global.db`(`ML_DATA_DB`)を使う
