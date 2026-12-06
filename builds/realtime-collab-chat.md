---
type: Build
status: assembled
---

# リアルタイムチャット(Slack ライク)

## 作るまとまり

ワークスペース・チャンネル単位でメッセージをリアルタイムにやり取りするチャットサービス。

### 主な学習テーマ

- WebSocket 接続のスケールアウト(接続管理とファンアウト)
- メッセージの順序保証・重複排除・既読管理
- プレゼンス(オンライン状態)・入力中表示
- オフライン時の差分同期とプッシュ通知
- マルチリージョンでのデータ配置と整合性

### 想定 AWS サービス

ALB / NLB, Amazon ECS (Fargate), Amazon ElastiCache (Valkey / Redis), Amazon DynamoDB (DynamoDB Streams), Amazon SQS, AWS Lambda, Amazon SNS (Mobile Push), Amazon S3, Amazon CloudFront

### 進捗

- [x] 要件定義
- [x] 規模見積もり
- [x] 全体構成
- [x] API / データモデル
- [x] 深掘り

### 設計判断(ADR)

- [decisions/01-websocket-gateway.md](realtime-collab-chat--01-websocket-gateway.md): WebSocket 接続管理基盤の選定
- [decisions/02-sequence-and-fanout.md](realtime-collab-chat--02-sequence-and-fanout.md): メッセージ連番採番・永続化とファンアウト方式

### スコープ外

- 音声・ビデオ通話(メディアサーバー設計は別領域のため)
- 共同編集(CRDT/OT)は深掘りの候補として保留し、初期スコープからは外す
- エンドツーエンド暗号化(鍵管理が主題になり、チャットの分散設計から外れるため)
- 全文検索・リアクション・Webhook・マルチリージョン同時書き込み(初期設計から外し、後半の深掘り候補とする)

## いまの段

なし

## 済んだ段

判断は [realtime-collab-chat--01-websocket-gateway.md](realtime-collab-chat--01-websocket-gateway.md), [realtime-collab-chat--02-sequence-and-fanout.md](realtime-collab-chat--02-sequence-and-fanout.md)。

### 01. 要件定義

**01. 要件定義**

### 想定する利用シーン

- 企業(ワークスペース)単位で利用し、チャンネルや DM で会話する
- PC ブラウザとスマホアプリの両方から同時に接続する

### 機能要件

#### 必須(今回の設計スコープ)

1. **メッセージ送受信**: チャンネル / DM / グループ DM にテキストを送信し、参加者にリアルタイム配信する
2. **チャンネル管理**: 公開・非公開チャンネルの作成、参加・退出
3. **履歴取得**: 過去メッセージを遡って読み込める(ページング)
4. **スレッド返信**: メッセージに対してスレッドで返信できる
5. **既読・未読**: チャンネルごとの未読数、どこまで読んだかを複数端末で同期する
6. **プレゼンス**: オンライン / 離席状態、入力中表示(画面表示中や DM 相手など必要な対象のみ購読・取得し、大規模チャンネルでの全員常時ブロードキャストは行わない)
7. **オフライン同期**: 再接続時に、切断中のメッセージを取りこぼしなく取得する
8. **プッシュ通知**: アプリを閉じている端末にメンション・DM を通知する
9. **ファイル添付**: 画像・ファイルを添付できる
10. **編集・削除**: 自分のメッセージを編集・削除できる

#### 後半の深掘り候補(初期スコープ外)

- メッセージ全文検索
- リアクション(絵文字)
- メッセージ配信のサーバー側 Webhook(Bot 連携)
- グローバル複数リージョンでの同時書き込み・活発利用

### 非機能要件

| 項目 | 目標値 | 前提・根拠 |
|---|---|---|
| ユーザー数 | 登録 1,000 万人、DAU 300 万人 | 中規模の SaaS を想定 |
| 同時接続数 | ピーク 150 万接続 | DAU の 50%、複数端末を考慮 |
| 送信メッセージ数 | 1 人 1 日 40 通 → 1.2 億通/日 | ピークは平均の約 3.5 倍(約 5,000 QPS) |
| 最大チャンネル人数 | 10 万人 | 全社告知チャンネルを想定。ファンアウト設計に影響 |
| 配信遅延 | 同一リージョン内 p99 500ms 以内 | 送信から受信者の画面表示まで |
| 順序保証 | チャンネル単位で全員に厳密に同じ順序で見える | サーバー側での連番(シーケンス)採番 |
| 配信保証 | At-least-once + クライアント側での重複排除 | `client_msg_id` / `message_id` により冪等性を確保 |
| 耐久性 | 送信成功を返したメッセージは失わない | 永続化完了後に ACK を返す |
| 可用性 | 99.95% | 業務インフラとして利用されるため |
| リージョン構成 | 単一リージョン(主系) + 別リージョン DR | マルチリージョン活発利用は深掘りテーマとする |
| 履歴保持 | 無期限(ワークスペース設定で短縮可) | ストレージの階層化(ライフサイクル管理)を考慮 |

### 確定した要件方針と後続フェーズの論点

#### 確定済み(要件レベル)

- **機能スコープ**: 必須 10 項目に集中し、全文検索・リアクション・Webhook は深掘りフェーズに回す
- **リージョン前提**: 単一リージョン + DR 構成を基本とする
- **順序・配信保証**: チャンネル単位のサーバー連番採番による厳密な順序保証 + At-least-once 配信(クライアント側重複排除)
- **プレゼンス仕様**: 画面表示中や DM 相手など必要な対象のみ購読・取得する(全員への常時ブロードキャストはしない)

#### 全体構成(`03-high-level.md`)で決める論点

1. **接続管理基盤**: マネージド(API Gateway WebSocket / AppSync)に任せるか、自前の WebSocket サーバー(ECS Fargate + ElastiCache)を持つか
2. **ファンアウト方式**: 通常チャンネルと大規模チャンネル(最大 10 万人)へのファンアウトをどう処理・分離するか
3. **順序採番と永続化**: チャンネル単位の連番採番をどこで行い、どの DB(DynamoDB 等)にどう永続化するか
4. **オフライン同期・プッシュ通知**: 未接続端末の判定と Amazon SNS (Mobile Push) への連携フロー

### 02. 規模見積もり

**02. 規模見積もり**

[01-requirements.md](realtime-collab-chat.md) の非機能要件に基づき、トラフィック(QPS)・コネクション・ストレージ・帯域幅を見積もる。

### 1. トラフィック(メッセージ送受信・ファンアウト)

| 項目 | 計算式・前提 | 算出値 | 設計への示唆 |
|---|---|---|---|
| **平均書き込み QPS** | `1.2 億通/日 ÷ 86,400 秒` (DAU 300 万人 × 40 通/日) | **約 1,400 QPS** | 平常時の DB 書き込みは中規模 |
| **ピーク書き込み QPS** | 平均の **約 3.5 倍** (始業・昼休み明けの集中を想定) | **約 5,000 QPS** | チャンネル単位の連番採番がボトルネックにならない工夫が必要 |
| **通常時の配信(ファンアウト)** | 1 メッセージあたり平均 **20 接続**(通常チャンネル・DM の平均同時接続数)に配信と仮定<br>・平均: `1,400 QPS × 20`<br>・ピーク: `5,000 QPS × 20` | ・平均: **2.8 万 msg/秒**<br>・ピーク: **10 万 msg/秒** | WebSocket サーバー群への高速な Pub/Sub ルーティングが必要 |
| **大規模チャンネルのファンアウト** | 最大 **10 万人** の告知チャンネルで、半数の **5 万接続** がオンラインと仮定 | **1 投稿で 5 万 msg** のバースト配信 | 通常の同期ファンアウトと切り離す(非同期キューやグループ配信を使う)必要がある |
| **履歴取得・未読同期(Read QPS)** | アプリ起動・再接続・チャンネル切替時の取得。書き込みの **10 倍** と仮定 | ・平均: **1.4 万 QPS**<br>・ピーク: **5 万 QPS** | 最新メッセージのキャッシュやパーティション設計が効く |

### 2. コネクション・プレゼンス負荷

| 項目 | 計算式・前提 | 算出値 | 設計への示唆 |
|---|---|---|---|
| **同時接続数(ピーク)** | DAU 300 万人の 50% (PC + スマホ併用考慮) | **150 万 WebSocket 接続** | 1 台あたり 3 万〜5 万接続さばけるとして **30〜50 台規模**(またはマネージドサービス複数ユニット) |
| **ハートビート(死活監視)** | `150 万接続 ÷ 30 秒間隔` | **50,000 QPS** | メッセージ書き込み(5,000 QPS)の **10 倍**。DB ではなくインメモリ(Redis 等)で処理すべき |
| **プレゼンス購読・入力中通知** | 画面表示中・DM 相手のみに絞る仕様。アクティブに会話中の 10%(15 万接続)が 30 秒に 1 回イベント発生と仮定 | **約 5,000 QPS** | 全員ブロードキャストを避けたことで現実的な負荷に収まる(揮発性データとして扱う) |

### 3. ストレージ容量

| 項目 | 計算式・前提 | 1 日あたり | 1 年あたり(5 年) | 設計への示唆 |
|---|---|---|---|---|
| **メッセージ本文 + メタデータ** | 1 通あたり **平均 1 KB**(本文 + JSON メタデータ + インデックス)<br>`1.2 億通/日 × 1 KB` | **120 GB / 日** | **約 44 TB / 年**<br>(5 年で約 220 TB) | 単一 DB インスタンスには収まらないため、パーティション分割(シャーディング)が必須 |
| **添付ファイル** | 全メッセージの **5%**(600 万件/日)に添付、**平均 500 KB** と仮定<br>`600 万件 × 500 KB` | **3 TB / 日** | **約 1.1 PB / 年**<br>(5 年で約 5.5 PB) | Amazon S3 に逃がし、一定期間(例: 90 日)経過後に S3 Standard-IA / Glacier へ自動移行するライフサイクル管理が必須 |

### 4. ネットワーク帯域幅(ピーク時)

- **上り(Ingress)**
  - メッセージ送信: `5,000 QPS × 1 KB = 5 MB/s` (約 40 Mbps)
  - ファイルアップロード(ピーク時は平均の 3.5 倍 ≒ 250 件/秒 × 500 KB): **約 125 MB/s (約 1 Gbps)**
  - **設計への示唆**: ファイルはチャット API サーバーを経由せず、S3 Presigned URL(Valet Key パターン)でクライアントから S3 へ直接アップロードさせる。
- **下り(Egress)**
  - リアルタイム配信: `10 万 msg/秒 × 1 KB = 100 MB/s` (約 800 Mbps)
  - 履歴読み込み(1 リクエスト平均 20 件 = 20 KB と仮定): `5 万 QPS × 20 KB = 1 GB/s` (約 8 Gbps)
  - ファイルダウンロード: CDN (Amazon CloudFront) から配信する。

### 03. 全体構成(High-Level Design)

**03. 全体構成(High-Level Design)**

### 1. アーキテクチャ全体図

クライアント(PC / モバイル)からの通信は、用途に応じて以下の 3 経路に分かれる。
1. **WebSocket 経路**: リアルタイムメッセージ受信、プレゼンス・入力中通知、ハートビート
2. **REST API 経路**: メッセージ送信、チャンネル管理、履歴取得・未読同期、S3 Presigned URL 発行
3. **S3 / CloudFront 直接経路**: 添付ファイルのアップロード・ダウンロード

```mermaid
flowchart LR
    Client["Client (PC / Mobile)"]

    subgraph Edge["Edge / Load Balancing"]
        CF["Amazon CloudFront"]
        ALB_WS["ALB / NLB (WebSocket)"]
        ALB_API["ALB (REST API)"]
    end

    subgraph Compute["Amazon ECS (Fargate)"]
        WSGW["WebSocket Gateway 群 (Stateful, 30〜50 tasks)"]
        ChatAPI["Chat / Channel API (Stateless)"]
        AsyncWorker["Async / Notification Worker (Lambda / ECS)"]
    end

    subgraph Data["Data & Messaging"]
        Redis["Amazon ElastiCache (Redis / Valkey) - 連番採番 / PubSub / Presence"]
        DDB["Amazon DynamoDB - Messages / Channels / ReadState"]
        Stream["DynamoDB Streams"]
        SQS["Amazon SQS (Fanout / Push Queue)"]
        S3["Amazon S3 (Attachments)"]
        SNS["Amazon SNS (Mobile Push)"]
    end

    Client -->|"WebSocket (150万接続)"| ALB_WS --> WSGW
    Client -->|"HTTPS (REST)"| ALB_API --> ChatAPI
    Client -->|"Presigned URL Upload"| S3
    Client -->|"File Download"| CF --> S3

    ChatAPI -->|"1. INCR seq"| Redis
    ChatAPI -->|"2. PutItem (Message)"| DDB
    ChatAPI -->|"3. Publish (小〜中規模)"| Redis
    Redis <-->|"Subscribe / Presence"| WSGW

    DDB --> Stream --> AsyncWorker
    AsyncWorker -->|"大規模配信 / Push判定"| SQS
    SQS --> AsyncWorker
    AsyncWorker -->|"大規模チャンネル Publish"| Redis
    AsyncWorker -->|"オフライン端末へ通知"| SNS
```

---

### 2. コンポーネントの役割

| コンポーネント | 採用 AWS サービス | 主な役割 |
|---|---|---|
| **WebSocket Gateway** | Amazon ECS (Fargate) + ALB/NLB | クライアントとの常時 WebSocket 接続(最大 150 万接続)を終端。ElastiCache の Pub/Sub トピックを購読し、接続中のクライアントへメッセージを配信する。ハートビート・プレゼンスイベントも受け付ける。 |
| **Chat / Channel API** | Amazon ECS (Fargate) + ALB | メッセージ投稿、履歴取得、既読位置更新、チャンネル参加・退出、ファイル添付用 Presigned URL 発行を処理するステートレス API。 |
| **インメモリ基盤** | Amazon ElastiCache (Valkey / Redis Cluster) | ① チャンネルごとの連番採番(`INCR`)、② Gateway 間メッセージルーティング(Sharded Pub/Sub)、③ オンライン状態・ハートビート(TTL 付きキー)の管理。 |
| **メイン DB** | Amazon DynamoDB | メッセージ履歴(`PK: channel_id`, `SK: seq`)、チャンネルメンバー一覧、ユーザーごとの既読位置(`last_read_seq`)を永続化。 |
| **非同期ワーカー** | DynamoDB Streams + AWS Lambda + Amazon SQS | メッセージ保存をトリガーに、① オフラインメンバーへのモバイル Push 通知(Amazon SNS 連携)、② 大規模チャンネル(最大 10 万人)への非同期ファンアウト、③ メンション通知の記録を実行。 |
| **ファイル配信基盤** | Amazon S3 + Amazon CloudFront | Presigned URL によるクライアント直接アップロードと、CloudFront 経由の高速ダウンロード。ライフサイクルポリシーで古いファイルを S3 Standard-IA / Glacier へ移行。 |

---

### 3. 主要データフロー

#### 3.1 メッセージ送信とリアルタイム配信(小〜中規模チャンネル / DM)

p99 500ms 以内の低遅延を実現するため、API サーバーが DB 永続化直後に直接 ElastiCache Pub/Sub へ Publish する。

```mermaid
sequenceDiagram
    autonumber
    participant C1 as "送信者 Client"
    participant API as "Chat API (ECS)"
    participant Redis as "ElastiCache (Redis)"
    participant DDB as "DynamoDB"
    participant WSGW as "WebSocket Gateway"
    participant C2 as "受信者 Client (Online)"

    C1->>API: POST /channels/{id}/messages (client_msg_id, text)
    API->>Redis: INCR channel:{id}:seq
    Redis-->>API: seq = 1042
    API->>DDB: PutItem (channel_id, seq=1042, client_msg_id, ...)
    DDB-->>API: OK
    API->>Redis: SPUBLISH (User Topics or Channel Topic)
    API-->>C1: 200 OK (seq=1042, message_id)
    Redis-->>WSGW: Pub/Sub Message (seq=1042)
    WSGW-->>C2: WebSocket Frame (New Message, seq=1042)
```

#### 3.2 ハイブリッド・ファンアウト方式(通常チャンネル vs 大規模チャンネル)

1. **小〜中規模チャンネル / DM (メンバー数 〜数百人)**
   - 各ユーザーは接続時に自身のトピック(`user:{user_id}`)を WebSocket Gateway 経由で購読している。
   - または参加中のアクティブなチャンネルトピック(`channel:{channel_id}`)を Gateway が購読する。
   - Chat API が `SPUBLISH` すると、対象ユーザーが接続している Gateway タスクにメッセージが届き、クライアントへ即座に配信される。
2. **大規模チャンネル(数千〜10 万人: 全社告知など)**
   - **Gateway 集約による効率化**: 仮に 5 万人がオンラインでも、WebSocket Gateway タスクは全体で **30〜50 台** しか存在しない。各 Gateway が `channel:{id}` トピックを購読していれば、Redis から Gateway への配信は **最大 50 コピー** で済み、各 Gateway が自身のメモリ上のローカル接続テーブルをループして WebSocket フレームを書き込む。
   - **非同期ワーカーへのオフロード**: 1 台の Gateway が数千接続へ一斉に書き込む際の CPU / 帯域バーストが他の通常チャットのレイテンシを悪化させないよう、大規模チャンネルフラグが立っている場合は Chat API から直接 Publish せず、**DynamoDB Streams → SQS → 非同期ワーカー** 経由でマイクロバッチ制御しながら配信する。

#### 3.3 オフライン同期・プッシュ通知フロー

- **プッシュ通知(メンション / DM)**
  1. `DynamoDB Streams` から起動した Lambda ワーカーが、メッセージ内の `@mention` または DM 宛先ユーザーを抽出する。
  2. ElastiCache のプレゼンス情報(`presence:{user_id}`)を参照し、オンラインでない(またはモバイルバックグラウンド状態の)ユーザーを特定する。
  3. 対象ユーザーのデバイストークン宛てに **Amazon SNS (Mobile Push)** 経由で APNs / FCM 通知を送信する。
- **オフラインからの再接続・差分同期**
  1. クライアントはローカルに「各チャンネルで最後に受信した連番(`local_last_seq`)」を保持している。
  2. 再接続時、クライアントが参加チャンネルの最新 `last_seq` 一覧を API で取得し、`local_last_seq < server_last_seq` のチャンネルについて `GET /channels/{id}/messages?after_seq={local_last_seq}` で欠落分を取得する。

#### 3.4 プレゼンスと入力中表示

- **ハートビート**: クライアントは 30 秒ごとに WebSocket で Ping を送信。Gateway は ElastiCache 上の `presence:{user_id}` の TTL(例: 60 秒)を延長する(パイプライン化・バッチ化により Redis 負荷を削減)。
- **選択的購読**: クライアントは「現在開いている DM 相手」や「画面内に表示されているメンバー(最大数十人)」の `user_id` リストを Gateway に送り、該当ユーザーの状態変化と入力中イベント(`typing:{channel_id}`)のみを受け取る。

---

### 4. レビュアー視点での注意点・トレードオフ(次のステップへの論点)

この全体構成には以下のエッジケースが存在するため、`04-api.md` / `05-data-model.md` および深掘りで対策を定義する。

1. **Redis `INCR` と DynamoDB 書き込みの並行性による「一時的な連番の歯抜け(ギャップ)」**
   - リクエスト A(`seq=101`)と B(`seq=102`)がほぼ同時に処理された際、B が先に DynamoDB 保存・Publish を終えると、受信クライアントには `100 → 102` と届き、`101` が数ミリ秒遅れて届く(または A が DB エラーで失敗すると `101` が永久欠番になる)。
2. **DB 保存直後の Redis Publish 失敗時のフォールバック**
   - DynamoDB への `PutItem` 成功直後に API タスクがクラッシュすると、DB にはメッセージがあるのに WebSocket 配信が飛ばないケースがある(DynamoDB Streams 側で補完するか、クライアントの同期で吸収するか)。
3. **DynamoDB のホットパーティション対策**
   - `PK: channel_id` にすると、1 チャンネルあたりの書き込み上限は 1,000 WCU(1KB × 1,000件/秒)、読み込み上限は 3,000 RCU。通常のチャットでは十分だが、10 万人チャンネルで全員が一斉に履歴を読み込む(Read スパイク)とスロットリングが起きる可能性がある(キャッシュ層の挟み方)。

### 04. API・プロトコル設計

**04. API・プロトコル設計**

### 1. 通信プロトコルの役割分担

クライアントとサーバー間の通信は、性質に応じて **REST API (HTTPS)** と **WebSocket (WSS)** に明確に分離する。

| 経路 | 対象オペレーション | 分離する理由 |
|---|---|---|
| **REST API (HTTPS)** | ・メッセージ送信 / 編集 / 削除<br>・履歴取得(ページング) / オフライン差分取得<br>・初期同期(未読・チャンネル一覧)<br>・既読位置(`last_read_seq`)の更新<br>・S3 Presigned URL の取得<br>・チャンネル作成 / 参加 / 退出 | ステートレスな ECS タスクで処理でき、HTTP 標準のタイムアウト・リトライ・冪等キー(`client_msg_id`)制御・WAF / レート制限・認証認可をそのまま適用できるため。 |
| **WebSocket (WSS)** | ・新着メッセージ / 編集 / 削除のリアルタイム受信<br>・別端末からの既読位置同期イベント受信<br>・ハートビート(`ping` / `pong`)<br>・プレゼンス購読指定 / 状態変化通知<br>・入力中(`typing`)イベントの送受信 | サーバーからの低遅延 Push 配信と、秒間数万件発生する軽量・揮発性イベント(ハートビート、入力中表示)を低オーバーヘッドで処理するため。 |

---

### 2. REST API エンドポイント設計

#### 2.1 メッセージ操作

##### `POST /v1/channels/{channel_id}/messages` (メッセージ送信)
- **Request Body**:
  ```json
  {
    "client_msg_id": "550e8400-e29b-41d4-a716-446655440000",
    "content": "こんにちは！ <@U12345> 資料を共有します。",
    "attachments": ["file_01HV8..."],
    "thread_parent_seq": null
  }
  ```
- **冪等性制御**:
  - クライアントが生成した UUID (`client_msg_id`) を必須とする。
  - サーバーは ElastiCache で `SET idemp:{channel_id}:{client_msg_id} "PENDING" NX EX 300` を実行。既にキーが存在する場合は採番・DB 書き込みをスキップし、保存済みのレスポンス(`seq` 等)を返すことで通信リトライ時の二重投稿を防ぐ。
- **Response (`200 OK`)**:
  ```json
  {
    "channel_id": "C001",
    "seq": 1042,
    "message_id": "01HV8X9Z...",
    "client_msg_id": "550e8400-e29b-41d4-a716-446655440000",
    "created_at": "2026-11-15T03:50:00.123Z"
  }
  ```

##### `POST /v1/channels/{channel_id}/threads/{parent_seq}/replies` (スレッド返信)
- スレッド内の返信は親チャンネルの `seq` を消費せず、`thread_id = {channel_id}#{parent_seq}` 単位の `reply_seq` を採番して保存する。
- リクエストで `"broadcast_to_channel": true`（「チャンネルにも投稿する」）が指定された場合のみ、スレッド保存に加えて親チャンネル側でも `seq` を採番し、スレッドへの参照メッセージを投稿する。

##### `GET /v1/channels/{channel_id}/messages` (履歴取得・オフライン差分同期)
- **Query Parameters**:
  - `before_seq` (過去方向へのスクロール取得用) または `after_seq` (オフライン復帰時の差分取得用)
  - `limit` (デフォルト 50、最大 100)
- **特徴**: `seq` をソートキーとした DynamoDB `Query` を実行するため、オフセットページングのような後半ページの性能劣化がなく、常に一定の低レイテンシで取得できる。

##### `PATCH /v1/channels/{channel_id}/messages/{seq}` / `DELETE ...` (編集・削除)
- 送信者本人のみ実行可能。削除時は物理削除ではなく論理削除(`is_deleted = true`, `content = ""`)とし、連番(`seq`)の連続性を維持する。

---

#### 2.2 初期同期・既読管理

##### `GET /v1/workspaces/{workspace_id}/sync` (起動時・再接続時の状態同期)
- クライアント起動時や WebSocket 再接続時に呼び出し、参加中チャンネルの最新状態を一括取得する。
- **Response (`200 OK`)**:
  ```json
  {
    "channels": [
      {
        "channel_id": "C001",
        "last_seq": 1050,
        "last_read_seq": 1042,
        "has_unread": true,
        "mention_count": 2
      }
    ]
  }
  ```
- **未読判定ロジック**:
  - `last_seq > last_read_seq` であれば「未読あり（チャンネル名を太字表示）」とし、バッジの数字は `mention_count`（自分宛てのメンション・DM数）を厳密に表示する（Slack 方式）。

##### `POST /v1/channels/{channel_id}/read` (既読位置の更新)
- **Request Body**: `{ "read_seq": 1050 }`
- DynamoDB の `ChannelMemberships` テーブルに対し、`ConditionExpression: last_read_seq < :read_seq` で条件付き更新を行い、古いリクエストによる既読位置の巻き戻りを防ぐ。同時に `mention_count` を `0` にリセットし、同一ユーザーの別端末（PC とスマホ）へ WebSocket (`channel.read_updated`) で既読同期イベントを配信する。

---

#### 2.3 ファイル添付

##### `POST /v1/files/upload-url`
- ファイル名・サイズ・Content-Type を受け取り、`file_id` と **Amazon S3 Presigned URL (PUT用、有効期限 5 分)** を発行する。
- クライアントは S3 へ直接アップロード完了後、メッセージ送信 API の `attachments` に `file_id` を含めて投稿する。

---

### 3. WebSocket プロトコル設計

#### 3.1 接続確立
- `wss://ws.chat.example.com/v1/connect?token={short_lived_ticket}`
- クライアントは事前に REST API で短期接続チケットを取得して接続する（URL クエリに長寿命 JWT を残さないため）。

#### 3.2 Server → Client イベント一覧

| イベント種別 (`type`) | 配信トピック | ペイロード概要 |
|---|---|---|
| `message.created` | `user:{uid}` または `channel:{cid}` | `{ channel_id, seq, message_id, client_msg_id, sender_id, content, attachments, created_at }` |
| `message.updated` | 同上 | `{ channel_id, seq, content, updated_at }` |
| `message.deleted` | 同上 | `{ channel_id, seq, deleted_at }` |
| `thread.reply_created` | `channel:{cid}` / スレッド参加者 | `{ channel_id, parent_seq, reply_seq, sender_id, content, reply_count }` |
| `channel.read_updated` | `user:{uid}` (自分の他端末宛て) | `{ channel_id, last_read_seq, mention_count: 0 }` |
| `presence.changed` | 購読中の Gateway セッション | `{ user_id, status: "online" \| "away" }` |
| `typing.started` | `channel:{cid}` | `{ channel_id, user_id, expires_in_sec: 5 }` |
| `system.reconnect` | 停止対象 Gateway の全接続 | `{ reason: "draining", jitter_max_sec: 30 }` |

#### 3.3 Client → Server フレーム一覧

| イベント種別 (`type`) | 頻度・タイミング | ペイロード概要・サーバー処理 |
|---|---|---|
| `ping` | 30 秒間隔 | `{ ts }` → Gateway は即座に `pong` を返し、内部バッファに `user_id` の生存を記録（数秒おきに ElastiCache の TTL を一括延長） |
| `presence.subscribe` | 画面表示メンバー変更時 | `{ user_ids: ["U01", "U02", ...] }`（最大 100 件/回。表示中ユーザー・DM 相手のプレゼンスのみ購読） |
| `typing.start` | 文字入力中（3 秒スロットル） | `{ channel_id }` → Gateway から ElastiCache Pub/Sub 経由で該当チャンネルへ揮発配信（DB 保存なし） |

---

### 4. クライアント側の順序整列・欠番(ギャップ)・重複排除ロジック

1. **重複排除 (Idempotency)**:
   - 自身が送信したメッセージは、REST API レスポンスと WebSocket の `message.created` の両方で届く。クライアントは `client_msg_id` および `(channel_id, seq)` をキーとして重複を無視する。
2. **順序逆転と欠番(ギャップ)の扱い**:
   - クライアントが `local_last_seq = 100` まで受信済みの状態で、`seq = 102` の WebSocket イベントが先に届いた場合（`seq = 101` を処理中の API タスクが遅延または失敗したケース）：
     1. `seq = 102` をメモリ上の待機バッファに入れ、**最大 300ms** `seq = 101` の到着を待つ。
     2. 300ms 以内に `101` が届けば、`101 → 102` の順で画面に描画する。
     3. 300ms 経過しても届かなければ、`GET /v1/channels/{id}/messages?after_seq=100&limit=5` を呼び出す。DB 上にも `101` が存在しない場合は「採番後の DB 書き込み失敗による永久欠番」と判定し、`101` をスキップして `102` を描画する。

### 05. データモデル設計

**05. データモデル設計**

可読性とアクセスパターンの明確さを重視し、**Amazon DynamoDB** の用途別マルチテーブル構成と **Amazon ElastiCache (Valkey / Redis)** のインメモリデータ構造を定義する。

---

### 1. ER 図・テーブル関連図

```mermaid
erDiagram
    WORKSPACES ||--o{ CHANNELS : "1:N"
    CHANNELS ||--o{ CHANNEL_MEMBERSHIPS : "1:N"
    USERS ||--o{ CHANNEL_MEMBERSHIPS : "1:N"
    CHANNELS ||--o{ MESSAGES : "1:N (PK: channel_id, SK: seq)"
    MESSAGES ||--o{ THREAD_REPLIES : "1:N (PK: channel_id#parent_seq)"
```

---

### 2. Amazon DynamoDB テーブル設計

#### 2.1 `Messages` テーブル(チャンネル・DM のメッセージ本体)

チャンネル単位で厳密な連番(`seq`)順に格納し、履歴ページングとオフライン差分同期(`after_seq`)をすべて単一パーティションへの `Query` で高速に処理する。

| キー / 属性名 | 型 | キー種別 | 説明 |
|---|---|---|---|
| `channel_id` | String | **PK (Partition Key)** | チャンネル ID (例: `C01HV...`) |
| `seq` | Number | **SK (Sort Key)** | チャンネル内連番 (`1, 2, 3, ...`) |
| `message_id` | String | 属性 | グローバル一意な ULID |
| `client_msg_id` | String | 属性 | クライアント生成の冪等キー(UUID) |
| `sender_id` | String | 属性 | 送信者の `user_id` |
| `content` | String | 属性 | メッセージ本文(削除時は空文字) |
| `attachments` | List\<Map\> | 属性 | 添付ファイルのメタデータ一覧(`file_id`, `name`, `size`, `url`) |
| `reply_count` | Number | 属性 | スレッド返信数(スレッド親メッセージの場合のみ更新) |
| `last_reply_at` | String | 属性 | 最終スレッド返信日時(ISO8601) |
| `is_edited` | Boolean | 属性 | 編集済みフラグ |
| `is_deleted` | Boolean | 属性 | 論理削除フラグ(欠番を作らないためレコード自体は残す) |
| `created_at` | String | 属性 | 作成日時(ISO8601) |
| `updated_at` | String | 属性 | 更新日時(ISO8601) |

---

#### 2.2 `ThreadReplies` テーブル(スレッド返信)

スレッドの返信が親チャンネルの連番(`seq`)や未読数を汚染しないよう、別テーブル(別キー空間)に分離する。

| キー / 属性名 | 型 | キー種別 | 説明 |
|---|---|---|---|
| `thread_id` | String | **PK** | `{channel_id}#{parent_seq}` (例: `C01HV...#1042`) |
| `reply_seq` | Number | **SK** | スレッド内連番 (`1, 2, 3, ...`) |
| `reply_id` | String | 属性 | ULID |
| `client_msg_id` | String | 属性 | クライアント生成の冪等キー |
| `sender_id` | String | 属性 | 送信者の `user_id` |
| `content` | String | 属性 | 返信本文 |
| `broadcast_to_channel` | Boolean | 属性 | 「チャンネルにも投稿する」が選択されたか |
| `created_at` | String | 属性 | 作成日時 |

- **親メッセージの更新**: スレッド返信時は、`ThreadReplies` への `PutItem` と合わせて、親の `Messages` テーブル(`PK=channel_id, SK=parent_seq`)の `reply_count` を `ADD reply_count :inc` でインクリメントする。

---

#### 2.3 `Channels` テーブル(チャンネルメタデータ・最新連番)

| キー / 属性名 | 型 | キー種別 | 説明 |
|---|---|---|---|
| `workspace_id` | String | **PK** | ワークスペース ID |
| `channel_id` | String | **SK** (兼 GSI1 PK) | チャンネル ID |
| `name` | String | 属性 | チャンネル名 |
| `type` | String | 属性 | `public` / `private` / `dm` / `group_dm` |
| `member_count` | Number | 属性 | 参加メンバー数 |
| `is_large_channel` | Boolean | 属性 | 大規模チャンネルフラグ(例: `member_count >= 500` で `true`。ファンアウト方式の分岐に使用) |
| `last_seq` | Number | 属性 | チャンネルの最新メッセージ連番(DynamoDB Streams または送信時に更新) |
| `last_message_at` | String | 属性 | 最終投稿日時 |

---

#### 2.4 `ChannelMemberships` テーブル(所属・既読位置・通知設定)

「ユーザーが参加しているチャンネル一覧と未読状態の取得」と「チャンネルに参加しているメンバー一覧の取得」の双方向アクセスに対応する。

| キー / 属性名 | 型 | キー種別 | 説明 |
|---|---|---|---|
| `user_id` | String | **PK** (兼 GSI1 SK) | ユーザー ID |
| `channel_id` | String | **SK** (兼 GSI1 PK) | チャンネル ID |
| `workspace_id` | String | 属性 | ワークスペース ID |
| `last_read_seq` | Number | 属性 | そのユーザーが最後に読んだメッセージの `seq` |
| `mention_count` | Number | 属性 | 未読の自分宛てメンション・DM 数(バッジ表示用) |
| `notification_pref` | String | 属性 | `all` / `mentions` / `none` |
| `joined_at` | String | 属性 | 参加日時 |

- **ベーステーブル (`PK: user_id, SK: channel_id`)**:
  - アプリ起動時の `GET /sync` で、自分が参加している全チャンネルの `last_read_seq` と `mention_count` を 1 回の `Query` で高速に取得する。
- **GSI1 `ChannelMembersIndex` (`PK: channel_id, SK: user_id`)**:
  - チャンネルのメンバー一覧取得、および小〜中規模チャンネルでのファンアウト対象ユーザーの特定に使用する。

---

### 3. Amazon ElastiCache (Valkey / Redis Cluster) のデータ設計

高頻度な連番採番、冪等性チェック、プレゼンス、Pub/Sub ルーティングをインメモリで処理する。

| 用途 | キーパターン | 型 / コマンド | TTL | 説明 |
|---|---|---|---|---|
| **チャンネル連番採番** | `channel:{channel_id}:seq` | String (`INCR`) | なし(永続) | メッセージ送信時にアトミックに `+1` する。キャッシュミス時は DynamoDB `Messages` の最大 `seq` を取得し Lua スクリプトで初期化する。 |
| **スレッド連番採番** | `thread:{channel_id}:{parent_seq}:seq` | String (`INCR`) | 7 日 | スレッド返信の連番採番。キャッシュミス時は `ThreadReplies` の最大 `reply_seq` から復旧。 |
| **送信の冪等キー** | `idemp:{channel_id}:{client_msg_id}` | String (`SET NX`) | 5 分 | 二重送信防止。値として採番済みの `seq` を保持。 |
| **プレゼンス状態** | `presence:{user_id}` | Hash / String | **60 秒** | Gateway が 30 秒ごとのハートビートを受けて TTL を延長。切れたら自動的にオフライン扱いになる。 |
| **チャンネルメンバーキャッシュ** | `channel:{channel_id}:members` | Set (`SMEMBERS`) | 10 分 | 小〜中規模チャンネルのファンアウト時に毎回 DynamoDB GSI を引かないためのキャッシュ。 |
| **Pub/Sub (ユーザー宛て)** | `user:{user_id}` | Sharded Pub/Sub (`SPUBLISH`) | - | DM、小規模チャンネル配信、他端末への既読同期イベント用。 |
| **Pub/Sub (チャンネル宛て)** | `channel:{channel_id}` | Sharded Pub/Sub (`SPUBLISH`) | - | 中〜大規模チャンネルのブロードキャスト、および `typing.started` 配信用。 |

### Deep Dive: 大規模接続・ファンアウトと障害耐性

**Deep Dive: 大規模接続・ファンアウトと障害耐性**

基本設計([03-high-level.md](realtime-collab-chat.md), [04-api.md](realtime-collab-chat.md), [05-data-model.md](realtime-collab-chat.md))をベースに、本番運用時にボトルネックや単一障害点になり得る **3 つの限界シナリオ** とその対策を具体化する。

---

### 1. 10 万人チャンネルのファンアウトと DynamoDB ホットパーティション対策

#### 1.1 課題：DynamoDB の物理パーティション上限
`Messages` テーブルは `PK = channel_id` としているため、1 つのチャンネルに対する読み書きは DynamoDB の単一物理パーティションに集中する。
- **Read 上限 (3,000 RCU)**: 10 万人の全社告知チャンネルに投稿があり、通知を見た 3 万人が数秒以内にチャンネルを開くと、履歴取得 `Query` が秒間 1 万回以上発生し `ProvisionedThroughputExceededException` でスロットリングする。
- **Write 上限 (1,000 WCU)**: 告知に対して数千人が一斉に親チャンネルへ返信すると、1,000 WCU (1KB × 1,000件/秒) の上限に達する。

#### 1.2 対策：最新メッセージキャッシュ + Singleflight + レート制限

```mermaid
flowchart TD
    Client["Client 群 (数万人が一斉にチャンネルを開く)"]
    API["Chat API (ECS)"]
    SF["Singleflight (同一プロセス内リクエスト統合)"]
    RedisCache["ElastiCache: Sorted Set (直近 50 件キャッシュ)"]
    DDB["DynamoDB: Messages テーブル (PK: channel_id)"]

    Client -->|"GET /channels/{id}/messages (limit=50)"| API
    API -->|"1. ZREVRANGE (最新50件取得)"| RedisCache
    RedisCache -.->|"Cache Hit (99%以上を吸収)"| API
    RedisCache -.->|"Cache Miss"| SF
    SF -->|"2. 同時1リクエストのみ Query"| DDB
    DDB -->|"3. 取得結果を ZADD でキャッシュ"| RedisCache
```

1. **Read 対策①：ElastiCache (Sorted Set) による直近 50 件キャッシュ**
   - キー `channel:{channel_id}:recent_msgs` (Sorted Set、スコア = `seq`、メンバー = メッセージ JSON) に最新 50 件を保持する。
   - メッセージ投稿時(または非同期ワーカー)に `ZADD` と `ZREMRANGEBYRANK ... 0 -51` を実行して常に最新 50 件に保つ。
   - チャンネルを開いた直後の初回履歴取得(`before_seq` 指定なし、`limit=50`)は **100% ElastiCache から応答**し、DynamoDB の RCU を消費しない(過去ログを遡ってスクロールした人だけが DynamoDB にアクセスする)。
2. **Read 対策②：Request Coalescing (Singleflight)**
   - キャッシュミス時(または Redis 再起動直後)に数千リクエストが同時に DynamoDB へ貫通(Cache Stampede)するのを防ぐため、API コンテナ内で同一 `channel_id` への DB クエリを 1 つに束ねる Singleflight パターンを適用する。
3. **Write 対策：大規模チャンネルの投稿制御とスレッド誘導**
   - 秒間 1,000 件流れるチャットは人間の目で追えず UX としても破綻するため、`is_large_channel = true` (例: 500 人以上) のチャンネルには以下を適用する。
     - **チャンネル単位の Token Bucket レート制限**: ElastiCache 上で親チャンネルへの投稿を最大 `50 msg/秒` に制限する。
     - **スレッド / アナウンスモードの活用**: 告知に対する反応はスレッド返信(`ThreadReplies` テーブルの別パーティション `PK = {channel_id}#{parent_seq}` に分散される)へ誘導する。

---

### 2. WebSocket Gateway 停止時の Thundering Herd(再接続ストーム)対策

#### 2.1 課題：1 タスク停止 ＝ 約 37,500 接続の同時切断
ピーク 150 万接続を 40 台の ECS Fargate タスクで処理する場合、1 タスクあたり **約 37,500 接続** を終端している。
タスクの停止時に 37,500 クライアントが一斉に再接続と `GET /v1/workspaces/{id}/sync` (DynamoDB `ChannelMemberships` の全件 Query) を実行すると、ALB の TLS ハンドシェイクと DynamoDB が連鎖的に過負荷に陥る。

#### 2.2 対策：計画停止の段階的 Draining と突発切断時の軽量 Resume

```mermaid
sequenceDiagram
    autonumber
    participant ECS as "ECS Control Plane"
    participant GW1 as "停止対象 Gateway (Task 1)"
    participant Client as "Client (37,500 接続)"
    participant GW2 as "稼働中 Gateway (Task 2〜40)"
    participant API as "Chat API"

    Note over ECS,GW2: 【ケースA: 計画停止 (デプロイ / スケールイン)】
    ECS->>GW1: SIGTERM 送信 (stopTimeout = 90s)
    GW1->>GW1: ヘルスチェック失敗を返し ALB 新規流入を停止
    GW1-->>Client: system.reconnect { jitter_max_sec: 45 }
    Client->>Client: 0〜45 秒のランダム待機 (秒間約 830 接続に平準化)
    Client->>GW2: 新規 WebSocket 接続 (last_seen_at < 60s のため /sync は呼ばない)

    Note over ECS,GW2: 【ケースB: 突発クラッシュ (OOM / AZ障害)】
    GW1--xClient: TCP 切断検知
    Client->>Client: 初回 Jitter (1〜15 秒) + Exponential Backoff 待機
    Client->>GW2: 再接続確立
    alt 切断時間が 60 秒未満
        Client->>GW2: 現在開いているチャンネルのみ after_seq で差分確認
    else 切断時間が 60 秒以上
        Client->>API: GET /v1/workspaces/{id}/sync で全チャンネル同期
    end
```

1. **計画停止(デプロイ・スケールイン時)**
   - ECS タスク定義の `stopTimeout` を **90 秒** に設定する。
   - `SIGTERM` を受け取った Gateway は、まず ALB ヘルスチェックに `503` を返して新規接続の流入を止めた上で、保持している 37,500 接続に対して `system.reconnect { jitter_max_sec: 45 }` フレームを送信する。
   - クライアントは旧接続を維持しながら裏で `0〜45 秒` のランダム待機後に新しい Gateway タスクへ接続を切り替える(秒間約 830 接続に平準化され、メッセージの取りこぼし時間もゼロになる)。
2. **突発クラッシュ(OOM・タスク異常終了時)**
   - **初回 Jitter の強制**: クライアントは予期せぬ切断を検知した際、即座(0 秒)に再接続せず、必ず **初回から 1〜15 秒のランダム Jitter** を入れて再接続を試行する。
   - **短時間切断時の `/sync` スキップ(軽量 Resume)**:
     - 切断から再接続完了までの時間が **60 秒未満** の場合、全参加チャンネルを走査する重い `GET /sync` API は呼び出さない。
     - 代わりに「現在画面で開いているアクティブなチャンネル」のみ `GET /messages?after_seq={local_last_seq}` を呼び出し、裏のチャンネルは新着イベントが来た時点またはチャンネルを開いた時点で遅延同期する。

---

### 3. Redis 採番・DB 保存後のクラッシュによる「配信ロスト」対策

#### 3.1 課題：デュアルライトの隙間でのプロセスクラッシュ
Chat API は `① Redis INCR` → `② DynamoDB PutItem` → `③ Redis SPUBLISH` の順で実行する。

| クラッシュ発生箇所 | 起きる事象 | 影響と既存の挙動 |
|---|---|---|
| **① の直後 (② の前)** | `seq=1042` が採番されたが DB には書かれない(永久欠番) | 後続の `1043` が届いた際、クライアントが 300ms 待機後に API 確認して `1042` をスキップするため**解決済み**。 |
| **② の直後 (③ の前)** | **DynamoDB には `seq=1042` が保存されたが、Redis `SPUBLISH` が実行されない** | 次の発言(`1043`)が来るまで、オンライン中の誰の画面にも `1042` が表示されない(**会話の最後の 1 通だとずっと気づけない**)。 |
| **Redis フェイルオーバー時** | `channel:{id}:seq` キーが消失 / 古いレプリカに昇格して連番が巻き戻る | 既存の `seq` を再採番してしまい、メッセージ上書きや順序崩壊が起きる。 |

#### 3.2 対策①：DynamoDB Streams による配信補完(Fast Path + Safety Net Path)

API からの直接 Publish(Fast Path: 数十ms)の低遅延を維持しつつ、DynamoDB Streams ワーカーを「確実なセーフティネット」として併用する。

```mermaid
sequenceDiagram
    autonumber
    participant API as "Chat API"
    participant DDB as "DynamoDB (Messages)"
    participant Stream as "DynamoDB Streams + Lambda"
    participant Redis as "ElastiCache (Pub/Sub)"
    participant Client as "受信 Client"

    API->>DDB: PutItem (seq=1042)
    par Fast Path (通常時: ~20ms)
        API--xRedis: SPUBLISH 前に API クラッシュ！
    and Safety Net Path (常時稼働: ~300ms 後)
        DDB->>Stream: INSERT イベント発火 (seq=1042)
        Stream->>Redis: SPUBLISH (message.created, seq=1042)
        Redis-->>Client: WebSocket 配信 (seq=1042)
    end
    Note over Client: 通常時は Fast Path で先に受信し、<br/>300ms 後に届く Streams 分は (channel_id, seq) で重複破棄。<br/>API クラッシュ時は Safety Net Path で 300ms 後に確実に届く！
```

- **仕組み**:
  - 通常チャンネルのメッセージは、① **Chat API からの直接 `SPUBLISH` (Fast Path)** と、② **DynamoDB Streams ワーカーからの `SPUBLISH` (Safety Net Path)** の両方から配信(または Streams からは軽量な `channel.seq_hint { channel_id, seq }` を配信)する。
  - 正常時は Fast Path が 20〜50ms でクライアントに届き、数百ms 遅れて届く Safety Net Path のイベントはクライアント側の `(channel_id, seq)` 重複排除ロジックで自動的に破棄される。
  - 万が一 API が `PutItem` 直後にクラッシュしても、数百ms 後に DynamoDB Streams から確実に配信されるため、Outbox パターンと同等の信頼性と直接 Publish の低遅延を両立できる。

#### 3.3 対策②：Redis キャッシュミス / フェイルオーバー時の安全な連番復旧

- **問題**: Redis 上で `channel:{id}:seq` が消失した際、単純に `INCR` すると `1` に戻ってしまう。
- **解決策**:
  1. Chat API は単なる `INCR` ではなく、`EXISTS` 確認付きの Lua スクリプト(`if redis.call('EXISTS', KEYS[1]) == 1 then return redis.call('INCR', KEYS[1]) else return -1 end`)を実行する。
  2. `-1` (キー未初期化) が返った場合、API は DynamoDB `Messages` テーブルに対して `PK = channel_id, ScanIndexForward = false, Limit = 1, ConsistentRead = true` (強整合性読み込み) を実行し、永続化済みの最大 `seq` (例: `1042`) を取得する。
  3. Redis に対して `SET channel:{id}:seq 1042 NX` で初期化した上で、再度採番スクリプトを実行する。
  4. さらに安全層として、DynamoDB への `PutItem` 時には常に `ConditionExpression: attribute_not_exists(seq)` を付与し、万が一古い連番が採番された場合でも既存メッセージの上書きを DB レベルで拒否する(条件エラー時は Redis のカウンタを再同期してリトライする)。
