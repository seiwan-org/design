---
name: design-practice
# 規約の正本: AGENTS.md「不変条件」と「共通ベースライン」4・5、answers/AGENTS.md。このファイルには練習の進め方とフィードバック・追加課題の観点だけを書く
description: Runs a system-design practice loop in this repository — picks or drafts a prompt in practice/{slug}.md, reads the learner's free-form answer in workspace/{slug}/answer.md, appends dated feedback (strengths, gaps, risks) plus one or two follow-up challenges (requirement change, failure, 10x scale, another cloud), shares a cleaned-up final answer to answers/{slug}/, and promotes a finished design to reading/{slug}/. Use when asked to "お題を出して", "見て", "フィードバックして", "レビューして", "追加課題", "共有して", "回答を残して", "読み物にして", "昇格して", or to start practicing a design topic.
---

# design-practice

練習は「お題を選ぶ → 自由に書く → AI がフィードバックと追加課題を出す → また書く」の繰り返し。回答とフィードバックは `workspace/`（Git 外）に置く。共有・記録したい回答は整えて `answers/` へ、残す価値のある完成形は `reading/` へ昇格する。

## 起動時の情報

- 今日: !`date +%Y-%m-%d`

## 1. お題を選ぶ・作る

- 既存のお題は [practice/README.md](../../../practice/README.md)。学習者が選ぶ。
- 新しいお題を頼まれたら、[practice/AGENTS.md](../../../practice/AGENTS.md) に従って `practice/{slug}.md` を書き、一覧に1行足す。
- `workspace/{slug}/answer.md` が無ければ作る。中身は次の雛形だけにする（回答の型は作らない）。

  ```markdown
  # {お題名}

  お題: practice/{slug}.md

  （ここに自由に書く。箇条書き・図・途中まででもよい）

  ## AI フィードバック
  ```

## 2. 回答にフィードバックする

1. `practice/{slug}.md` と `workspace/{slug}/answer.md` を読む。「AI フィードバック」欄の前回分も読み、同じ指摘を繰り返さない。前回の追加課題に学習者が応えていれば、そこから始める。
2. 「AI フィードバック」欄の末尾に `### {今日}` の見出しで追記する（同じ日の2回目は `### {今日}（{何への}）`）。学習者の文面は書き換えない。
3. 書く内容は次の4つ。短く、箇条書きで。
   - **良い点** — 判断の理由まで書けている所。1〜3個
   - **抜け・リスク** — 要件や規模に照らして足りない所。**答えではなく問いの形**で書く（例: 「キューが10分止まったら、注文はどこに残っている?」）
   - **追加課題** — 1〜2個（下の観点から選ぶ）
   - **関連** — 関係する読み物（`reading/{slug}/`）や concepts の `knowledge/` のトピック名
4. 学習者が「答えを見たい」「模範解答を」と言ったときだけ、具体的な設計を示す。

### 追加課題の観点

回答で固まった前提を1つだけ揺さぶる。一度に複数を変えない。

| 観点 | 例 |
| --- | --- |
| 規模 | 書き込みが10倍・特定の1件にアクセスが集中する |
| 障害 | DB のプライマリが落ちる・キューが詰まる・リージョンが落ちる |
| 要件変更 | 順序保証が必要になる・削除の即時反映・監査ログが要る |
| 整合性 | 二重送信・遅れて届く古いデータ・二重書き込みの隙間 |
| コスト | 予算が半分・アイドル時間が長い |
| 実装先 | 別のクラウド（AWS / Azure / GCP）・マネージドを使えない |
| 運用 | デプロイ中の接続・スキーマ変更・データ移行 |

## 3. 回答を共有する

学習者が「共有して」「回答を残して」と頼んだら、[answers/AGENTS.md](../../../answers/AGENTS.md) に従って `answers/{slug}/{今日}-{名前}.md` を作る。`{名前}` は回答の中身から付け、学習者に確認する。

1. `workspace/{slug}/answer.md` を読む。
2. 回答部分をコピーし、**最終状態だけを残す**。捨てた案・迷走・書きかけ・重複を削り、後から変えた所は変えた後の形にする。削る・並べ替える・見出しを付ける・短く言い換えるまでにとどめ、学習者が書いていない設計は足さない。
3. 「AI フィードバック」欄を「振り返り」に要約する（良かった判断・残った問い・次に試すなら）。日付ごとのやり取りは持ち込まず、問いの形のまま書く。
4. [answers/README.md](../../../answers/README.md) の一覧に1行足し、`just lint` を通す。
5. `workspace/{slug}/` は消さない。

## 4. 読み物へ昇格する

区切りがついて残す価値がある（判断に理由があり、ほかの人が読んで学べる）と思ったら昇格を提案する。昇格するかは学習者が決める。

1. [reading/AGENTS.md](../../../reading/AGENTS.md) に従い `reading/{slug}/` を作る。`README.md` の `authors` は回答を書いた人（`git config user.name`）。
2. **書き直す。** 回答とフィードバックの往復から、最後に決まった設計だけを `01-design.md` にまとめる。途中の迷い・フィードバックのやり取りは持ち込まない。大きな判断は `decisions/NN-*.md` に分ける。
3. [reading/README.md](../../../reading/README.md) の一覧に1行足し、`just lint` を通す。
4. `workspace/{slug}/` は消さない。
