---
type: Walkthrough
status: unanswered
kind: base
---

# マルチテナント SaaS

## 動いているもの

B2B のタスク管理 SaaS。企業(テナント)ごとにプロジェクトとタスクを持ち、データは 1 つの PostgreSQL クラスタの共有テーブルに置く。

### 前提

- 機能要件
    - テナントは他のテナントのデータを見られない、作れない
    - タスクの作成・更新・一覧、タイトルの部分一致検索
    - 運用バッチはテナントを跨いで集計できる
    - 大口テナントは専用の DB へ移せる
- 非機能要件
    - テナント分離はアプリのバグがあっても破られない
    - API p95 100ms 以内
    - 1 テナントの高負荷が他のテナントの p95 を 2 倍以上に悪化させない
- 規模
    - テナント 5,000 社、利用者 100 万人
    - API ピーク 3,000 req/秒、1 リクエストあたり平均 2.5 クエリで 7,500 QPS
    - タスク 5 億行。上位 1% のテナントが全データの 40% を持つ
    - API サーバ 40 台

### スコープ外

- 認証基盤(SSO など): テナント ID は検証済みのトークンから取れる前提
- テナント単位の暗号化キー: 別の論点のため
- 高可用構成: [payment-ledger-ha](payment-ledger-ha.md) で扱う

### 読み方

1. [WALKTHROUGH.md](saas-multi-tenant.md) を読む
2. 分からないことをそのまま質問する(浮かばなければ [QUESTIONS.md](saas-multi-tenant.md) から選ぶ)
3. 回答は [QA.md](saas-multi-tenant.md) に溜まっていく

### 進捗

- 質問集: 0 / 20 問
- 自由質問: 0 件

### 関連

- 解説: Row Level Security、負荷に耐える道具箱
- 先に読むと良い: [EC の共有 DB 権限設計](ec-shared-db-roles.md)

## 同時に動く部分

**設計: マルチテナント SaaS**

### 1. 全体構成

```mermaid
flowchart LR
    C[クライアント] --> API[API サーバ<br/>40 台]
    API -->|テナント単位の<br/>レート制限| Redis[(Redis)]
    API --> PB[PgBouncer<br/>transaction モード]
    PB --> DB[(共有クラスタ<br/>RLS)]
    API -.->|大口のみ| PB2[PgBouncer]
    PB2 -.-> Ded[(専用クラスタ)]
    Batch[運用バッチ] -->|svc_admin| DB
    API --> Dir[(テナント台帳<br/>接続先を保持)]
```

- 全テナントが同じテーブルを共有し、**RLS で行を分離**する(→ Q01, Q05)
- 接続はテナントを問わず 1 つのロールに集約する(→ Q02, Q06)
- テナントの接続先は台帳で引くので、大口だけ専用クラスタに移せる(→ Q19)

### 2. 主要フロー

#### 2.1 通常のリクエスト

```mermaid
sequenceDiagram
    participant C as クライアント
    participant A as API
    participant P as PgBouncer
    participant D as PostgreSQL

    C->>A: GET /tasks(JWT)
    A->>A: JWT 検証、tenant_id=7
    A->>P: BEGIN
    A->>D: set_config('app.tenant_id', '7', true)
    A->>D: SELECT * FROM tasks
    Note over D: ポリシーにより<br/>tenant_id = 7 の行のみ
    D-->>A: 結果
    A->>P: COMMIT
    Note over P: 接続をプールに返す<br/>app.tenant_id は空に戻る
    A-->>C: 200
```

- テナントの設定はライブラリの 1 か所に集約し、アプリのコードが直接 SQL を書かない(→ Q03)
- `SET` ではなく `set_config(..., true)`。トランザクションで値が消えるので別のテナントに漏れない(→ Q06, Q09)
- 読み取りも必ずトランザクションで囲む。RLS の設定と SELECT が別接続に行かないようにするため(→ Q06)

#### 2.2 タイトル検索

```mermaid
sequenceDiagram
    participant A as API
    participant F as search_tasks 関数
    participant D as tasks

    A->>F: SELECT * FROM search_tasks('見積')
    Note over F: SECURITY DEFINER<br/>所有者は BYPASSRLS
    F->>D: tenant_id = 現在値<br/>AND title LIKE '%見積%'
    D-->>F: GIN で絞った結果
    F-->>A: 最大 50 件
```

- LIKE は `LEAKPROOF` でないため、RLS 配下では GIN を使えない(→ Q04, Q10)
- 検証では 40 万行のテナントで 102 ms → 2 ms。**関数に閉じ込めて RLS の外で実行**する(→ Q10)
- `tenant_id` と `title` を 1 本の複合 GIN にする(`btree_gin`)
- 関数の中のテナント条件はレビュー対象で、テストで分離を確認する(→ Q11)

#### 2.3 テナントを跨ぐバッチ

```mermaid
sequenceDiagram
    participant B as 運用バッチ
    participant D as PostgreSQL

    B->>D: svc_admin で接続(BYPASSRLS)
    B->>D: 請求の集計(全テナント)
    Note over B,D: 接続元を制限し、<br/>対象テーブルも最小限に絞る
```

- 通常のテナント別ジョブは `svc_app` のまま、1 テナントずつ `set_config` して処理する(→ Q12)

### 3. コンポーネント

| コンポーネント | 役割 | 技術 | 関連質問 |
| --- | --- | --- | --- |
| API | テナントの確定と設定 | JWT、共通 DB ライブラリ | Q03 |
| PgBouncer | 接続の集約 | transaction モード | Q02, Q15 |
| 共有クラスタ | 大多数のテナント | PostgreSQL + RLS | Q01 |
| 専用クラスタ | 大口テナント | 同じスキーマ | Q19 |
| テナント台帳 | テナントごとの接続先 | 小さな DB + キャッシュ | Q14 |
| レート制限 | ノイジーネイバーの入口対策 | Redis | Q07 |

### 4. データモデルとロール

```mermaid
erDiagram
    TENANTS ||--o{ PROJECTS : has
    PROJECTS ||--o{ TASKS : has
    TENANTS {
        bigint id PK
        text plan
    }
    PROJECTS {
        bigint tenant_id PK
        bigint id PK
        text name
    }
    TASKS {
        bigint tenant_id PK
        bigint id PK
        bigint project_id
        text title
        text status
    }
```

```sql
CREATE TABLE app.tasks (
  tenant_id bigint NOT NULL,
  id bigint GENERATED ALWAYS AS IDENTITY,
  project_id bigint NOT NULL,
  title text NOT NULL,
  status text NOT NULL,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES app.projects (tenant_id, id)
) PARTITION BY HASH (tenant_id);

ALTER TABLE app.tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.tasks FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON app.tasks
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint);
```

- 全テーブルの主キーの先頭を `tenant_id` にする。RLS の条件がそのままインデックスに乗る(→ Q08, Q13)
- 外部キーにも `tenant_id` を含め、テナントを跨いだ参照を構造的に防ぐ(→ Q08)
- `HASH` で 32 分割し、VACUUM とインデックスの単位を小さくする(→ Q13)
- 子パーティションには権限を与えない。直接参照すると RLS が効かないため(→ Q09)

| ロール | 属性 | 用途 |
| --- | --- | --- |
| `app_owner` | NOLOGIN | 全オブジェクトの所有 |
| `svc_app` | LOGIN | API。所有者でも BYPASSRLS でもない |
| `svc_admin` | LOGIN、BYPASSRLS | 運用バッチ、バックアップ |
| `search_definer` | NOLOGIN、BYPASSRLS | 検索関数の所有 |

見積もり:

| 項目 | 計算 | 結果 |
| --- | --- | --- |
| 同時実行 | 7,500 QPS × 2 ms | 15 |
| サーバ側の接続 | 同時実行の 3 倍弱の余裕 | 40 本 |
| クライアント側の接続 | 40 台 × 25 本 | 1,000 本(PgBouncer が受ける) |

### 5. ノイジーネイバー対策

| 層 | 対策 | 防げるもの | 関連質問 |
| --- | --- | --- | --- |
| 入口 | テナント単位のレート制限 | リクエストの洪水 | Q07 |
| 同時実行 | テナントあたりの同時トランザクション上限(API 内のセマフォ) | 接続プールの占有 | Q15 |
| クエリ | `statement_timeout` 3 秒 | 重いクエリ | Q16 |
| 一覧 | 常にキーセットページング | 深い OFFSET | Q16 |
| 構造 | 専用クラスタへ移動 | それでも収まらない大口 | Q19 |

### 6. 設計判断の要約

| 論点 | 選んだもの | 主な理由 | 関連質問 |
| --- | --- | --- | --- |
| 分離方式 | 共有テーブル + RLS | 5,000 社にスキーマ・DB は重い | Q05, Q18 |
| テナントの受け渡し | `set_config(..., true)` | プールで使い回しても漏れない | Q06 |
| 検索 | SECURITY DEFINER 関数 | LIKE に GIN を使わせる | Q10 |
| 主キー | `(tenant_id, id)` | テナントのデータが局所化する | Q08 |
| 大口対策 | 段階的な隔離 | 全員のコストを増やさない | Q19 |
| 分離の検証 | テナント跨ぎの自動テスト | RLS の設定漏れを CI で検知 | Q11 |

## 問い

**質問集**

質問が浮かばないときはここから選ぶ。「Q03 教えて」のように ID で聞けばよい。回答は [QA.md](saas-multi-tenant.md) に記録される。

### 理解確認

- [ ] Q01: `SELECT * FROM tasks` は、ポリシーによってどんなクエリとして実行される?
- [ ] Q02: API の 1,000 接続が、DB の 40 接続にどう集約される?
- [ ] Q03: テナントの設定を共通ライブラリに集約するのはなぜ? 開発者が書き忘れるとどうなる?
- [ ] Q04: 「leakproof」とは何? なぜ RLS と関係する?

### なぜ

- [ ] Q05: アプリで `WHERE tenant_id = ?` を付けるだけではだめな理由は?
- [ ] Q06: `SET` ではなく `set_config(..., true)` を使うのはなぜ? なぜ読み取りも BEGIN で囲む?
- [ ] Q07: DB の中だけでなく、API の入口でテナント単位に制限するのはなぜ?
- [ ] Q08: 主キーと外部キーの先頭を `tenant_id` にするのはなぜ?

### エッジケース

- [ ] Q09: `FORCE ROW LEVEL SECURITY` がないと何が起きる? 子パーティションを直接読むと?
- [ ] Q10: `search_tasks` を使わず普通に LIKE を書くと、どのテナントで問題が出る?
- [ ] Q11: `search_tasks` の `tenant_id` 条件を消してしまうバグは、どうやって検知する?
- [ ] Q12: 全テナントにデータ修正を適用するマイグレーションは、どのロールで実行する?

### 障害

- [ ] Q13: 全テナントが同じクラスタにいると、1 テナントが引き起こす VACUUM の遅れはどこまで波及する?
- [ ] Q14: テナント台帳が落ちると、全 API が止まる? どう緩和する?
- [ ] Q15: 大口テナントが長いトランザクションで接続プールを占有したら、他のテナントはどう見える?

### スケール

- [ ] Q16: 上位 1% のテナントが 10 倍に成長したら、どこから詰まる?
- [ ] Q17: テナントが 5 万社に増えたら、RLS とパーティションの設計は持つ?

### 別の設計

- [ ] Q18: テナントごとのスキーマや DB と比べて、バックアップ・復元はどう違う?

### 発展

- [ ] Q19: テナントを無停止で専用クラスタへ移す手順は?(論理レプリケーションの行フィルタは使える?)
- [ ] Q20: テナント単位の復元(誤削除の救出)を提供するなら、何を変える?
