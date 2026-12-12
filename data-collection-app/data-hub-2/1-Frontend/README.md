# data-hub-2 / 1-Frontend

作業中の打鍵を計測し(collect)、開始前と終了後のアンケート(フォームに入れた特徴量)を入力して記録する画面。React 19 + Vite + TypeScript。
API の一覧は `../3-Shared/api-list.json`(名前でメソッドとパスを引く。画面に `/api/...` を直接書かない)。

## 起動
```bash
npm install            # 初回だけ
npm run dev            # http://localhost:5180 (バックエンドは http://localhost:8010 へ中継)
npm run build          # 型の検査(tsc)と、ビルド(dist/)
```
| 環境変数 | 意味 | 既定 |
|---|---|---|
| `DATA_HUB2_BACKEND_PORT` | 中継先のバックエンド(`2-Backend`)のポート | 8010 |

## 画面と遷移
- **入力**:
  1. スタート画面: フォームを選ぶ → 「開始前アンケート」の入力欄がその場に出る(全項目に答えるまで、スタートは押せない。開始前アンケートが無いフォームは、すぐ押せる)。保存先(`ml/data/<フォルダ>`)と、終了後アンケートの有無も出る。続けて「利用者」を選ぶチップ(参加中の人だけ。ラベルは `表示名（id）`。前回選んだ人を覚える)。その下の「初めての方は登録」(ID と表示名。登録したら、その人を自動で選ぶ。利用者が1人もいなければ、開いて出す。エラーはその欄に出る)。**利用者を選ぶまで、スタートは押せない**。
  2. 計測中: 準備(ノイズ設定)の合図・経過時間・「作業終わり」・中止。
  3. 作業終わり: **終了後アンケートがあるフォーム**は、「終了後アンケート」の入力画面(`after_features` だけ)→ 記録。**無いフォーム**は、入力画面を通らず、すぐ「記録しました」を出して、スタート画面へ戻る。
  4. 開き直したら、`get_active_session` の状態の続きへ戻る。
- **フォーム作成**: 「フォーム」「特徴量」「利用者」の一覧(右上の + で新規、各行のペンで編集)と、それぞれの編集画面。
  - 共有されているフォーム(フォーム一覧の下): git で共有された `data-hub-2/forms/*.json` の一覧。`new` は「取り込む」ボタン(成功するとフォーム一覧を読み直して「取り込みました」。失敗の理由は、この節の上に出る)、`imported` は「取り込み済み」、`conflict` は「取り込めません」+ 理由、`invalid` は「ファイルが正しくありません」+ 理由。画面を開いたとき・取り込んだあと・書き出したあとに読み直す。
  - フォームの編集(編集のときだけ): 「共有用に書き出す」(保存済みの内容を `forms/<ファイル名>.json` に書き出す。編集内容が未保存のときは、先に保存するよう促して、押せない)。
  - 利用者の編集: ID(新規のときだけ入力)・表示名・メモ・参加中 / 参加を終了。**削除は無い**(参加を終えた人は、参加中を切る。記録は残る)。
  - フォームの編集: 名前・保存先のフォルダ(記録があるフォームは、読み取り専用)・「開始前アンケート」「終了後アンケート」の2つの節に、特徴量を入れていく(上へ・下へ・外す・追加。節ごとに「+ 特徴量を新しく作る」。作って戻ると、その節に入った状態になる)。どちらかが空でもよい(両方空は不可)。同じ特徴量を両方に入れてもよい(保存では「疲労(開始前)」「疲労(終了後)」のように名前が付く)。

## 構成(`src/`)
| 階層 | 部品 |
|---|---|
| `1-Atoms` | Button・Card・Chip・IconButton(ペン・プラス・ゴミ箱・上・下・戻る・閉じる)・TextField・Banner |
| `2-Molecules` | ScreenHeader・ListRow・TemplateRow・ScaleInput・ChoiceInput・FieldBlock・ModeBar・SubTabs・Toast・ConfirmButton(2段階の確認)・OptionListEditor・Timer・FeatureOrderRow |
| `3-Organisms` | FeatureList・FeatureEditor・FormList・FormEditor・QuestionnaireSection(アンケート1つ分の編集)・StartPanel・BeforeSurvey(開始前アンケート)・UserPicker・UserRegistration・UserList・UserEditor・SharedFormList(共有されているフォーム)・RecordHistory・CalibrationBox・MeasuringPanel・AnswerField・AnswerForm(終了後アンケート) |
| `4-Templates` | AppShell(見出し・モード・エラー・知らせ) |
| `5-Pages/01-Home` | Home(画面全体)・InputMode・BuildMode と、状態のフック(useNavigation・useCatalog・useTemplates・useSession・useCalibration・useRecords・useActions) |
| `functions/` | api-client(API呼び出し)・api-types・feature-kinds・feature-draft・form-draft(フォームの下書きと検査)・answer-draft・calibration-view(準備の合図の文言)・user(IDの検査・表示名・前回の利用者の記憶)・format |
| `theme/` `styles/` | 色などの変数(data-hub/app.html と同じ配色・ダーク対応)・共通のスタイル |

## 決まりごと
- `window.alert` / `confirm` は使わない(削除・中止は、画面の中の2段階の確認)。
- 日時は、タイムゾーンが付いていなければ UTC とみなす(`functions/format.ts`)。
- 計測の準備の段階は、`data-hub/calibration.py` と同じ(none / preparing / quiet / typing_soon / typing / analyzing / ok / low / error)。
