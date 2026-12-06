# 場合分けのルール
## 目的
顧客区分・料金種別・状態のような「区分」ごとの場合分けを、整理して書く。区分が増えたり、ルールが変わったりしても、直す場所を少なくする。

あちこちに同じ `if` や `switch` が重複したり、複数の区分の組み合わせで判断したりすると、見通しが悪くなる。

## ルール
| ルール | 理由 |
|---|---|
| 判断と、分岐後の処理は、それぞれメソッドに抽出する(`isChild()`、`child_fee()`) | 分岐の構造だけに集中して読める |
| 結果を入れるだけの変数(`result`)を作らず、その場で `return` する(早期リターン) | 余計な変数がなくなる |
| `else` を書かず、条件に当てはまったら `return` する(ガード節) | 分岐が、1行ずつの単文の並びになる |
| `if` の入れ子や `else` を使った複文は、単文に分ける | 区分を足すときに、1行足すだけで済む。順番を入れ替えても動く(疎結合) |
| 区分ごとに処理が増えるときは、区分ごとにクラスを作り、同じインターフェースで扱う(多態) | 使う側は、区分の違いを知らなくてよい。区分を足しても、使う側を直さない |
| 区分のオブジェクトを選ぶときは、`if` ではなく、名前から引ける対応表(Map)にする | 区分が増えても、`if` が増えない |
| 区分の一覧は、列挙型(enum)で書く。区分ごとの値や処理は、列挙の要素に持たせる(区分オブジェクト) | 区分の一覧が1か所で見え、名前から区分ごとのロジックを引ける |
| 状態の移り変わりは、「ある状態から移れる状態の集合」の対応表で書く | `if` / `switch` が要らず、状態やルールが変わっても、副作用の心配がない |

## 例
```text
// 悪い例: result を使い、else で分岐している
fee():
  if child?  then result = child_fee
  elsif senior? then result = senior_fee
  else result = adult_fee
  return result

// 良い例: ガード節。区分を足すときは、1行足すだけ
fee():
  return baby_fee   if baby?
  return child_fee  if child?
  return senior_fee if senior?
  adult_fee
```

```text
// 状態の移り変わりは、対応表で書く
allowed = {
  under_review: [approved, sent_back],
  approved:     [in_progress, finished],
  in_progress:  [suspended, finished],
}
can_transit(from, to): allowed[from].include?(to)
```

## 参考
- `PDFs/ObjectOrientedDesign/2-場合分けのロジックを整理する.pdf`
