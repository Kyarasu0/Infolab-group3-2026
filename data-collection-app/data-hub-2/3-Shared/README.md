# 3-Shared/
フロント(`1-Frontend`)とバックエンド(`2-Backend`)が、**両方読む**決まりごと。

| ファイル | 中身 |
|---|---|
| `api-list.json` | APIの一覧(名前・メソッド・パス・担当ファイル・説明)。フロントは名前で呼び、バックエンドは `2-Backend/api/` の関数に結びつける |
| `concept/feature-kinds.json` | 特徴量の答え方の種類(`scale`・`number`・`choice`・`text`)と、画面の表示名 |

## データの形(APIでやり取りするもの)
```text
利用者  {user_id, display_name, active, note, record_count, created_at, updated_at}
        user_id: 英小文字・数字・- _ の32文字まで(登録のときに、小文字にそろえる)。計測データのフォルダ名(collect-2 の --name)になる
        active: 参加中か。false の人は、スタートで選べない(削除はしない。記録が残る)
特徴量  {id, name, description, kind, options[], min_value, max_value, unit, form_count, created_at, updated_at}
        kind: scale(1〜5) / number(min_value〜max_value・unit) / choice(options から1つ) / text(自由記述)
フォーム {id, name, data_folder, before_features: 特徴量[](開始前アンケート。入れた順), after_features: 特徴量[](終了後アンケート。入れた順),
         record_count, created_at, updated_at}
        data_folder: ml/data/ の中の、このフォームの保存先のフォルダ名(英数字と - _、40文字まで。フォームごとに違う)
        before_features・after_features は、どちらかが空でもよい(両方空は不可)。同じ特徴量を、両方に入れてもよい

作業    {id, form_id, form_name, data_folder, user_id, user_display_name, status, started_at, ended_at|null, collect_enabled,
         before_features, after_features(スタートしたときの写し), before_values: 記録の値[](スタートのときに答えた、開始前アンケート)}
        status: measuring(計測中) → answering(作業終わり。終了後アンケートの入力待ち) → done(記録した) / cancelled(中止)
        終了後アンケートが無いフォームは、作業終わりで、answering を通らずに done になる
        collect_enabled: false のときは、この PC では collect-2 を動かさない(センサのない PC で試すとき)
準備    {phase, elapsed_sec, events, warning, detail, durations: {quiet, countdown, typing}}
        phase: none(計測を動かしていない) / preparing / quiet(触れない 5秒) / typing_soon(3秒前) / typing(30秒打つ)
               / analyzing(基準を計算中) / ok / low(打鍵が少ない。やり直しをすすめる) / error
記録の値 {feature_id, base_name, name, phase, kind, unit, value}
        phase: before(開始前) / after(終了後)。name は、base_name に「(開始前)」「(終了後)」を付けたもの(例: 疲労(開始前)・疲労(終了後))
記録    {id(=作業のid), form_id, form_name, data_folder, user_id, user_display_name, started_at, ended_at, duration_sec, answered_at,
         values: 記録の値[](開始前 → 終了後の順)}   ← 答えた時点の特徴量の名前を残す
```
- 作る・編集するときに送るもの
  - 特徴量 = `{name, description, kind, options, min_value, max_value, unit}`
  - フォーム = `{name, data_folder, before_feature_ids, after_feature_ids}`(`data_folder` は省略可。省略すると `form-<フォームのid>`)
  - 利用者 = `{user_id, display_name, note, active}`(登録は `display_name`・`note`・`active` を省略できる。直すときは、送った項目だけ書き換える)
  - スタート = `{form_id, user_id, before_values}`(`user_id` は、登録済みで参加中の利用者。`before_values` = `{"<特徴量のid>": 値}`。開始前アンケートがあるフォームでは、全項目の答えが要る)
  - 終了後アンケートの答え = `{values: {"<特徴量のid>": 値}}`
- フォームの共有ファイル(`data-hub-2/forms/<保存先>.json`) = `{format: "data-hub-2-form", version: 1, form: {name, data_folder, before: [特徴量の名前], after: [特徴量の名前]}, features: [{name, description, kind, options, min_value, max_value, unit}]}`。共有の一覧 = `{file, name, data_folder, before_count, after_count, status(new / imported / conflict / invalid), reason}`
- 記録は、データベース(`data/data-hub-2.db`)のほかに、`ml/data/<data_folder>/sessions.json` にも書き出す。計測のデータ(collect-2)も、同じ `ml/data/<data_folder>/<user_id>/<日付>/` に残る
- 計測の準備の段階の読み取りは、`data-hub/calibration.py` と同じ(collect-2 のログから読む)
