# 04. pg_trgm — トライグラムによるあいまい検索

`LIKE '%語%'` は通常の B-tree が使えず全件走査になる。pg_trgm は文字列を **連続する 3 文字の集合** に分解して GIN / GiST でインデックス化し、部分一致とタイプミスの検索を速くする拡張。

標準の拡張(contrib)で、`CREATE` 権限があれば非スーパーユーザーでも導入できる。

## 1. 仕組み

```mermaid
flowchart LR
  T["'cat'"] --> S["前に空白 2 つ、後に 1 つ"]
  S --> G["'  c', ' ca', 'cat', 'at '"]
  G --> I[("GIN インデックス<br/>トライグラム → 行の一覧")]
  Q["検索語"] --> G2["検索語を分解"]
  G2 --> I
  I --> C["候補行"]
  C --> R["元の文字列で再確認<br/>(Recheck)"]
```

| 演算子 | 意味 | 用途 |
| --- | --- | --- |
| `LIKE` / `ILIKE` / `~` | パターン一致 | 部分一致 |
| `a % b` | 類似度がしきい値(既定 0.3)を超える | 文字列全体のタイプミス |
| `a <% b` | a が b の一部に似ている(既定 0.6) | 長い文章の中の語 |
| `a <-> b` | 距離(1 − 類似度) | 近い順の並べ替え |

```sql
CREATE EXTENSION pg_trgm;
CREATE INDEX products_name_trgm ON products USING gin (name gin_trgm_ops);

SELECT * FROM products WHERE name ILIKE '%mug 1999%';
```

## 2. GIN と GiST

| 観点 | GIN | GiST |
| --- | --- | --- |
| 検索速度 | 速い | 遅め |
| 更新コスト | 重い(1 行で多数のエントリ) | 軽め |
| サイズ | 大きめ | `siglen` で調整 |
| `ORDER BY a <-> b LIMIT n` | **できない** | できる |

まず GIN を選ぶ。近い順の上位 N 件が中心なら GiST。

GIN の更新は `fastupdate` で **pending list** に溜めてからまとめて反映する。既定の上限は `gin_pending_list_limit` = 4MB。溜まっている間は検索が pending list も舐めるので、書き込みが多いと検索の遅延が揺れる。

## 3. 日本語で使うときの注意

ここが最大の落とし穴。**すべて PostgreSQL 18.6 で検証した結果**。

### lc_ctype が C だと日本語が全部消える

pg_trgm は「単語文字」だけをトライグラムにする。DB の `lc_ctype` が `C` だと、日本語は単語文字と判定されない。

| DB の設定 | `show_trgm('東京都')` | `similarity('マグカップ', 'マグカップ 大')` |
| --- | --- | --- |
| `lc_ctype = C`(ICU や builtin で `datlocale` が日本語対応でも同じ) | `{}`(空) | 0 |
| `lc_ctype = ja-JP` | 4 要素 | 0.75 |

- プロバイダを ICU にしても、**`datctype` が `C` なら空**になった
- 空でもエラーにならず、ただ何もヒットしない・全件走査になる。**導入時に必ず `SELECT show_trgm('東京都')` を実行する**
- 本番の Linux では `ja_JP.UTF-8` などのロケールを `LC_CTYPE` に指定して確認する(`C.UTF-8` の挙動は今回未検証)
- `lc_ctype` はデータベース作成時に決まる。あとから変えるには作り直しが要る

### 2 文字以下の LIKE はインデックスが効かない

日本語は 2 文字の語が多い(「東京」「財布」)。`'%東京%'` のように両端がワイルドカードだと語の境界の空白を補えないので、**3 文字未満からは検索キーが作れない**。一方、`'東京%'` のような前方一致は語頭の空白を補えるので、2 文字でも絞れる。

40 万行のデータでの検証:

| 検索語 | 計画 | 結果 |
| --- | --- | --- |
| `'%タンブラ%'`(4 文字、`LIMIT 20`) | GIN で 300 行に絞る | 0.2 ms |
| `'%東京%'`(2 文字、seqscan 無効で強制) | GIN が **全 40 万行を返し**、Recheck で 30 万行を捨てる | インデックスの意味がない |
| `'チタ%'`(前方一致 2 文字) | GIN で該当の 300 行だけに絞れる | 約 3 ms |

対策の候補:

| 方法 | 内容 |
| --- | --- |
| 検索語の下限を 3 文字にする | 最も単純。ただし日本語の体験は悪い |
| 1〜2 文字は前方一致に限定 | 候補語の表を `'東京%'` で引く。サジェスト向き |
| `pg_bigm` | 2 文字単位の外部拡張。日本語の 2 文字検索に強い。対応バージョンと利用環境を要確認 |
| PGroonga | 全言語の全文検索を PostgreSQL に足す外部拡張 |
| 検索エンジン | 形態素解析が要るならこちら |

### 表記ゆれは吸収しない

pg_trgm は文字列をそのまま比べる。全角半角やカタカナとひらがなは別の文字になる。正規化した列を別に持つ。

```sql
ALTER TABLE products ADD COLUMN search_text text
  GENERATED ALWAYS AS (lower(normalize(name, NFKC))) STORED;
CREATE INDEX ON products USING gin (search_text gin_trgm_ops);
```

- 検証: `'ﾏｸﾞｶｯﾌﾟ ＡＢＣ'` → `'マグカップ abc'` に正規化された
- `normalize` は UTF-8 の DB でのみ使える
- ひらがな → カタカナは標準関数にない。`translate()` で対応表を渡す

## 4. 負荷の観点

- **ありふれた語は重い**: 検索語が何十万行にヒットすると、Bitmap Heap Scan がその全行を読む。`LIMIT` は上位 N 件を早く返すとは限らない(`ORDER BY` があると全候補を評価する)
- **ソートと組み合わせにくい**: 人気順や新着順は別の列なので、GIN だけでは解決しない。絞り込んでからアプリ側の上限を掛ける
- **類似度は再計算が要る**: `similarity()` はヒット行ごとに計算する。候補が多いと線形に重くなる
- **`statement_timeout` を短く**: 検索ロールには必ず設定する
- **RLS と併用できない**: LIKE は leakproof でないので、RLS 配下では GIN が使われない(→ [03-row-level-security.md](03-row-level-security.md))

## 5. 類似技術との比較

| 技術 | 得意 | 苦手 |
| --- | --- | --- |
| pg_trgm | 部分一致、タイプミス、低い導入コスト | 2 文字検索、関連度ランキング |
| PostgreSQL 全文検索(`tsvector`) | 単語単位の検索、ランキング | 日本語は標準で分かち書きできない |
| pg_bigm | 日本語の部分一致 | タイプミス耐性はやや弱い |
| 検索エンジン(Elasticsearch など) | 形態素解析、ファセット、スコア | 運用コスト、DB との同期 |

## 出典

- [pg_trgm](https://www.postgresql.org/docs/current/pgtrgm.html)
- [GIN Tips and Tricks](https://www.postgresql.org/docs/current/gin.html)
- [Pattern Matching / normalize](https://www.postgresql.org/docs/current/functions-string.html)

## 関連

- 設計サンプル: [商品検索](../../../walkthroughs/product-search.md)
