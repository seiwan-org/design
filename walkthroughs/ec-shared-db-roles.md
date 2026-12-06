---
type: Walkthrough
status: unanswered
kind: base
---

# EC の共有 DB 権限設計

## 動いているもの

モノリスから分割を始めた EC サイト。DB はまだ 1 つで、サービスごとにスキーマとロールを分け、境界を DB 側で守る。

### 前提

- 機能要件
    - 注文サービスは注文を読み書きし、カタログの商品を読む
    - カタログサービスは商品を読み書きする。注文は読めない
    - 分析担当はメールアドレスなどの個人情報を見ずに集計できる
    - 運用担当は緊急時にだけ書き込める
    - スキーマ変更は CI からのみ行う
- 非機能要件
    - 1 サービスの暴走が他のサービスの接続を奪わない
    - 誰が接続したかを後から追える
    - 認証情報は無停止で入れ替えられる
- 規模
    - サービス 2 つ、各 10 インスタンス。各 10 接続で計 200 接続(PgBouncer で 40 本に集約)
    - 分析担当 20 名、運用担当 5 名
    - 全体で 500 QPS

### スコープ外

- 行単位の権限: 1 社で使うシステムのため。行単位は [saas-multi-tenant](saas-multi-tenant.md) で扱う
- DB をサービスごとに分割する移行手順: 権限設計が主題のため
- 高可用構成: [payment-ledger-ha](payment-ledger-ha.md) で扱う

### 読み方

1. [WALKTHROUGH.md](ec-shared-db-roles.md) を読む
2. 分からないことをそのまま質問する(浮かばなければ [QUESTIONS.md](ec-shared-db-roles.md) から選ぶ)
3. 回答は [QA.md](ec-shared-db-roles.md) に溜まっていく

### 進捗

- 質問集: 0 / 18 問
- 自由質問: 0 件

### 関連

- 解説: PostgreSQL のロールと権限
- 次に読む: [マルチテナント SaaS](saas-multi-tenant.md)

## 同時に動く部分

**設計: EC の共有 DB 権限設計**

### 1. 全体構成

```mermaid
flowchart LR
    O[注文サービス] --> PB[PgBouncer]
    C[カタログサービス] --> PB
    PB --> DB[(PostgreSQL)]
    CI[CI パイプライン] -->|migrator| DB
    AN[分析担当] -->|個人ロール| RP[(読み取りレプリカ)]
    OPS[運用担当] -->|時限付きの昇格| DB
    DB --> RP
```

- サービスごとに **スキーマ** と **ログインロール** を分ける(→ Q01, Q05)
- オブジェクトを所有するのは接続できないロールだけ。サービスは DDL を実行できない(→ Q02, Q06)
- 他のサービスのデータは、スキーマ直下のテーブルではなく **公開ビュー** だけを読む(→ Q07)
- 分析担当はレプリカに接続し、主系の負荷から切り離す(→ Q14)

### 2. 主要フロー

#### 2.1 マイグレーション

```mermaid
sequenceDiagram
    participant CI as CI
    participant M as migrator
    participant O as shop_owner
    participant S as 各サービス

    CI->>M: 接続(CI のシークレット)
    M->>O: SET ROLE shop_owner
    O->>O: CREATE TABLE orders.refunds
    Note over O,S: 既定権限により<br/>orders_rw に自動で GRANT
    S->>O: 新しいテーブルを利用
```

- `migrator` は普段 `shop_owner` の権限を持たず、`SET ROLE` したときだけ使える(→ Q03)
- テーブルは必ず `shop_owner` が作る。`migrator` が作ると既定権限が効かない(→ Q09)
- `lock_timeout` を短くして、取れなければ再試行する(→ Q11)

#### 2.2 サービスのクエリ

```mermaid
sequenceDiagram
    participant A as 注文サービス
    participant P as PgBouncer
    participant D as PostgreSQL

    A->>P: svc_orders で接続
    Note over P: svc_orders 用のプールは上限 20
    P->>D: INSERT orders.orders
    D-->>A: OK
    A->>P: SELECT catalog_api.products
    D-->>A: 公開列のみ
    A->>P: DELETE orders.orders
    D-->>A: permission denied
```

- PgBouncer のプールはロールごとに分かれるので、これがサービス別の上限になる(→ Q12)
- 3 秒を超えるクエリは `statement_timeout` で切られる(→ Q10)
- 注文の削除は権限がない。キャンセルは関数経由で行う(→ Q08)

#### 2.3 緊急時の書き込み(break-glass)

```mermaid
sequenceDiagram
    participant E as 運用担当
    participant T as アクセス申請ツール
    participant D as PostgreSQL

    E->>T: 申請(理由、対象)
    T->>T: 別の担当者が承認
    T->>D: 個人ロールに ops_write を GRANT<br/>(1 時間後に REVOKE)
    E->>D: 個人ロールで接続し修正
    D->>D: 接続と DDL をログへ
    T->>D: REVOKE
```

- 共有の管理者アカウントは使わない。誰が操作したかがログに残る(→ Q04, Q13)

### 3. コンポーネント

| コンポーネント | 役割 | 技術 | 関連質問 |
| --- | --- | --- | --- |
| サービス別スキーマ | 名前空間と権限の単位 | `orders` / `catalog` | Q01, Q05 |
| 公開スキーマ | 他サービス向けの読み取り口 | `catalog_api`(ビュー) | Q07 |
| 所有ロール | 全オブジェクトを所有。ログイン不可 | `shop_owner` | Q02, Q06 |
| 接続プール | 接続の集約、サービス別の上限 | PgBouncer(transaction) | Q12 |
| レプリカ | 分析担当の接続先 | ストリーミングレプリケーション | Q14 |

### 4. 権限の設計

```mermaid
flowchart TB
    Owner["shop_owner<br/>NOLOGIN"]
    Mig["migrator<br/>LOGIN"] -->|SET ROLE のみ| Owner
    ORW["orders_rw"] --> SO["svc_orders<br/>LOGIN"]
    CRW["catalog_rw"] --> SC["svc_catalog<br/>LOGIN"]
    ANA["analyst_ro"] --> A1["alice<br/>LOGIN"]
    MON["pg_monitor"] --> M1["svc_monitor<br/>LOGIN"]
```

| | `orders` | `catalog` | `catalog_api` | `analytics` |
| --- | --- | --- | --- | --- |
| `svc_orders` | SELECT / INSERT / UPDATE | なし | SELECT | なし |
| `svc_catalog` | なし | SELECT / INSERT / UPDATE / DELETE | なし | なし |
| `analyst_ro` | なし | なし | なし | SELECT(個人情報を除くビュー) |
| `shop_owner` | 所有 | 所有 | 所有 | 所有 |

ロールごとのガードレール:

```sql
ALTER ROLE svc_orders CONNECTION LIMIT 25;
ALTER ROLE svc_orders SET statement_timeout = '3s';
ALTER ROLE svc_orders SET idle_in_transaction_session_timeout = '10s';
ALTER ROLE alice SET default_transaction_read_only = on;
```

`ALTER ROLE ... SET` はログインしたロール自身の設定だけが効く。グループの `analyst_ro` に設定しても継承されないので、個人ロールごとに設定する(→ Q15)。

既定権限:

```sql
ALTER DEFAULT PRIVILEGES FOR ROLE shop_owner IN SCHEMA orders
  GRANT SELECT, INSERT, UPDATE ON TABLES TO orders_rw;
ALTER DEFAULT PRIVILEGES FOR ROLE shop_owner IN SCHEMA orders
  GRANT USAGE ON SEQUENCES TO orders_rw;
```

### 5. 設計判断の要約

| 論点 | 選んだもの | 主な理由 | 関連質問 |
| --- | --- | --- | --- |
| DB の分け方 | 1 DB + スキーマ分割 | 分割途中でも JOIN とトランザクションが使える | Q05, Q16 |
| 所有者 | NOLOGIN の専用ロール | サービスに DDL を渡さない | Q02, Q06 |
| 他サービスの参照 | 公開ビューのみ | 内部のテーブル変更で利用側を壊さない | Q07, Q17 |
| 個人情報 | ビューで除外 | 元テーブルの権限を渡さずに済む | Q08 |
| 認証情報の入れ替え | 接続ロールを 2 本 | 無停止で切り替えられる | Q13, Q18 |
| 人の書き込み | 申請制の時限 GRANT | 恒常的な強い権限を持たせない | Q04 |

## 問い

**質問集**

質問が浮かばないときはここから選ぶ。「Q03 教えて」のように ID で聞けばよい。回答は [QA.md](ec-shared-db-roles.md) に記録される。

### 理解確認

- [ ] Q01: `svc_orders` が `orders.orders` を読むまでに、どの権限を順に通る?
- [ ] Q02: `shop_owner` がログインできないなら、誰がテーブルを作る?
- [ ] Q03: `migrator` に `INHERIT FALSE, SET TRUE` を付けると何が変わる?
- [ ] Q04: 緊急対応で運用担当が書き込むとき、どの情報がどこに残る?

### なぜ

- [ ] Q05: サービスごとにデータベースではなくスキーマで分けたのはなぜ?
- [ ] Q06: サービスのロールにテーブルを所有させないのはなぜ?
- [ ] Q07: `catalog.products` を直接読ませず、`catalog_api` のビューを挟むのはなぜ?
- [ ] Q08: 列権限ではなくビューで個人情報を隠したのはなぜ? 注文の削除を関数経由にする利点は?

### エッジケース

- [ ] Q09: `migrator` が `SET ROLE` を忘れてテーブルを作ると何が起きる? どう検知する?
- [ ] Q10: `statement_timeout = 3s` を、長いバッチ処理はどう回避する?
- [ ] Q11: `ALTER TABLE` のロック待ちが他のクエリを止めるのはなぜ? `lock_timeout` はどう効く?

### 障害

- [ ] Q12: `svc_catalog` の接続リークが起きたとき、注文サービスはどこまで守られる? 守られないものは?
- [ ] Q13: サービスのパスワードが漏れたら、どの順で対応する?
- [ ] Q14: 分析用レプリカが落ちたとき、分析担当を主系へ逃がしてよい?

### スケール

- [ ] Q15: 分析担当が 200 人に増えたら、ロールの管理はどう変える?
- [ ] Q16: サービスが 20 に増えたとき、1 DB のまま耐えられなくなるのはどこ?

### 別の設計

- [ ] Q17: DB のビューではなく API でカタログを取得する場合と比べた利点と欠点は?

### 発展

- [ ] Q18: 静的なパスワードをやめて短命の認証情報にするなら、どこが変わる?
