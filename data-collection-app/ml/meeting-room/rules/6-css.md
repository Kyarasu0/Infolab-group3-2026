# CSS のルール
## 目的
CSS の書き方と順番を決めて、設定の抜けがないかを確かめやすくし、どこに何が書いてあるかをすぐ分かるようにする。

## 基本
| ルール | 理由 |
|---|---|
| CSS は、部品ごとの `名前.module.css` に書き、`名前.tsx` と対にする | 見た目と描画を、同じ場所で追える(`3-small-and-clear` を参照) |
| 1行に、1つの宣言を書く | 差分が追いやすい |
| 大きさは、px より % を使う | ウィンドウの比率が変わっても、崩れにくい |
| 色・間隔・文字の大きさは、`theme/` のパレット由来の CSS 変数だけを使う。色コードを、個別の CSS に直接書かない | 値を1か所にまとめ、変更を1か所で済ませる |
| 全体の CSS(`global.css`)は、リセットとパレットの読み込みだけにする | 部品の見た目が、全体の CSS に混ざらない |

## 部品の番号とクラス名
| ルール | 理由 |
|---|---|
| 部品のフォルダは、「番号-名前」にする(例: `components/1-Atoms/01-Button/`)。階層のフォルダは、1桁の番号をつける(`1-Atoms` 〜 `5-Pages`)。部品の番号は、並び順がそろうように、2桁にそろえる(`01`〜`20`) | 並びで、部品の大きさと順番が分かる |
| 番号は、ファイルの木の並びに合わせる。まだ作っていない部品の番号は、空けておく | あとで作っても、番号が変わらない |
| 1つの階層の部品は、20個までにする。超えるときは、機能のまとまりで階層を分け直す | 部品の番号を2桁に収めて、クラス名を短く保つ |
| CSS には、普通のクラス名(`.button`)を書く。ビルドのときに、自動で「ID-ファイル名-クラス名」に変える | 部品ごとに名前が重ならず、検証画面からも場所が分かる |

- ID は、階層の番号(1桁)と部品の番号(2桁)を並べたもので、先頭に `c` をつける(クラス名が数字で始まると、CSS として扱えないため)
- 例: `1-Atoms/01-Button/Button.module.css` の `.button` → `c101-Button-button`
- 自動で変える設定は、Vite の `generateScopedName`(`vite.config.ts`)に書く
- ブラウザの検証でクラス名を見たら、`c` を除いた数字で場所が分かる(`101` は `1-Atoms/01-Button`、`304` は `3-Organisms/04-ScreeningList`。先頭の1桁が階層、残りの2桁が部品)

## 区分のコメント
宣言は、次の8つの区分のコメントで区切り、この順に書く。

| 順 | 区分 | 書くもの(例) |
|---|---|---|
| 1 | 大きさ設定 | `width`、`height`、`min-width`、`max-width` |
| 2 | バックグラウンド設定 | `background-color`、`background-image` |
| 3 | 要素配置設定 | `display`、`flex-direction`、`position` |
| 4 | 配置基準設定 | `align-items`、`justify-content`、`top`、`left` |
| 5 | 余白設定 | `padding`、`margin`、`gap` |
| 6 | 文字設定 | `font-size`、`font-weight`、`color`、`text-align` |
| 7 | 装飾設定 | `border`、`border-radius`、`box-shadow`、`backdrop-filter` |
| 8 | アニメーション設定 | `transition`、`transform`、`animation` |

- 当てはまる宣言がない区分は、コメントは「`/* その他 */`」
- コメントは、`/* 大きさ設定 */` の形で、区分の最初の宣言の上に1行だけ書く
- 順番を決めておくと、設定の抜けがないかを確かめられる(網羅性)
- コメントは、1行を80文字以内にする。括弧は半角にし、文末の「。」は書かない
- 例に挙げたプロパティは目安。どの区分にも当てはまらないものは、最も近い区分に入れる

## 例
```css
.card {
    /* 大きさ設定 */
    width: 100%;

    /* バックグラウンド設定 */
    background-color: var(--color-surface);

    /* 要素配置設定 */
    display: flex;
    flex-direction: column;

    /* 余白設定 */
    padding: var(--space-medium);
    gap: var(--space-small);

    /* 装飾設定 */
    border-radius: var(--radius-medium);
}
```

## 参考
- kubell 選考課題 `meeting-room/rules/Frontend/css-rules.md`(`HR-kubell-coding-test`)
