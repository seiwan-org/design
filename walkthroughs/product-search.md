---
type: Walkthrough
status: unanswered
kind: base
---

# 商品検索

## 動いているもの

検索バーに入れた語で商品を部分一致で探す。入力中はサジェストを出し、0 件ならタイプミスを補正して再検索する。

### 前提

- 機能要件
    - 商品名の部分一致検索(日本語・英語)、人気順で 20 件表示
    - 入力中のサジェスト(1 文字目から)
    - 0 件のときはタイプミスを許容して候補を出す
    - 全角半角・大文字小文字の違いを無視する
    - 商品の追加・変更は数秒で検索に反映する
- 非機能要件
    - 検索 p95 100ms 以内、サジェスト p95 30ms 以内
    - 検索が遅くなっても、購入の処理に影響させない
- 規模
    - 商品 500 万件、名前の平均 40 文字
    - 検索: 平均 200 QPS、ピーク 800 QPS
    - サジェスト: ピーク 3,000 QPS(キー入力ごと。下記のキャッシュ後は DB へ 300 QPS と仮定)
    - 商品の更新: 1 日 10 万件(平均 1〜2 件/秒)

### スコープ外

- 形態素解析、関連度の機械学習: pg_trgm の範囲を超えるため
- ファセット(ブランド別の件数など): 検索の負荷とは別の論点のため
- 検索エンジンへの移行手順: 主題は PostgreSQL で粘ること

### 読み方

1. [WALKTHROUGH.md](product-search.md) を読む
2. 分からないことをそのまま質問する(浮かばなければ [QUESTIONS.md](product-search.md) から選ぶ)
3. 回答は [QA.md](product-search.md) に溜まっていく

### 進捗

- 質問集: 0 / 18 問
- 自由質問: 0 件

### 関連

- 解説: pg_trgm
- 次に読む: [記事メディアの読み取り分散](media-read-replicas.md)

## 同時に動く部分

**設計: 商品検索**

### 1. 全体構成

```mermaid
flowchart LR
    Client[クライアント] --> API[検索 API]
    API -->|人気の語| Cache[(Redis<br/>結果キャッシュ)]
    API -->|キャッシュミス| PB[PgBouncer]
    PB --> RP[(検索専用レプリカ)]
    Admin[商品管理] --> DB[(主系 PostgreSQL)]
    DB -->|ストリーミング| RP
```

- 検索は専用のレプリカだけが受ける。購入処理のある主系に影響を与えない(→ Q03, Q11)
- 検索 API は語の長さで経路を変える(→ Q01, Q06)
- 人気の語は Redis に 60 秒キャッシュする(→ Q12)

### 2. 主要フロー

#### 2.1 検索(3 文字以上)

```mermaid
sequenceDiagram
    participant C as クライアント
    participant A as 検索 API
    participant R as Redis
    participant D as レプリカ

    C->>A: q=ｽﾃﾝﾚｽ
    A->>A: NFKC 正規化 + 小文字化
    A->>R: キャッシュ確認
    R-->>A: ミス
    A->>D: search_text LIKE '%ステンレス%'<br/>人気順 上位 20 件
    Note over D: GIN で候補を絞る<br/>候補は最大 2,000 件で打ち切る
    D-->>A: 20 件
    A->>R: 60 秒保存
    A-->>C: 結果
```

- API と DB で同じ正規化を行う。片方だけだと一致しない(→ Q02)
- 候補を上限付きで取り、その中で人気順に並べる。ありふれた語で全件ソートしない(→ Q07)

```sql
SELECT id, name FROM (
  SELECT id, name, popularity FROM products
  WHERE search_text LIKE '%' || $1 || '%' AND is_active
  LIMIT 2000
) c
ORDER BY popularity DESC LIMIT 20;
```

#### 2.2 1〜2 文字の入力(サジェスト)

```mermaid
sequenceDiagram
    participant C as クライアント
    participant A as 検索 API
    participant D as レプリカ

    C->>A: q=東京
    A->>D: search_terms を前方一致<br/>term LIKE '東京%'
    D-->>A: 東京限定, 東京駅 ...
    A-->>C: 候補語
```

- `'%東京%'` は pg_trgm で絞れないので、1〜2 文字は語彙テーブルの **前方一致** にする(→ Q06)
- 語彙テーブルは検索ログと商品名から夜間に作る、20 万語の小さなテーブル。`text_pattern_ops` の B-tree で引く(→ Q08)

#### 2.3 0 件のときのタイプミス補正

```mermaid
sequenceDiagram
    participant A as 検索 API
    participant D as レプリカ

    A->>D: LIKE で検索
    D-->>A: 0 件
    A->>D: $1 <% search_text<br/>(word_similarity)
    D-->>A: 上位 5 件
```

- 通常の検索の 2 段目に限ることで、重い類似度計算の回数を抑える(→ Q09)

#### 2.4 商品の更新

- 主系で商品を更新すると `search_text` は生成列として自動で再計算され、GIN に反映される
- レプリカには通常 1 秒以内に届く(→ Q04)
- GIN の更新は `fastupdate` の pending list を経由する(→ Q10)

### 3. コンポーネント

| コンポーネント | 役割 | 技術 | 関連質問 |
| --- | --- | --- | --- |
| 検索 API | 正規化、経路の選択 | ステートレス | Q01, Q02 |
| 検索専用レプリカ | 検索の負荷を受ける | ストリーミング + pg_trgm | Q03, Q11 |
| 語彙テーブル | サジェスト | 前方一致 | Q06, Q08 |
| 結果キャッシュ | 人気の語を吸収 | Redis | Q12 |
| PgBouncer | 接続の集約 | transaction モード | Q13 |

### 4. データモデル

```mermaid
erDiagram
    PRODUCTS {
        bigint id PK
        text name
        text search_text "生成列"
        bigint popularity
        boolean is_active
    }
    SEARCH_TERMS {
        text term PK
        bigint weight
    }
```

```sql
CREATE TABLE products (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name text NOT NULL,
  search_text text GENERATED ALWAYS AS (lower(normalize(name, NFKC))) STORED,
  popularity bigint NOT NULL DEFAULT 0,
  is_active boolean NOT NULL DEFAULT true
);
CREATE INDEX products_search_trgm ON products USING gin (search_text gin_trgm_ops);
```

**前提: DB の `LC_CTYPE` は日本語対応のロケール**。`C` だと日本語のトライグラムが空になり、エラーなしで検索できなくなる(→ Q05)。

見積もり(平均実行時間は実測で確認する前提の仮定):

| 項目 | 計算 | 結果 |
| --- | --- | --- |
| DB に届く検索 | ピーク 800 QPS × キャッシュミス 50% | 400 QPS |
| 検索の同時実行 | 400 QPS × 20 ms | 8 |
| サジェストの同時実行 | 300 QPS × 2 ms | 1 未満 |
| レプリカ 1 台の必要コア数 | 同時実行 10 前後 | 8〜16 コア |
| GIN のサイズ | 検証では本体の 0.36 倍(反復の多いデータ) | 実データは多様なので大きくなる。要実測 |

### 5. 設計判断の要約

| 論点 | 選んだもの | 主な理由 | 関連質問 |
| --- | --- | --- | --- |
| 検索の実装 | pg_trgm + GIN | 追加の製品なしで部分一致が速い | Q15 |
| GIN か GiST か | GIN | 読み取り中心。候補の絞り込みが速い | Q16 |
| 2 文字以下 | 語彙テーブルの前方一致 | `%語%` は trigram で絞れない | Q06 |
| 並べ替え | 候補を上限付きで取り、その中でソート | 正確さより遅延の上限を優先 | Q07 |
| 検索の負荷 | 専用レプリカへ分離 | 購入処理を守る | Q03 |
| 表記ゆれ | 生成列で正規化 | 元の表示名を残せる | Q02 |
| 発展先 | 検索エンジン | 形態素解析が要るときに移る | Q17, Q18 |

## 問い

**質問集**

質問が浮かばないときはここから選ぶ。「Q03 教えて」のように ID で聞けばよい。回答は [QA.md](product-search.md) に記録される。

### 理解確認

- [ ] Q01: 「ステンレス」と「東京」では、検索がどう違う経路を通る?
- [ ] Q02: `search_text` の生成列は何をしている? API 側でも正規化するのはなぜ?
- [ ] Q03: 検索のリクエストが主系に届かないのはなぜ?
- [ ] Q04: 商品名を変更してから検索にヒットするまでに、どこを通る?

### なぜ

- [ ] Q05: `LC_CTYPE` が `C` だとなぜ日本語が検索できない? どう確認する?
- [ ] Q06: `'%東京%'` は絞れず、`'東京%'` なら絞れるのはなぜ?
- [ ] Q07: サブクエリで 2,000 件に打ち切るのはなぜ? 何を犠牲にしている?

### エッジケース

- [ ] Q08: 語彙テーブルにない新しい語の 2 文字検索はどう見える?
- [ ] Q09: ユーザーが `%` や `_` を入力したらどうなる? 類似度のしきい値は何で決める?
- [ ] Q10: 商品の一括インポートで GIN が遅くなるのはなぜ? どう避ける?

### 障害

- [ ] Q11: 検索用レプリカが落ちたら、主系に切り替えてよい?
- [ ] Q12: Redis が落ちたとき、DB にはどれだけの負荷が来る?

### スケール

- [ ] Q13: 検索が 10 倍の 8,000 QPS になったら、どこから詰まる?
- [ ] Q14: 商品が 5,000 万件になったとき、GIN のメンテナンスはどう変わる?

### 別の設計

- [ ] Q15: 最初から検索エンジンを使う場合と比べた利点と欠点は?
- [ ] Q16: GiST の `<->` で近い順に取る設計にしないのはなぜ?

### 発展

- [ ] Q17: `pg_bigm` を入れるなら、設計のどこが変わる?
- [ ] Q18: 「財布 メンズ 革」のような複数語の検索はどう組み立てる?
