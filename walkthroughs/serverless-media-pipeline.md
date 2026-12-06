---
type: Walkthrough
status: unanswered
kind: base
---

# サーバーレス関数による出品・画像処理バックエンド

## 動いているもの

フリマアプリでユーザーが出品情報を登録し、商品画像(最大 15MB × 4 枚)をアップロードする。アップロードされた画像は非同期でリサイズ・WebP 変換・不適切コンテンツ審査を行い、完了したら出品を公開状態にする。

### 前提

- 機能要件
    - 出品ドラフトの作成と、画像アップロード用の署名付き URL(Presigned URL)の発行
    - アップロードされた元画像から 3 サイズ(サムネイル・一覧用・詳細用)の WebP 画像を生成
    - 外部の AI モデレーション API を呼び出して不適切画像を判定し、問題なければ出品を「公開」に更新
    - 出品ステータスの取得 API
- 非機能要件
    - 同期 API(ドラフト作成・ステータス取得)のレイテンシは p95 150ms 以内
    - 画像アップロード完了から公開反映まで通常 10 秒以内、ピーク時でも 1 分以内
    - 夜間の閑散期はコンピュート費用をほぼゼロに抑え、21〜23 時の出品ラッシュ(平常時の 10 倍)に追従する
- 規模
    - 1 日の出品数: 10 万件(画像 30 万枚 / 日)
    - 閑散期(深夜): 出品 0.2 件/秒、API 参照 5 QPS
    - ピーク時(21〜23 時・キャンペーン開始直後): 出品 50 件/秒(画像 150 枚/秒)、API 参照 500 QPS
    - 外部モデレーション API のレート上限: 最大 100 RPS

### スコープ外

- 認証・認可(IdP や JWT 検証の詳細): API ゲートウェイ層で検証済みの前提とする
- 決済・購入トランザクション: 出品登録〜画像公開までのパイプラインに絞る
- CDN のキャッシュパージ戦略: 画像 URL にハッシュを含めてイミュータブルに配信する前提とする

### 読み方

1. [WALKTHROUGH.md](serverless-media-pipeline.md) を読む
2. 分からないことをそのまま質問する(浮かばなければ [QUESTIONS.md](serverless-media-pipeline.md) から選ぶ)
3. 回答は [QA.md](serverless-media-pipeline.md) に溜まっていく

### 進捗

- 質問集: 0 / 18 問
- 自由質問: 0 件

### 関連

- クイズ: [キューによる通知・非同期処理](../quiz/queue-notification-problem.md)
- サービス別設計: [Azure Storage Queue による帳票生成キュー](../spotlights/azure-storage-queue-report-generation-queue.md)
- サービス別設計: [Azure Service Bus の DLQ と再処理](../spotlights/azure-service-bus-order-queue-basics.md)

## 同時に動く部分

**設計: サーバーレス関数による出品・画像処理バックエンド**

### 1. 全体構成

```mermaid
flowchart LR
    Client[スマホアプリ] -->|1. HTTPS API| APIGW[API ゲートウェイ]
    APIGW -->|同期起動| FnAPI["API 関数<br/>(軽量・256MB)"]
    FnAPI -->|署名付き URL 生成| RawBucket[(元画像バケット)]
    Client -->|2. 直接 PUT| RawBucket

    FnAPI --> Proxy[DB 接続プロキシ]
    Proxy --> DB[(RDB<br/>PostgreSQL)]

    RawBucket -->|3. ObjectCreated イベント| Queue[[メッセージキュー]]
    Queue -->|失敗 3 回| DLQ[[デッドレターキュー]]
    Queue -->|4. バッチ取得<br/>最大 40 並列| FnWorker["画像処理ワーカー関数<br/>(2048MB / 2 vCPU)"]

    FnWorker -->|元画像取得| RawBucket
    FnWorker -->|変換後保存| PublicBucket[(公開画像バケット)]
    FnWorker -->|画像審査| ModAPI[外部モデレーション API]
    FnWorker --> Proxy
```

- サーバーレス関数を **同期の「API 関数」** と **非同期の「画像処理ワーカー関数」** に分け、デプロイパッケージ・メモリ割当・タイムアウトを別々に設定する(→ Q01, Q05, Q06)
- 画像本体は API 関数を通さず、**署名付き URL** でスマホからオブジェクトストレージへ直接アップロードさせる(→ Q02, Q08)
- ストレージのイベント通知とワーカー関数の間に **メッセージキュー** を挟み、ワーカー関数の **最大同時実行数を 40** に制限して下流(DB・外部 API)を守る(→ Q03, Q07, Q13)
- 関数インスタンスの急増で DB 接続が枯渇しないよう、前段に **DB 接続プロキシ** を置く(→ Q04, Q12)

### 2. 主要フロー

#### 2.1 出品登録と画像の直接アップロード(同期 + クライアント直接 PUT)

```mermaid
sequenceDiagram
    participant C as スマホアプリ
    participant GW as API ゲートウェイ
    participant FA as API 関数
    participant P as DB 接続プロキシ
    participant DB as RDB
    participant S as 元画像バケット

    C->>GW: POST /items (商品名・価格・画像枚数=3)
    GW->>FA: 関数を起動
    FA->>P: INSERT items (status='PENDING_IMAGE'), item_images 3 行
    P->>DB: プール済み接続で実行
    DB-->>FA: item_id, image_id × 3
    FA->>FA: 署名付き PUT URL をローカル計算で生成(有効期限 10 分)
    FA-->>C: item_id + 署名付き URL × 3
    C->>S: PUT 画像バイナリ (最大 15MB, ストレージへ直接送信)
    S-->>C: 200 OK
```

- 署名付き URL の生成は、クラウド SDK が関数の IAM 資格情報を使って **ローカルの HMAC 署名計算** だけで完結するため、ストレージへのネットワーク通信は発生しない(→ Q02)
- API 関数では DB クライアントや SDK クライアントをハンドラ関数の外(グローバルスコープ)で初期化し、ウォームスタート時に TCP/TLS 接続を再利用する(→ Q05)
- 署名付き URL には「対象オブジェクトキー」「Content-Length 上限(15MB)」「Content-Type(`image/*`)」「有効期限 10 分」を署名条件に含める(→ Q08)

#### 2.2 非同期の画像変換・審査パイプライン

```mermaid
sequenceDiagram
    participant S as 元画像バケット
    participant Q as メッセージキュー
    participant FW as 画像処理ワーカー関数
    participant Mod as 外部モデレーション API
    participant Pub as 公開画像バケット
    participant P as DB 接続プロキシ
    participant DB as RDB

    S->>Q: ObjectCreated イベント送信 (key: raw/{item_id}/{image_id})
    Q->>FW: 最大 5 件バッチで起動 (可視性タイムアウト 180 秒)
    loop バッチ内の各画像
        FW->>P: image_id の status を確認
        alt すでに READY または REJECTED
            Note over FW: 二重配信とみなしてスキップ (冪等)
        else PENDING
            FW->>S: 元画像をダウンロード (/tmp またはメモリ)
            par 並列実行
                FW->>FW: 3 サイズの WebP に変換
                FW->>Mod: 不適切画像チェック (タイムアウト 5 秒)
            end
            FW->>Pub: 変換後 WebP 3 枚を PUT
            FW->>P: UPDATE item_images SET status='READY'<br/>全画像 READY なら items.status='PUBLISHED'
        end
    end
    FW-->>Q: 失敗した message_id のみ返却 (Partial Batch Response)
```

- キューのメッセージ配信は **At-least-once(最低 1 回)** のため、同じ画像のイベントが 2 回届く前提で DB のステータスを見て冪等にスキップする(→ Q09, Q10)
- 5 件のバッチのうち 1 件だけ失敗した場合は **部分バッチ失敗応答(Partial Batch Response)** を返し、成功した 4 件まで再処理されるのを防ぐ(→ Q11)
- ワーカー関数のタイムアウトは **30 秒**、キューの **可視性タイムアウト(Visibility Timeout)は 6 倍の 180 秒** に設定する(→ Q09)
- 3 回失敗したメッセージは **DLQ(デッドレターキュー)** に退避し、通常のキューを詰まらせない(→ Q11)

### 3. コンポーネントとサーバーレス設定

| コンポーネント | 役割 | 主な設定・スペック | 技術(クラウド製品例) | 関連質問 |
| --- | --- | --- | --- | --- |
| API ゲートウェイ | HTTPS 終端、ルーティング、スロットリング | ペイロード上限 10MB、レート制限 | Amazon API Gateway / Azure API Management | Q02 |
| API 関数 | 出品登録・署名付き URL 発行・参照 | メモリ 256MB、タイムアウト 5 秒、最小限の依存パッケージ | AWS Lambda / Azure Functions / Cloud Run functions | Q01, Q05, Q06 |
| 元画像バケット | アップロード元画像の一時保管 | ライフサイクル設定で 7 日後に自動削除 | S3 / Azure Blob Storage / GCS | Q02, Q08 |
| メッセージキュー | バースト吸収、リトライ制御 | バッチサイズ 5、可視性タイムアウト 180 秒、最大受信 3 回 | SQS / Azure Storage Queue・Service Bus | Q03, Q09, Q11 |
| 画像処理ワーカー関数 | 画像リサイズ・WebP 変換・審査呼び出し | メモリ 2048MB(2 vCPU 相当)、タイムアウト 30 秒、**最大同時実行数 40** | AWS Lambda / Azure Functions | Q06, Q07, Q13 |
| DB 接続プロキシ | 関数からの DB 接続の多重化・プール | トランザクション単位で接続を貸出 | RDS Proxy / PgBouncer | Q04, Q12 |
| RDB | 出品・画像ステータスの管理 | PostgreSQL (`max_connections=200`) | Aurora / RDS / Azure Database for PostgreSQL | Q04, Q10 |

### 4. データモデルと見積もり

```mermaid
erDiagram
    ITEMS ||--o{ ITEM_IMAGES : has
    ITEMS {
        bigint id PK
        bigint seller_id
        text title
        integer price
        text status "PENDING_IMAGE / PUBLISHED / REJECTED"
        timestamptz created_at
    }
    ITEM_IMAGES {
        bigint id PK
        bigint item_id FK
        int display_order
        text status "PENDING / READY / REJECTED"
        timestamptz updated_at
    }
```

#### 4.1 なぜ「すべての画像が揃ってから items を公開」が競合しないか

複数の画像が別々のワーカー関数インスタンスで同時に処理完了すると、「最後の 1 枚が終わったか」の判定が競合しやすい。そのため、ワーカー関数は **1 トランザクション内で親の `items` 行を `FOR UPDATE` でロック** してから残りの `PENDING` 枚数を数える(→ Q10)。

```sql
BEGIN;

UPDATE item_images
SET status = 'READY', updated_at = now()
WHERE id = $1 AND status = 'PENDING';

-- 親行で直列化し、未完了の画像が 0 枚なら公開にする
SELECT id FROM items WHERE id = $2 FOR UPDATE;

UPDATE items
SET status = 'PUBLISHED'
WHERE id = $2
  AND status = 'PENDING_IMAGE'
  AND NOT EXISTS (
    SELECT 1 FROM item_images
    WHERE item_id = $2 AND status <> 'READY'
  );

COMMIT;
```

#### 4.2 同時実行数とスループットの見積もり

前提: 画像 1 枚あたりの処理時間(ダウンロード + WebP 変換 + 外部 API 呼び出し + 保存)を **平均 0.5 秒**、1 バッチ(5 枚)あたり **並列処理込みで平均 1.0 秒** とする。

| 項目 | 計算 | 結果 | 関連質問 |
| --- | --- | --- | --- |
| ピーク時の画像到着レート | 出品 50 件/秒 × 平均 3 枚 | **150 枚/秒** | Q07, Q14 |
| ワーカー 1 インスタンスの処理能力 | 5 枚 ÷ 1.0 秒 | **5 枚/秒** | Q07 |
| 150 枚/秒を捌くのに必要な同時実行数 | 150 ÷ 5 | **30 インスタンス** | Q07 |
| ワーカーの最大同時実行数(上限設定) | バースト消化の余力を含め、かつ外部 API 上限(100 RPS)を超えない値 | **40 インスタンス** | Q03, Q07 |
| 外部モデレーション API への最大 RPS | 40 インスタンス × (5 枚 ÷ 1.0 秒) のうち API 呼び出し同時度 2 に制限 | **最大 80 RPS (< 上限 100 RPS)** | Q03, Q13 |
| API 関数のピーク時同時実行数 | 550 QPS × 平均実行時間 0.03 秒 | **約 17 インスタンス** | Q05 |

### 5. 設計判断の要約

| 論点 | 選んだもの | 主な理由 | 関連質問 |
| --- | --- | --- | --- |
| コンピュート基盤 | サーバーレス関数(FaaS) | 深夜の閑散期(0.2 件/秒)の待機コストをゼロにし、夜間の 10 倍スパイクに秒単位で追従するため | Q15, Q16 |
| API とワーカーの分離 | 関数を 2 つに分割 | API 関数から重い画像変換ライブラリを外してコールドスタートを短縮し、メモリ・タイムアウトを最適化するため | Q01, Q05, Q06 |
| ファイルアップロード経路 | 署名付き URL でストレージへ直接 PUT | API ゲートウェイ/関数のペイロード上限(6〜10MB)回避と、関数の実行時間・帯域課金を節約するため | Q02, Q08 |
| ストレージとワーカーの間 | メッセージキュー + 最大同時実行数 40 | ストレージイベント直結だとバースト時に関数が無制限に立ち上がり、DB と外部 API を落とすため | Q03, Q07, Q13 |
| DB 接続管理 | DB 接続プロキシ + グローバルスコープ再利用 | 関数のスケールアウト時に PostgreSQL の `max_connections` が枯渇するのを防ぐため | Q04, Q12 |
| バッチ内の一部失敗 | Partial Batch Response + DLQ | 成功分まで巻き戻して再実行される無駄と、毒メッセージによる無限リトライを防ぐため | Q09, Q11 |
| 長時間・複数ステップへの発展 | ワークフローエンジンへの分離 | 外部 API 待ちや複数ステップの補償トランザクションが必要になった場合は関数内で待たせないため | Q17, Q18 |

## 問い

**質問集**

質問が浮かばないときはここから選ぶ。「Q03 教えて」のように ID で聞けばよい。回答は [QA.md](serverless-media-pipeline.md) に記録される。

### 理解確認

- [ ] Q01: 「API 関数」と「画像処理ワーカー関数」を 1 つの関数にまとめず、2 つに分けているのはなぜ?
- [ ] Q02: スマホから API 関数に画像を POST せず、署名付き URL で直接バケットに PUT させるのはなぜ?
- [ ] Q03: 元画像バケットのイベントで直接ワーカー関数を起動せず、間にメッセージキューを挟むのはなぜ?
- [ ] Q04: サーバーレス関数から RDB に直接繋ぐと何が起きる? DB 接続プロキシは何をしている?

### なぜ

- [ ] Q05: コールドスタートとは何? API 関数で「グローバルスコープでクライアントを初期化する」となぜ速くなる?
- [ ] Q06: API 関数は 256MB なのに、画像処理ワーカー関数に 2048MB も割り当てているのはなぜ? メモリが余らない?
- [ ] Q07: ワーカー関数の最大同時実行数を「無制限」ではなく「40」に絞っている根拠は?

### エッジケース

- [ ] Q08: 署名付き URL を発行したあと、ユーザーが画像をアップロードせずにアプリを閉じたら DB の `PENDING_IMAGE` はどうなる?
- [ ] Q09: キューの可視性タイムアウト(180 秒)を、ワーカー関数のタイムアウト(30 秒)よりずっと長くするのはなぜ? もし同じ 30 秒にすると何が起きる?
- [ ] Q10: 3 枚の画像が別々のワーカー関数でほぼ同時に処理完了したとき、「全部揃ったら `PUBLISHED` にする」判定がすり抜けないのはなぜ?
- [ ] Q11: 5 件まとめたバッチのうち 1 件だけ壊れた画像だったとき、Partial Batch Response と DLQ がないとどうなる?

### 障害

- [ ] Q12: RDB をプライベートネットワーク内に置くためにサーバーレス関数を VNet/VPC 接続にすると、コールドスタートや IP アドレス枯渇にどんな影響がある?
- [ ] Q13: 外部モデレーション API が障害で 5 秒タイムアウトし始めたら、ワーカー関数とキューはどうなる?

### スケール

- [ ] Q14: 出品数が 10 倍(ピーク 500 件/秒、画像 1,500 枚/秒)になったら、この設計のどこから詰まる?

### 別の設計

- [ ] Q15: 常時起動のコンテナ(Kubernetes や ECS など)で組む場合と比べて、サーバーレス関数を選ぶ損益分岐点はどこにある?
- [ ] Q16: キューを使わず、API 関数からワーカー関数を「非同期呼び出し」する設計と比べると何が違う?

### 発展

- [ ] Q17: 画像だけでなく「最大 60 秒の商品紹介動画のトランスコード(処理に 3〜10 分かかる)」が要件に加わったら、どこを変える?
- [ ] Q18: 「画像変換 → AI 審査 → 外部検索インデックス登録 → フォロワー通知」のようにステップが増えたとき、1 つのワーカー関数に全部書くと何がまずい?
