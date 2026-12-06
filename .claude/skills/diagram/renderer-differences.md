# GitHub と VS Code での表示差

> 2026-08-10 時点のスナップショット（writing-mermaid-diagrams v1.1.0 から、このリポジトリの表示先に関係する部分だけを残した）。バージョンや拡張機能の記述が疑わしいときは `web-lookup` スキル（`tav`）で現在の状態を確かめ、変わっていたらこのファイルを直す。

同じ Mermaid でも見え方が変わる原因は、ほぼ次の2つ。

## 原因1: Mermaid.js のバージョン差

表示先ごとに積んでいる Mermaid.js のバージョンが違い、新しい図種・記法は古い側で無視されたり崩れたりする。

- **VS Code**: v1.121（2026-05-20）から Mermaid の表示が組み込み機能「Mermaid Markdown Features」になった（`bierner.markdown-mermaid` 拡張が本体に統合された）。VS Code 本体のリリースに引きずられるので、Mermaid の最新機能より遅れることがある。
  - 落とし穴: v1.121 以降で `bierner.markdown-mermaid` を有効なままにすると、組み込み機能とぶつかって描画されないことがある。急に表示されなくなったら、まずこの拡張を無効にする。
  - v1.121 より古い VS Code では、この拡張が必要。
- **GitHub**: Markdown 中の `mermaid` フェンスを GitHub 側で描画する。バージョンは非公開で、GitHub の都合で更新される。

**対策**: 枯れた構文（`flowchart`/`graph`・`sequenceDiagram`・`classDiagram`・`stateDiagram-v2`・`erDiagram` の基本機能）に留める。最近追加された図種・記法は、両方で確かめるまで使えると決めない。

## 原因2: セキュリティレベルの差

Mermaid の `securityLevel` によって、クリックイベント・ラベル内の HTML タグ・`%%{init}%%` での設定上書きがどこまで効くかが変わる。

- **GitHub**: 他人が書いた内容を表示するので厳しめに動く。`click`・ラベル内 HTML・`%%{init}%%` のテーマ上書きの一部が効かない。
- **VS Code**: GitHub ほど厳しくないことがあるが、当てにしない。VS Code で動いても GitHub で動くとは限らない。

**対策**: `click`・ラベル内 HTML・凝ったテーマ上書きを使わない。見た目の調整は `classDef`/`style` に留める。

## 崩れたとき

1. バージョン差か、セキュリティレベルか、を切り分ける。新しい記法を使っていればバージョン差、`click`・HTML・`%%{init}%%` を使っていればセキュリティレベルを疑う。
2. 同じソースを [mermaid.live](https://mermaid.live)（Mermaid.js 本家の最新版）に貼り、文法として正しいかを確かめる。ここで動いても GitHub・VS Code で動く保証にはならない。
