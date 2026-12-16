---
name: diagram
# writing-mermaid-diagrams v1.1.0 を元に改造（元の更新を取り込むときの目印）。skill-tools の管理からは外してある
# 同梱: renderer-differences.md（GitHub と VS Code の表示差）/ readability-techniques.md（見やすさ・保守しやすさ）/ scripts/check_mermaid.py（描画と形の検査）
# concepts リポジトリの diagram スキルをコピーし、concepts 固有の置き場所（knowledge/・scratch/）の記述だけを外した版。描き方を直すときは concepts 側と揃える
# 置き場所の規約の正本はこのリポジトリの AGENTS.md。このファイルには図の選び方と描き方だけを書く
description: Draws diagrams for this repository's notes — choosing between a Mermaid diagram in the Markdown body, an image, or an interactive HTML page, and writing Mermaid that renders correctly on GitHub and in VS Code preview and stays readable (no crossing edges, labeled arrows, stable node IDs). Use when a note, solution or answer needs a diagram, figure, flowchart, sequence/state/ER diagram, illustration or interactive explainer, or when fixing a Mermaid diagram that breaks or is hard to read.
---

# diagram

このリポジトリのノートに図を入れる。まず「どの形式で描くか」を決め、Mermaid なら GitHub と VS Code のプレビューで崩れず読める形に書く。

## 1. 形式を選ぶ

| 形式 | 向いているもの | 置き場所 |
| --- | --- | --- |
| Mermaid | 構造・処理の流れ・状態遷移・シーケンス・ER など、テキストで直し続けたい図 | 本文の ` ```mermaid ` フェンスに直接書く |
| 画像 | 概念のイメージ・比喩など、構造ではなく印象を伝えたいもの | このリポジトリの AGENTS.md に従う |
| HTML | 値を変えて挙動を確かめたいもの（操作して理解する図解） | このリポジトリの AGENTS.md に従う |

- 迷ったら Mermaid。差分が読め、表示先を選ばない。
- 画像・HTML の置き場所が AGENTS.md に決まっていないときは Mermaid だけを使う。作りたくなったら、置き場所をユーザーに確認してから作る。
- **画像生成は依頼があるとき、または提案してユーザーが了承したときだけ行う**（生成は課金を伴う）。
- HTML は外部ファイルに依存しない1ファイルにする。

## 2. Mermaid を書く

1. [readability-techniques.md](readability-techniques.md) の技法（向きの選び方・エッジの間引き・subgraph・ノード ID とラベルの分離・矢印のラベル・コメント）を当てはめる。
2. 表示先は GitHub と VS Code のプレビューの2つ。枯れた構文（`flowchart`・`sequenceDiagram`・`classDiagram`・`stateDiagram-v2`・`erDiagram` の基本機能）に留め、`click`・ラベル内 HTML・`%%{init}%%` のテーマ上書きに頼らない。ただしラベル内の改行 `<br>` は両方で表示されるので使ってよい。理由と崩れたときの切り分けは [renderer-differences.md](renderer-differences.md)。
3. 構文に自信がない・新しい記法を使いたいときは、記憶だけで書かず `web-lookup` スキルで調べる（ライブラリの構文は `ctx`、既知の URL `https://mermaid.js.org/intro/syntax-reference.html` の本文は `tav`）。
4. レンダリングして確かめる。文法エラーが無いことと、交差が無く文字が読めることは別。人は VS Code のプレビューで見る。エージェントは `just mermaid` で検査し、出てきた確認用シートだけを Read で見る。

   ```bash
   just mermaid reading                   # ファイルかディレクトリ（複数可）
   just mermaid reading/data/modeling/some-topic/01-design.md --all # 警告のない図もシートに入れる
   ```

   - 実体は [scripts/check_mermaid.py](scripts/check_mermaid.py)。ブロックを抜き出して mermaid-cli をまとめて1回だけ起動し、PNG を出力先（既定は OS の一時ディレクトリの `mermaid-check/`。`--out` か環境変数 `MERMAID_CHECK_DIR` で変える。エージェントはスクラッチ用の場所を渡す）に置く。
   - 中身のハッシュで結果を残すので、変えていない図は描き直さない。何度実行してもよい。
   - 終了コード 1 は文法エラー。エラーの行と Mermaid のメッセージが出る。
   - 縦横比が極端な図（本文幅に縮むと文字が潰れる横長、縦長すぎ、幅が大きすぎ）に警告を付け、警告の付いた図だけを `sheet-warn.png` にまとめる。**見るのはこのシートだけでよい**。警告が無ければ見なくてよい。
   - 警告は形の検査だけで、線の交差やラベルの重なりまでは見ない。新しく描いた図や大きく変えた図は `--all` で `sheet-all.png` を作り、一度は目で確かめる。
   - Chrome は macOS の既定の場所にあれば自動で使う。ほかの場所なら `PUPPETEER_EXECUTABLE_PATH` を設定する。`mmdc` が PATH にあればそれを、無ければ `pnpm dlx` で mermaid-cli を使う。

5. ノードが20を超える・1枚で言いたいことが2つ以上あるなら分割する（readability-techniques.md「線が交差する」）。

## 対象外

- 数値データの本格的なグラフ。Mermaid の `pie`・`xychart-beta` 程度の単純なものは範囲内。
