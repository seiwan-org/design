---
type: Walkthrough
status: unanswered
kind: base
---

# 決済台帳の高可用構成

## 動いているもの

ウォレットサービスの残高と取引の台帳。お金を扱うので、可用性より「確定した取引を失わないこと」を優先する。

### 前提

- 機能要件
    - 利用者間の送金(複式簿記で 2 行以上を記録)
    - 残高はマイナスにならない
    - 同じ送金を 2 回実行しない
    - 確定済みの取引は書き換えない
- 非機能要件
    - RPO(失ってよいデータ量)0: 1 つのゾーン全体の障害で、確定した取引を失わない
    - RTO(復旧までの時間)60 秒以内
    - 誤操作から 30 日前までの任意の時点に戻せる
    - 別リージョンの災害時は RPO 数秒を許容
- 規模
    - 平均 500 TPS、ピーク 2,000 TPS
    - 台帳 1 日 8,600 万行(平均 500 TPS × 2 行)、1 年で約 300 億行
    - ゾーン間の往復 1〜2 ms、リージョン間 30 ms と仮定

### スコープ外

- 残高の分割(シャーディング): 1 クラスタに収まる規模を前提
- 外部の決済網との連携: DB の高可用性が主題のため
- 不正検知、与信: 別のシステムで行う

### 読み方

1. [WALKTHROUGH.md](payment-ledger-ha.md) を読む
2. 分からないことをそのまま質問する(浮かばなければ [QUESTIONS.md](payment-ledger-ha.md) から選ぶ)
3. 回答は [QA.md](payment-ledger-ha.md) に溜まっていく

### 進捗

- 質問集: 0 / 20 問
- 自由質問: 0 件

### 関連

- 解説: レプリケーション
- 先に読むと良い: [記事メディアの読み取り分散](media-read-replicas.md)

## 同時に動く部分

**設計: 決済台帳の高可用構成**

### 1. 全体構成

```mermaid
flowchart TB
    API[台帳 API] --> LB[HAProxy + PgBouncer]
    subgraph ZA[ゾーン A]
        P[(主系<br/>Patroni)]
        E1[etcd]
    end
    subgraph ZB[ゾーン B]
        S1[(同期候補 a<br/>Patroni)]
        E2[etcd]
    end
    subgraph ZC[ゾーン C]
        S2[(同期候補 b<br/>Patroni)]
        E3[etcd]
    end
    LB --> P
    P -->|ANY 1| S1
    P -->|ANY 1| S2
    P -.->|非同期| DR[(別リージョン<br/>DR スタンバイ)]
    P -.->|WAL アーカイブ| OBJ[(オブジェクトストレージ<br/>ベースバックアップ + WAL)]
```

- コミットは主系のほかに **2 台のどちらか 1 台** の確定を待つ(→ Q01, Q05)
- 自動フェイルオーバーは Patroni と etcd が行う。PostgreSQL 本体にはこの機能がない(→ Q02, Q06)
- レプリカはバックアップではない。誤操作の復旧のために PITR を別に持つ(→ Q07)

### 2. 主要フロー

#### 2.1 送金

```mermaid
sequenceDiagram
    participant C as 呼び出し側
    participant A as 台帳 API
    participant P as 主系
    participant S as 同期候補

    C->>A: 送金(冪等キー k1)
    A->>P: BEGIN
    A->>P: INSERT transfers(key=k1)
    A->>P: 口座 ID の昇順で SELECT ... FOR UPDATE
    A->>P: 残高の更新、INSERT postings × 2
    A->>P: COMMIT
    P->>S: WAL 送信
    S-->>P: ディスク書き込み完了
    P-->>A: コミット成功
    A-->>C: 200
```

- 冪等キーの UNIQUE 制約で二重実行を防ぐ(→ Q03, Q12)
- 口座のロックは ID の昇順に取り、デッドロックを防ぐ(→ Q09)
- コミットにはゾーン間の往復 1〜2 ms が加わる。速い方の 1 台を待てばよいので、片方の遅れの影響を受けにくい(→ Q05)

#### 2.2 主系の障害(自動フェイルオーバー)

```mermaid
sequenceDiagram
    participant P as 主系
    participant E as etcd
    participant A as 候補 a
    participant B as 候補 b
    participant H as HAProxy

    P--xE: リーダーロックの更新が止まる
    Note over E: TTL 30 秒で失効
    A->>B: WAL の位置を比較
    A->>E: ロックを獲得(WAL が最も進んだノード)
    A->>A: 昇格
    H->>A: 主系のヘルスチェック成功
    Note over P: 隔離側の旧主系は<br/>ロックを更新できず自ら降格
```

- 検知に最大 30 秒 + 昇格と接続の切り替えで、**RTO 60 秒**に収める(→ Q04, Q15)
- `ANY 1 (a, b)` では「どちらか」しか確定していないので、**両方の WAL 位置を見てから** 候補を選ぶ(→ Q13)
- 旧主系が書き込みを続けないように、Patroni の降格 + watchdog で止める(→ Q06, Q14)

#### 2.3 同期候補が両方消えたとき

```mermaid
sequenceDiagram
    participant A as 台帳 API
    participant P as 主系

    A->>P: COMMIT
    Note over P: WAL は書いたが<br/>同期候補がいない
    P--xA: 応答しないまま待機
    A->>A: クライアント側のタイムアウト
    A-->>A: 503(結果不明)
```

- `synchronous_mode_strict` により、**同期なしに自動で降格しない**。可用性を捨てて一貫性を取る(→ Q10)
- `statement_timeout` はこの待機を切らない(検証済み)。タイムアウトはクライアント側に置く(→ Q11)

#### 2.4 結果が不明な再試行

```mermaid
sequenceDiagram
    participant C as 呼び出し側
    participant A as 台帳 API
    participant N as 新しい主系

    C->>A: 送金(k1)
    A--xC: タイムアウト
    C->>A: 同じ k1 で再試行
    A->>N: transfers で k1 を検索
    alt あった
        N-->>A: 以前の結果
    else なかった
        A->>N: 改めて実行
    end
    A-->>C: 結果
```

- 呼び出し側は失敗に見えても **必ず同じ冪等キーで再試行** する(→ Q03, Q12)

#### 2.5 誤操作からの復旧

- WAL アーカイブとベースバックアップから、別のインスタンスに任意の時点で復元する
- 必要な行だけを本番へ戻す。全体を巻き戻さない(→ Q07)

### 3. コンポーネント

| コンポーネント | 役割 | 技術 | 関連質問 |
| --- | --- | --- | --- |
| 主系 + 同期候補 2 台 | 3 ゾーンで WAL を保持 | `ANY 1 (a, b)`、`synchronous_commit=on` | Q01, Q05 |
| Patroni + etcd | リーダー選出、同期先の管理 | `synchronous_mode: quorum`、`strict` | Q02, Q06 |
| HAProxy | 主系への振り分け | Patroni の REST API で判定 | Q04 |
| PgBouncer | 接続の集約 | transaction モード | Q15 |
| DR スタンバイ | リージョン災害 | 非同期 | Q17 |
| バックアップ | 誤操作からの復旧 | pgBackRest などで PITR(30 日) | Q07 |

### 4. データモデルと権限

```mermaid
erDiagram
    ACCOUNTS ||--o{ POSTINGS : has
    TRANSFERS ||--|{ POSTINGS : contains
    ACCOUNTS {
        bigint id PK
        bigint balance "CHECK 0 以上"
    }
    TRANSFERS {
        uuid id PK
        text idempotency_key UK
        text status
    }
    POSTINGS {
        uuid transfer_id FK
        bigint account_id FK
        bigint amount "借方は負、貸方は正"
    }
```

| ロール | `accounts` | `transfers` | `postings` |
| --- | --- | --- | --- |
| `svc_ledger` | SELECT、UPDATE | SELECT、INSERT | SELECT、INSERT のみ |

- `postings` は UPDATE と DELETE の権限を与えない。訂正は反対仕訳を追記する(→ Q08)
- `TRUNCATE` も与えない
- ID は `uuidv7()`(18 以降)で時刻順にして、インデックスの局所性を保つ
- `postings` の 1 年 300 億行は月次パーティションで管理する

### 5. 失敗モードと保証

| 障害 | 自動で継続するか | 失うデータ | 関連質問 |
| --- | --- | --- | --- |
| 同期候補 1 台の障害 | 継続 | なし | Q05 |
| 主系の障害 | 60 秒以内に継続 | なし | Q04 |
| ゾーン A 全体の障害 | 60 秒以内に継続 | なし | Q13 |
| 同期候補 2 台の同時障害 | **書き込み停止** | なし | Q10 |
| 主系と候補 1 台の同時障害 | **自動昇格しない** | 手動判断 | Q13 |
| コミット待ちのキャンセル後の障害 | 継続 | **未複製の 1 件を失い得る** | Q11 |
| リージョン全体の障害 | 手動で DR へ | 数秒分 | Q17 |
| 誤った DELETE | PITR で復元 | なし | Q07 |

### 6. 設計判断の要約

| 論点 | 選んだもの | 主な理由 | 関連質問 |
| --- | --- | --- | --- |
| 同期方式 | クォーラム `ANY 1` | 1 台の遅れや障害を吸収 | Q05 |
| CAP の選択 | 一貫性を優先 | 失う取引より止まる方がまし | Q10 |
| HA の仕組み | Patroni + etcd | 実績、合意は etcd に任せる | Q02, Q18 |
| タイムアウト | クライアント側 + 冪等キー | サーバーのキャンセルは取り消しにならない | Q11, Q12 |
| 分離レベル | Read Committed + 行ロック | 口座ごとに直列化できれば足りる | Q09 |
| DR | 非同期 | リージョン間 30 ms をコミットに足さない | Q17 |

## 問い

**質問集**

質問が浮かばないときはここから選ぶ。「Q03 教えて」のように ID で聞けばよい。回答は [QA.md](payment-ledger-ha.md) に記録される。

### 理解確認

- [ ] Q01: COMMIT の成功が返った時点で、WAL はどのノードのどこにある?
- [ ] Q02: Patroni と etcd はそれぞれ何を担当している?
- [ ] Q03: 冪等キーは、二重実行をどのタイミングで止める?
- [ ] Q04: フェイルオーバーの 60 秒は、どの段階の合計?

### なぜ

- [ ] Q05: `FIRST 1 (a, b)` ではなく `ANY 1 (a, b)` にしたのはなぜ?
- [ ] Q06: 旧主系を確実に止める必要があるのはなぜ? 止めないと何が起きる?
- [ ] Q07: 同期レプリカが 2 台あるのに、PITR のバックアップが要るのはなぜ?
- [ ] Q08: `postings` に UPDATE の権限を与えないのはなぜ?

### エッジケース

- [ ] Q09: A→B と B→A の送金が同時に来たらどうなる? 同じ口座に送金が集中すると?
- [ ] Q10: 同期候補が 2 台とも消えたら、なぜ書き込みを止める? 誰がどう判断して再開する?
- [ ] Q11: `pg_cancel_backend()` で同期待ちを切ると、なぜ RPO 0 が破れる?
- [ ] Q12: COMMIT の応答前に接続が切れた送金は、成功した? 失敗した?

### 障害

- [ ] Q13: `ANY 1 (a, b)` で主系と a が同時に落ちると、なぜ b を自動で昇格できない?
- [ ] Q14: ネットワークが分断され、旧主系が API から見え続けている間は何が起きる?
- [ ] Q15: etcd が過半数を失ったら、主系はどう振る舞う? PgBouncer の接続はどう切り替わる?

### スケール

- [ ] Q16: ピークが 10 倍の 20,000 TPS になると、同期の待ちとロックのどちらが先に詰まる?
- [ ] Q17: DR に切り替えるとき、失った数秒の取引をどう突き合わせる?

### 別の設計

- [ ] Q18: マネージドの多ゾーン DB や、合意ベースの分散 SQL と比べた利点と欠点は?
- [ ] Q19: 残高を行で持たず、毎回 `postings` を集計する設計と比べると?

### 発展

- [ ] Q20: 台帳の変更を他のシステムへ流すには? 論理レプリケーションのスロットはフェイルオーバーを越えられる?
