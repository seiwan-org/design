全体ルールはルートの [AGENTS.md](../AGENTS.md) を参照。

# practice の書き方

練習のお題を置く。お題は「どんな状況で、何を、どの規模で」だけを書き、答え方は指定しない。回答は各自の `workspace/{slug}/answer.md`（Git 外）に書く。進め方は [design-practice スキル](../.claude/skills/design-practice/SKILL.md)。

## 置き方

- 1お題1ファイル `practice/{分野}/{単元}/{slug}.md`。分野・単元・並び順・規模（`scale`）・一言（`summary`）・掘る部品（`focus`）は正本（ルートの engineer-learn の `learning/curriculum.yaml`）に書く（[AGENTS.md](../AGENTS.md)「階層（分野 > 単元 > トピック）と正本」）。お題を足すときは正本に1行足して `just sync` してから置く。
- design だけを開いていて正本を直せないときは `practice/inbox/{slug}.md` に置く（[inbox/README.md](inbox/README.md)。`just lint` は警告）。
- `{slug}` は英小文字のケバブケースで、`workspace/{slug}/` と同じ名前にする。`workspace/` は分けないので、slug は design 全体で一意にする。
- 一覧（[README.md](README.md)）は `just index` が正本の生成コピーから作る。手で書かない。「次の題材（お題の候補）」節は手書き。

## frontmatter

```yaml
---
authors: [seiwan]               # 書いた人（git config user.name）
created: 2026-12-06
updated: 2026-12-06
focus: Azure Service Bus        # 任意。1つの部品・サービスを掘るお題のときだけ、その名前（正本の focus と同じにする。違うと lint が警告）
---
```

## 本文

`# {お題名}` の下に、次を書く。見出し名・順番は内容に合わせて変えてよい。

- **状況** — どんなサービスで、誰が何をするか
- **要件** — 機能・非機能。数値には前提を添える
- **規模** — ユーザー数・QPS・データ量など
- **スコープ外** — 考えなくてよいこと（あれば）
- **考える観点の例**（任意）— `<details><summary>考える観点の例</summary>` に畳んで置く。問いの形で書き、答えは書かない

`focus` のあるお題は、周りの部品を役割の名前で書き、具体名は掘る部品1つだけにする。理由: 周りまで具体名にすると、掘っている部品がどれか分からない。掘る部品の参考資料を付けるときも `<details>` に畳む。

## code のお題

規模の区分（system / code）は [AGENTS.md](../AGENTS.md)「規模（system / code）」。規模が `code` のお題は、上の書き方に次の差分がある。

- **規模** — ユーザー数・QPS ではなく、件数・画面数・同時に操作する人数など、アプリの中で効く数を書く。
- **現状のコード** — 問題のある今のコードの抜粋を載せてよい。不具合・不満は症状として書き、直し方の方向が分かる書き方（コメント・名前の付け方を含む）はしない。
- **focus** — ライブラリ・フレームワークや、その機能の名前を書いてよい（例: `focus: React Server Components`）。

## 書かないもの

- 設問の番号付きリスト・回答欄・回答の型・status。理由: 回答指針が細かいと、解くこと自体が負担になる。
- 模範解答・答えの方向が分かる書き方。理由: 自分で考える前に答えが見えると、練習にならない。
- 学習者の回答・フィードバック（`workspace/` に書く）。
- `answers/` へのリンク。理由: お題を読んだ人が、解く前に回答を見てしまう。
