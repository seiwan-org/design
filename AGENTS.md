## `design` の作業規約

複数の部分が同時に動いて、はじめて意味があるまとまりを、解く・読む・組み立てる・部品を掘る、の4活動で学ぶ場所。書式の正本は `core/applied-quiz/guides/format.md`。このフォルダにはガイドを複製しない。正本はフォルダの外にあるので、ここからリンクは張らない。

作業を始める前に、場面に対応するガイドを読む。

| 場面 | 正本 |
| --- | --- |
| 動くまとまりの問題を出す・条件を出して答えさせる | `core/applied-quiz/guides/solving.md` |
| 完成して動いているものを読ませ、質問する | `core/applied-quiz/guides/reading.md` |
| 対話でまとまりを一段ずつ作る | `core/applied-quiz/guides/assembling.md` |
| 1つの部品を、動いている状況の問題で掘る | `core/applied-quiz/guides/digging.md` |
| パス・frontmatter・見出し・lint の意味を確かめる | `core/applied-quiz/guides/format.md` |

## 不変条件

- 解く・読む・部品を掘るでは、頼まれるまで答えの本文を書かない。理由: 先に書くと、学習者の文面が残らない。正本は `core/applied-quiz/guides/solving.md`。
- `unanswered` のあいだは `## 学習者の答え` を置かず、残すときはその見出しを最後にして学習者の文面だけを書く。理由: 空の答え欄は、まだ残していないのに答えの場所が先に見える。
- 聞いた事実は、解くファイルと対の事実ファイルにだけ書き、そこへ答えを書かない。理由: 答えが混ざると、次に開いたときに先に出てしまう。
- 読む活動は、題材ごとに基本を1本にする。別の題材は別の `{slug}` で置く。派生は軸を1つだけにし、差分だけを書き、その基本の原稿は書き換えない。理由: 同じ題材の基本を書き換えると、変える前の文面が残らない。正本は `core/applied-quiz/guides/reading.md`。
- 組み立ての判断は学習者がする。決まる前の判断ファイルは置かない。判断メモの `status` は `recorded` だけにする。理由: このメモは練習の記録であり、採否台帳ではない。
- 部品を掘るとき、具体名は掘る部品1つだけにする。周りは役割の名前で書く。理由: 周りまで具体名にすると、掘っている部品がどれか分からない。
- 学習リポジトリ全体、外の練習ログのレビュー、採否台帳は、解く・読む・組み立てる・部品を掘るのファイルに書かない。用語だけの解説は `docs/` に置く。このフォルダの外へは出さない。
- ファイルを作成・更新したら、リポジトリのルートで検査がエラー0で終わることを確認する（標準ライブラリのみ。`uv` が無ければ `python` でよい）。

  ```bash
  uv run core/applied-quiz/lint_applied_quiz.py temp/design
  ```

## サンプル

書式の見本は `core/applied-quiz/references/` にある。このフォルダのファイルは、その見本と同じパスの形で、システム設計の題材を書いたものである。

| 書くもの | このフォルダの例 |
| --- | --- |
| 解く | `quiz/ec-cart-problem.md` |
| 聞かれた事実 | `quiz/queue-notification-problem-facts.md` |
| 読む・基本 | `walkthroughs/news-feed.md` |
| 読む・派生 | `walkthroughs/news-feed--aws.md` |
| 組み立て | `builds/internal-rag-chat.md` |
| 判断メモ | `builds/internal-rag-chat--01-ingestion-and-acl-sync.md` |
| 部品を掘る | `spotlights/azure-service-bus-order-queue-basics.md` |

## 導入先固有の運用

- 図は Mermaid で書く。数値には前提を書く。
- 調査は `web-lookup` を使う。
- 用語だけの解説は `docs/` にある。手順は `docs/AGENTS.md`。
- 発表資料は `builds/deliverables/` と `walkthroughs/deliverables/` にある。デッキのスキルは `.claude/skills/marp-deck/` にある。
