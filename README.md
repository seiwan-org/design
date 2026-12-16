# 設計の学習

設計判断を読んで練習する。やることは「読む」と「練習する」の2つ。エージェント向けのルールは [AGENTS.md](AGENTS.md)。

どのフォルダも中を「分野 > 単元 > 題材」の3段で分けている（例: `reading/data/consistency/live-ticket-sales/`）。一覧は上から順に読む・解くのが推奨の順。分け方と順番の正本は、親リポジトリ engineer-learn の `learning/curriculum.yaml`（このリポジトリの [curriculum.yaml](curriculum.yaml) はその生成コピー）。

扱う設計は2つの規模に分け、一覧の列で示す。

- **system** — 複数の部品（サービス・キュー・ストレージ・ネットワーク）が同時に動いて成り立つ設計
- **code** — 1つのアプリ・モジュールの中の設計判断。状態の置き場所、分割、API・型の形、ライブラリ・フレームワークの採用など

## 読む — [reading/](reading/README.md)

完成した設計（要件・規模・構成・判断）を読み、分からないところを AI に質問する。質問と回答は題材ごとの `QA.md` に残り、ほかの人も読める。

- 題材ごとにフォルダ1つ。本文は `01-design.md`、特定クラウドに載せた派生は `aws.md` など、設計判断の記録は `decisions/`
- 本文の末尾の「問い」から選んで「Q03 教えて」のように聞いてもよい

## 練習する — [practice/](practice/README.md)

1. お題を選ぶ（または AI に「お題を出して」と頼む）。お題は状況・要件・規模だけで、答え方の決まりはない
2. `workspace/{お題}/answer.md` に好きな形で書く（箇条書き・図・途中まででもよい）。`workspace/` は Git に入らない自分だけの作業場
3. AI に「見て」と頼むと、良い点・抜け・リスクと、追加課題（規模10倍・障害・要件変更・別クラウドなど）が `answer.md` の末尾に返ってくる
4. 2〜3 を繰り返す。区切りがついたら、どちらかの形で共有する
   - 回答を記録として残す: AI に「共有して」と頼むと、最終状態の回答と振り返りだけに整えて [answers/](answers/README.md) に置く。ほかの人の回答もここで読める（解いてから読む）
   - 読み物にする: 残す価値のある設計なら、AI が読み物（`reading/`）に書き直す

AI は頼まれるまで模範解答を書かない。

## そのほか

- 技術そのもの（Redis・PostgreSQL の仕組みなど）の解説は concepts リポジトリの `knowledge/` にある
- 発表資料（pptx）は頼んだときだけ、題材フォルダの `deliverables/` に作る。重いので Git 管理しない（`.gitignore`）
- `just lint` で置き方の規約を検査する。`just index` で一覧を作り直す。`just mermaid` で Mermaid 図を検査する
- 新しいお題・読み物を design だけで書くときは `practice/inbox/`・`reading/inbox/` に置く。分野・単元への登録は engineer-learn のルートで行う
