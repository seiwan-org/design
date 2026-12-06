リポジトリの概要は [README.md](README.md) を参照。

# ルール

## このリポジトリの役割

設計判断を読んで練習する。活動は「読む」と「練習する」の2つで、置き場所をトップフォルダで分ける。

| フォルダ | 役割 | Git |
| --- | --- | --- |
| [reading/](reading/README.md) | 読み物。完成した設計と、その設計判断・質問と回答 | 管理する |
| [practice/](practice/README.md) | 練習のお題。状況・要件・規模だけ | 管理する |
| [answers/](answers/README.md) | 共有・記録したい回答。最終状態と振り返りだけ | 管理する |
| `workspace/` | 各自の回答と AI のフィードバック、調べたメモ | 管理しない（`.gitignore`） |

技術そのもの（Redis の仕組み、CAP 定理など）の解説はここに置かず、concepts リポジトリの `knowledge/` に書く。理由: 技術の仕組みの解説は concepts、設計判断は design、と役割を分ける。

### 規模（system / code）

`practice/`・`answers/`・`reading/` は、中を規模で `system/`・`code/` に分ける。`workspace/` は分けない（`{slug}` は規模をまたいで一意）。

| 規模 | 扱うもの |
| --- | --- |
| `system` | 複数の部品（サービス・キュー・ストレージ・ネットワーク）が同時に動いて成り立つ設計 |
| `code` | 1つのアプリ・モジュールの中の設計判断（状態の置き場所、分割、API・型の形、ライブラリ・フレームワークの採用） |

- 迷ったら「判断を変えたときに影響が及ぶ範囲」で決める。1つのアプリの中で閉じるなら `code`、ほかの部品にも及ぶなら `system`。
- 技術の採用は3つ目の区分にせず、この範囲で振り分ける（例: アプリ内のライブラリ選定は `code`、メッセージ基盤の選定は `system`）。理由: 区分を増やすと振り分けで迷う。
- 回答に動くコード・テスト・pnpm プロジェクトが要るようになったら、`code/` を別リポジトリに分けることを考える。

## 作業ごとに読むもの

サブフォルダの AGENTS.md・スキルは自動では読まれない。作業の前に読む。

| 作業 | 読むもの |
| --- | --- |
| 読み物を書く・質問に答える | [reading/AGENTS.md](reading/AGENTS.md) |
| お題を作る | [practice/AGENTS.md](practice/AGENTS.md) |
| 回答にフィードバックする・追加課題を出す・読み物へ昇格する | [design-practice スキル](.claude/skills/design-practice/SKILL.md) |
| 回答を共有する（`answers/` へ移す） | [answers/AGENTS.md](answers/AGENTS.md)、[design-practice スキル](.claude/skills/design-practice/SKILL.md) |
| 回答・読み物に挿絵を入れる | [imagegen-cli スキル](.claude/skills/imagegen-cli/SKILL.md)、置き場所は [answers/AGENTS.md](answers/AGENTS.md)「挿絵」・[reading/AGENTS.md](reading/AGENTS.md)（依頼されたとき・提案して了承されたときだけ） |
| 発表資料（pptx）を作る | [marp-deck スキル](.claude/skills/marp-deck/SKILL.md)（依頼されたときだけ） |

## workspace/（Git 外の作業場）

- `workspace/{slug}/` に1お題1フォルダ。`{slug}` は `practice/{scale}/{slug}.md` の `{slug}` と同じにする（`{scale}` は `system` か `code`）。`workspace/` は規模で分けない。そのため slug は system と code をまたいで一意にする（`just lint` で検査する）。
  - `answer.md` — 学習者の自由形式の回答。末尾の「AI フィードバック」欄に、AI が日付見出しで追記する
  - それ以外（`notes.md` など）は形式自由。調べたこと、途中の図など
- Git 管理のファイル（`reading/`・`practice/`・`answers/`・README など）から `workspace/` へリンクしない。理由: ほかの人の環境ではリンク切れになる。
- `workspace/` のファイルは依頼がない限り消さない。昇格した後も残す。

## 不変条件

残すルールはこの2つだけ。回答の型・設問への番号付き回答・status 管理は持たない。理由: 回答指針が細かいと、解くこと自体が負担になる。

- **AI は頼まれるまで模範解答を書かない。** お題にも、フィードバックにも、答えそのものを先に書かない。ヒント・問い・反例・追加課題の形で返す。理由: 自分で考える前に答えが見えると、練習にならない。
- **学習者の文面は書き換えない。** フィードバックは末尾の欄へ日付見出しで追記する（共通ベースライン 5）。理由: 考えた跡とフィードバックの履歴を残す。`answers/` へ移すときは削って整えるが、学習者が書いていない設計は足さない（例外は取り込みで依頼者が補完を許したときだけ。[answers/AGENTS.md](answers/AGENTS.md)）。

## 書いた後に更新するもの

- 読み物を足した → [reading/README.md](reading/README.md) の一覧の、該当する規模の節
- お題を足した → [practice/README.md](practice/README.md) の一覧の、該当する規模の節
- 回答を共有した → [answers/README.md](answers/README.md) の一覧の、該当する規模の節
- 作業の最後に `just lint`（共通ベースライン 7）

## ガードレール

- 依頼者以外が書いたものの扱いは共通ベースライン 3。
- `temp/` は参照専用。編集しない。
- 発表資料は依頼されたときだけ作る。

## 環境

- Windows。シェルは Git Bash か PowerShell
- Python の実行と依存管理には uv を使う（pip や venv を直接使わない）

## 共通ベースライン

concepts・design・leet・zenn の4リポジトリで同じ文面を置く。変えるときは4つを揃える（文面の正本は concepts）。このリポジトリでの具体的な場所は次の「このリポジトリでの当てはめ」に書く。

1. **入口ファイル**: `README.md`（人向け: 何があり、どう使うか）・`AGENTS.md`（エージェント向けルール。冒頭で README を指す）・`CLAUDE.md`（`@./AGENTS.md` の1行だけ）。下位フォルダに AGENTS.md を置くのは、書き方が違うフォルダだけ。理由: 人とエージェントで読むものを分け、どのエージェントからも同じルールが読めるようにする。
2. **置き場所の3分類**: トップフォルダで「Git 管理の共有物（長く残す）」「Git 外の個人の作業場」「`temp/`（Git 外。生成物・一時ファイル）」を分ける。理由: 共有物と個人の作業が混ざると、何を残すべきか分からなくなる。
3. **作成者**: Git 管理の共有物には frontmatter `authors: [...]`・`created`・`updated`（YYYY-MM-DD）を付ける。値は `git config user.name`。人ごとのフォルダは作らない。依頼者が `authors` にいない共有物を大きく書き換えるときは、先に確認する。理由: フォルダで分けると共有物が人ごとに散らばるので、誰が書いたかはファイル側に残す。
4. **昇格**: 個人の作業から共有物へは「昇格」で移す。昇格はコピーではなく書き直しで、共有物の書式に合わせる。理由: 作業中のメモは本人向けの書き方のままでは、ほかの人が読めない。
5. **AI フィードバックの書き方**: 学習者の文面・コードは書き換えない。講評は対象ファイル末尾の欄へ日付見出しで追記する（Markdown は `### YYYY-MM-DD`、コードは `# --- YYYY-MM-DD ---` のコメント行）。答えをいきなり出さず、ヒントから書く（求められたときは除く）。関連する共有ノート・解説があればリンクする。理由: 学習者が考えた跡と講評の履歴を残す。
6. **図と調査**: 図は Mermaid を基本にし、`diagram` スキルに従う。調べ物は `web-lookup` スキルを使う。仕様・数値には出典 URL と前提を添える。理由: Mermaid は差分が読め、出典があれば後から確かめ直せる。
7. **検査**: `just lint` で `tools/lint_repo.py`（PEP 723・`uv run`）を実行し、作業の最後にエラーを0にする。規約を変えたら、スクリプトも同じコミットで直す。理由: 規約と検査がずれると、どちらが正しいか分からなくなる。
8. **スキルの置き場所**: 実体は `.claude/skills/`、`.agents/skills` はそこへの相対シンボリックリンク（`../.claude/skills`）。既製スキルは `skill-tools` で入れてコミットし、`.skill-tools/` はコミットしない。理由: Claude Code 以外のエージェントも同じスキルを使えるようにし、`.skill-tools/` に入るローカルの絶対パスを共有しない。

### このリポジトリでの当てはめ

| 項目 | design での扱い |
| --- | --- |
| 2. 共有物 | `reading/`・`practice/`・`answers/`。どれも中を規模 `{scale}/`（`system/`・`code/`）で分ける |
| 2. 個人の作業場 | `workspace/`（`.gitignore`。フィードバックもここに書くので Git に入らない） |
| 2. `temp/` | 参照用の持ち込み置き場・生成物。編集しない |
| 3. 作成者 | `reading/{scale}/{slug}/README.md`（[reading/AGENTS.md](reading/AGENTS.md)）・`practice/{scale}/{slug}.md`（[practice/AGENTS.md](practice/AGENTS.md)）・`answers/{scale}/{slug}/*.md`（[answers/AGENTS.md](answers/AGENTS.md)）に `authors`・`created`・`updated` |
| 4. 昇格 | `workspace/{slug}/` → `reading/{scale}/{slug}/`（規模は元のお題と同じ。[design-practice スキル](.claude/skills/design-practice/SKILL.md)）。回答の記録は `workspace/{slug}/answer.md` → `answers/{scale}/{slug}/`（規模は元のお題と同じ）。こちらはコピーをベースに削って最終状態だけを残す（[answers/AGENTS.md](answers/AGENTS.md)） |
| 5. AI フィードバック | `workspace/{slug}/answer.md` 末尾の「AI フィードバック」欄。読み物への質問の回答は `reading/{scale}/{slug}/QA.md` |
| 6. 図と調査 | 構造は Mermaid。挿絵は既定では作らず、作るのは回答・設計の要点を思い出せる絵だけ（imagegen-cli スキルで生成。[answers/AGENTS.md](answers/AGENTS.md)「挿絵」）。置き場所は `answers/{scale}/{slug}/img/`・`reading/{scale}/{slug}/img/` で、Markdown から `![説明](img/{名前}.webp)` で載せる。`practice/` には置かない（挿絵は答えの方向を示し、ネタバレになる） |
