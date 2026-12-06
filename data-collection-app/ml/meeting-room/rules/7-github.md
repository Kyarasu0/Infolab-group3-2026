# GitHub のルール
## 目的
作業の種類と履歴が、ブランチ名とコミットメッセージから分かるようにする。main は、常に動く状態にする。

## タグ
作業の種類を表す。ブランチとコミットの「種類」は、このタグに揃える。`Resolving-Conflict` と `Resolving-User-Rule-Violations` は、Issue のタグだけで、ブランチとコミットの種類にはしない。

| タグ | ブランチの種類 | コミットの種類 | 付ける場面 |
|---|---|---|---|
| Docs | `docs` | `docs` | ドキュメントの追加・修正 |
| Feature | `feature` | `feat` | 機能の追加 |
| Improvement | `improvement` | `improvement` | すでに作った機能の向上 |
| Fix | `fix` | `fix` | 不具合の修正 |
| Refactoring | `refactoring` | `refactor` | 動作を変えない、コードの整理 |
| Test | `test` | `test` | テストコードの追加・修正 |
| Chore | `chore` | `chore` | 雑務(設定、依存の更新など) |
| Resolving-Conflict | なし(Issue のみ) | なし | コンフリクトを起こしている Issue を解決するとき |
| Resolving-User-Rule-Violations | なし(Issue のみ) | なし | ユーザーのルールから外れている Issue を解決するとき |

## ルール
| 項目 | ルール | 理由 |
|---|---|---|
| 言語 | ドキュメントも、コミットメッセージも、日本語 | 読み手が、同じ言葉で理解できる |
| ブランチ名 | `種類/内容` の形にする。内容は、英小文字のケバブケース(例: `docs/definitions-and-rules`) | 名前から、作業の種類と内容が分かる |
| コミット | Conventional Commits の形にする(例: `feat: 〜`)。1つの意図につき、1コミット。メッセージは、何をしたかが分かる文にする | 履歴を追い、戻しやすくする |
| AI が書いたコミット | 種類に `-by-claude` をつける(例: `docs-by-claude: 〜`) | 人と AI のどちらが書いたかを、履歴から追える |
| main | 常に動く状態にする。ブランチの取り込みは、`--no-ff` のマージ(PR)で行う | 作業のまとまりが、履歴に残る |
| 確認が必要な操作 | push、merge、削除、外部への送信は、ユーザーの指示があるときだけ行う | 戻しにくい、または外に出る操作だから |

## 参考
- kubell 選考課題 `meeting-room/rules/project-rules.md`(`HR-kubell-coding-test`)
- kubell 選考課題の Git 履歴(コミットの種類は、`docs`・`feat`・`refactor`・`fix` に `-by-claude` がついた形)
