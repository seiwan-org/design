---
name: design-practice
# 規約の正本: AGENTS.md「不変条件」と「共通ベースライン」4・5、answers/AGENTS.md。このファイルには練習の進め方とフィードバック・追加課題の観点だけを書く
description: Runs a design practice (system or code scale) loop in this repository — picks or drafts a prompt in practice/{domain}/{unit}/{slug}.md (registering it in the root curriculum.yaml, or practice/inbox/ when only design is open), reads the learner's free-form answer in workspace/{slug}/answer.md, appends dated feedback (strengths, gaps, risks) plus one or two follow-up challenges (requirement change, failure, 10x scale, another cloud, a major dependency upgrade), shares a cleaned-up final answer to answers/{domain}/{unit}/{slug}/, and promotes a finished design to reading/{domain}/{unit}/{slug}/. Use when asked to "お題を出して", "見て", "フィードバックして", "レビューして", "追加課題", "共有して", "回答を残して", "読み物にして", "昇格して", or to start practicing a design topic.
---

# design-practice

練習は「お題を選ぶ → 自由に書く → AI がフィードバックと追加課題を出す → また書く」の繰り返し。回答とフィードバックは `workspace/`（Git 外）に置く。共有・記録したい回答は整えて `answers/` へ、残す価値のある完成形は `reading/` へ昇格する。

お題・回答・読み物は `{分野}/{単元}/{slug}` の3段で置く（[AGENTS.md](../../../AGENTS.md)「階層（分野 > 単元 > トピック）と正本」）。分野・単元・規模（`system` か `code`）は正本（親リポジトリ engineer-learn の `learning/curriculum.yaml`。design の [curriculum.yaml](../../../curriculum.yaml) はその生成コピー）で決まる。`workspace/{slug}/` は分けない。slug から位置を知るときは `curriculum.yaml` か `practice/*/*/{slug}.md` を探す。共有（`answers/`）・昇格（`reading/`）は、お題と同じ `{分野}/{単元}` の下に置く。

## 起動時の情報

- 今日: !`date +%Y-%m-%d`

## 1. お題を選ぶ・作る

- 既存のお題は [practice/README.md](../../../practice/README.md)。学習者が選ぶ。
- 新しいお題を頼まれたら、まず規模（`system` か `code`）と、置く分野・単元（`curriculum.yaml` から選ぶ）を決め、[practice/AGENTS.md](../../../practice/AGENTS.md) に従って書く。slug は design 全体で重ならないようにする。
  - ルート（engineer-learn）を開いているとき: 正本 `learning/curriculum.yaml` の単元に1行足す（`slug`・`title`・`summary`・`materials: [practice]`・`scale`、あれば `focus`・`requires`）→ ルートで `just sync` → `practice/{分野}/{単元}/{slug}.md` を書く → design で `just index`。
  - design だけを開いているとき: `practice/inbox/{slug}.md` に書き、「ルートで正本への登録が要る（分野・単元の案）」と学習者に伝える。
- `workspace/{slug}/answer.md` が無ければ作る。中身は次の雛形だけにする（回答の型は作らない）。

  ```markdown
  # {お題名}

  お題: practice/{分野}/{単元}/{slug}.md

  （ここに自由に書く。箇条書き・図・途中まででもよい）

  ## AI フィードバック
  ```

## 2. 回答にフィードバックする

1. `practice/*/*/{slug}.md`（お題。未登録なら `practice/inbox/{slug}.md`）と `workspace/{slug}/answer.md` を読む。「AI フィードバック」欄の前回分も読み、同じ指摘を繰り返さない。前回の追加課題に学習者が応えていれば、そこから始める。
2. 「AI フィードバック」欄の末尾に `### {今日}` の見出しで追記する（同じ日の2回目は `### {今日}（{何への}）`）。学習者の文面は書き換えない。
3. 書く内容は次の4つ。短く、箇条書きで。
   - **良い点** — 判断の理由まで書けている所。1〜3個
   - **抜け・リスク** — 要件や規模に照らして足りない所。**答えではなく問いの形**で書く（例: 「キューが10分止まったら、注文はどこに残っている?」）
   - **追加課題** — 1〜2個（下の観点から選ぶ）
   - **関連** — 関係する読み物（`reading/{分野}/{単元}/{slug}/`）や concepts の `knowledge/` のトピック名
4. 学習者が「答えを見たい」「模範解答を」と言ったときだけ、具体的な設計を示す。

### 追加課題の観点

回答で固まった前提を1つだけ揺さぶる。一度に複数を変えない。`system` のお題は上の表、`code` のお題は下の表から選ぶことが多い。

| 観点 | 例 |
| --- | --- |
| 規模 | 書き込みが10倍・特定の1件にアクセスが集中する |
| 障害 | DB のプライマリが落ちる・キューが詰まる・リージョンが落ちる |
| 要件変更 | 順序保証が必要になる・削除の即時反映・監査ログが要る |
| 整合性 | 二重送信・遅れて届く古いデータ・二重書き込みの隙間 |
| コスト | 予算が半分・アイドル時間が長い |
| 実装先 | 別のクラウド（AWS / Azure / GCP）・マネージドを使えない |
| 運用 | デプロイ中の接続・スキーマ変更・データ移行 |

`code` のお題向け:

| 観点 | 例 |
| --- | --- |
| 規模 | 件数が100倍・画面や機能が倍に増える |
| 同時操作 | 同じデータを別タブ・別の人が同時に変える・応答が順番どおりに返らない |
| 依存 | 依存ライブラリのメジャー更新・ライブラリをやめて自前にする |
| 実行場所 | SSR / CSR の変更・サーバーとクライアントの境目を動かす |
| 要件変更 | 状態を URL に残す・オフラインで使う・取り消し（undo）が要る |

## 3. 回答を共有する

学習者が「共有して」「回答を残して」と頼んだら、[answers/AGENTS.md](../../../answers/AGENTS.md) に従って `answers/{分野}/{単元}/{slug}/{今日}-{名前}.md` を作る（`{分野}/{単元}` はお題と同じ。お題が `practice/inbox/` にあるときは、先にルートで正本へ登録する）。`{名前}` は回答の中身から付け、学習者に確認する。frontmatter の `summary` に一覧に出す一言を書く。

1. `workspace/{slug}/answer.md` を読む。
2. 回答部分をコピーし、**最終状態だけを残す**。捨てた案・迷走・書きかけ・重複を削り、後から変えた所は変えた後の形にする。削る・並べ替える・見出しを付ける・短く言い換えるまでにとどめ、学習者が書いていない設計は足さない。
3. 「AI フィードバック」欄を「振り返り」に要約する（良かった判断・残った問い・次に試すなら）。日付ごとのやり取りは持ち込まず、問いの形のまま書く。
4. `just index` で [answers/README.md](../../../answers/README.md) の一覧を作り直し、`just lint` を通す。
5. `workspace/{slug}/` は消さない。

## 4. 読み物へ昇格する

区切りがついて残す価値がある（判断に理由があり、ほかの人が読んで学べる）と思ったら昇格を提案する。昇格するかは学習者が決める。

1. [reading/AGENTS.md](../../../reading/AGENTS.md) に従い `reading/{分野}/{単元}/{slug}/` を作る（`{分野}/{単元}` はお題と同じ）。正本の同じトピックの `materials` に `reading` を足して `just sync` する（ルートを開いていないときは `reading/inbox/{slug}/` に置き、登録が要ると伝える）。`README.md` の `authors` は回答を書いた人（`git config user.name`）。
2. **書き直す。** 回答とフィードバックの往復から、最後に決まった設計だけを `01-design.md` にまとめる。途中の迷い・フィードバックのやり取りは持ち込まない。大きな判断は `decisions/NN-*.md` に分ける。
3. `just index` で [reading/README.md](../../../reading/README.md) の一覧を作り直し、`just lint` を通す。
4. `workspace/{slug}/` は消さない。
