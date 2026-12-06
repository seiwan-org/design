---
type: Quiz Facts
status: recorded
quiz: queue-notification-problem
---

# 問題:通知配信システムの設計(キュー中級〜上級) で聞いた事実

## 聞かれた事実

**AWS: at-least-once をサポートするサービス**

### 1. Amazon SQS(Simple Queue Service)

フルマネージドのメッセージキュー。キューは2種類。

#### SQS Standard

- スループット: ほぼ無制限
- 配信: **at-least-once**(まれに重複する)
- 順序: **ベストエフォート**(順序は保証されない)
- 用途: 順序不要・大量・スケール優先

#### SQS FIFO

- 順序: **メッセージグループ(`MessageGroupId`)内でFIFO**。異なるグループは並列処理される(ユーザー単位の順序保証なら `MessageGroupId = userId`)
- 重複排除: `MessageDeduplicationId`(またはコンテンツベース)で**5分間**の重複送信を排除 → 送信側の重複を防ぐ
- スループット: 既定でAPIアクションあたり300メッセージ/秒(バッチで3,000/秒)。**高スループットモード**で大幅に拡張可能(リージョンにより上限が異なる)
- 注意: 「exactly-once processing」と説明されるが、**可視性タイムアウト超過などで再配信されうる**ため、コンシューマ側の冪等性は引き続き必要
- 同一グループでメッセージが失敗し続けると、そのグループ内の後続が止まる(グループ単位のHead-of-line blocking)

#### at-least-once の仕組み

- `ReceiveMessage` で取得 → **可視性タイムアウト**(既定30秒、最大12時間)の間、他コンシューマから見えなくなる
- 処理後に `DeleteMessage`。削除されなければタイムアウト後に再び見える → **at-least-once**
- ロングポーリング(`WaitTimeSeconds` 最大20秒)でコスト・空ポーリング削減
- 処理が長い場合は `ChangeMessageVisibility` で延長

#### 重要機能

| 機能 | 内容 |
|---|---|
| **DLQ** | 別のSQSキューをDLQとして指定。`maxReceiveCount` 超過で移動。標準キューのDLQは標準、FIFOのDLQはFIFOにする |
| **DLQ Redrive** | DLQからソースキューへコンソール/APIで再投入 |
| 遅延キュー / メッセージタイマー | 最大15分の配信遅延(リトライの待機に利用) |
| 保持期間 | 既定4日(1分〜14日) |
| メッセージサイズ | 最大256KB(拡張クライアントでS3利用可。近年さらに拡大されているため要確認) |
| 暗号化 | SSE-SQS / SSE-KMS |
| バッチ | 送信・受信・削除は最大10件/リクエスト |

#### 設計上の注意

- **優先度機能なし** → urgent / bulk のキューを分ける
- 遅延リトライは可視性タイムアウト延長や遅延キューで実装(指数バックオフはコンシューマが `ChangeMessageVisibility` で制御)
- Lambdaイベントソースマッピングと組み合わせる場合、バッチ内の部分失敗は `ReportBatchItemFailures` で個別に返す(全バッチ再処理を避ける)

---

### 2. Amazon SNS(Simple Notification Service)

Pub/Sub型のファンアウトサービス。

- **標準トピック**: at-least-once 配信、順序保証なし
- **FIFOトピック**: メッセージグループ内の順序保証+重複排除。サブスクライバは主にSQS FIFO(近年SQS標準も可)
- サブスクライバ: SQS / Lambda / HTTP(S) / Email / SMS / モバイルプッシュ(APNs, FCM)など
- **サブスクリプションごとの配信リトライポリシー**と**DLQ**(SQS)を設定可能
- フィルタポリシー(メッセージ属性・本文)で宛先を絞れる
- 定番パターン: **SNS → 複数のSQS(ファンアウト)**。チャネルごとにキューを分離でき、遅いチャネルが他へ影響しない
- 注意: SNS自体は個別の遅延リトライ制御が限定的。バッファとして**SQSを間に挟む**のが一般的

---

### 3. Amazon Kinesis Data Streams

**ストリーム型**(ログ)サービス。

#### 基本

- **シャード**単位でスケール(1シャードあたり書き込み 1MB/秒・1,000件/秒、読み取り 2MB/秒)。オンデマンドモード(自動スケール)/プロビジョンドモード
- 順序: **同一シャード内**のみ保証。パーティションキー(例: userId)のハッシュでシャードが決まる
- 保持期間: 既定24時間、最大365日。保持期間内はリプレイ可能
- 複数コンシューマ: 共有スループットまたは**拡張ファンアウト**(コンシューマごとに専用スループット)

#### at-least-once の仕組み

- コンシューマ(KCL)が**チェックポイント**を保存(DynamoDBに保存)
- チェックポイント前にクラッシュすると再読み込み → **at-least-once**。プロデューサのリトライでも重複が発生しうる
- Lambda連携では、失敗時にバッチ全体が(期限まで)再試行され、そのシャードが詰まる。`BisectBatchOnFunctionError`、最大リトライ回数、失敗時の宛先(SQS/SNS)を設定して制御

#### 制約

- 個別メッセージのACK・DLQ機能はなく、失敗時の退避は自前(またはLambdaのOn-failure destination)
- 並列度の上限 = シャード数(Lambdaは並列化係数で1シャードあたり最大10まで拡張可能だが、同一パーティションキーの順序は保たれる)

---

### 4. Amazon MSK(Managed Streaming for Apache Kafka)

マネージドKafka。Kafkaエコシステム(Connect, Streams等)を使いたい場合。

- 配信保証: コンシューマのオフセットコミット次第で **at-least-once**(処理後にコミット)
- 冪等プロデューサ+トランザクションで、Kafka内の処理についてはexactly-onceも可能(外部システムへの副作用は別途冪等性が必要)
- 順序: パーティション内。DLQはアプリ側でDLQトピックを作って実装
- MSK Serverless / Provisioned を選択可能

---

### 5. Amazon EventBridge

イベントバス型のサーバーレスルーティング。

- 配信: **at-least-once**
- ターゲットへの配信失敗時、**最大24時間・最大185回**(既定。調整可)までバックオフ付きでリトライ
- **DLQ(SQS)**をターゲットごとに設定可能
- イベントパターンによるルール・フィルタ、スケジュール、アーカイブ/リプレイ、API宛先、パイプ(Pipes)に対応
- 通知配信のキューというよりは、イベントのルーティング用。順序保証なし

---

### 6. Amazon MQ

ActiveMQ / RabbitMQ互換のマネージドブローカー。

- AMQP / MQTT / JMS / STOMPなど標準プロトコル対応(既存アプリの移行用途)
- 配信保証は**コンシューマACK方式で at-least-once**(未ACKは再配信)
- DLQ(ActiveMQのDLQ、RabbitMQのDead Letter Exchange)や優先度キュー(RabbitMQ/ActiveMQの優先度)も使える
- 新規設計ではSQS/SNSが優先され、Amazon MQは互換性重視のときに選ぶ

---

### 補足: Lambdaの非同期呼び出し

- Lambdaの非同期呼び出し(SNS/EventBridgeトリガーなど)は**at-least-once**。失敗時は既定で2回リトライ
- 失敗時の宛先(Destination)またはDLQ(SQS/SNS)を設定可能
- ハンドラは冪等に作ること

---

### 使い分け早見表

| 用途 | 推奨 |
|---|---|
| 大量・順序不要・シンプル | SQS Standard |
| ユーザー単位の順序保証+重複排除 | SQS FIFO(`MessageGroupId=userId`) |
| チャネル別のファンアウト | SNS → SQS(チャネルごとのキュー) |
| 超高スループット・リプレイ | Kinesis Data Streams / MSK |
| イベントのルーティング | EventBridge |
| 既存ActiveMQ/RabbitMQの移行 | Amazon MQ |

### 参考

- SQS: https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/
- SNS: https://docs.aws.amazon.com/sns/
- Kinesis: https://docs.aws.amazon.com/streams/latest/dev/
- MSK: https://docs.aws.amazon.com/msk/
- EventBridge: https://docs.aws.amazon.com/eventbridge/
- Amazon MQ: https://docs.aws.amazon.com/amazon-mq/

**Azure: at-least-once をサポートするサービス**

### 1. Azure Service Bus

エンタープライズ向けのフルマネージドメッセージブローカー。通知基盤のキューとして第一候補。

#### 基本

- エンティティ: **Queue**(1対1)、**Topic + Subscription**(1対多、サブスクリプションごとにフィルタ可能)
- プロトコル: AMQP 1.0 / HTTPS
- SKU: Standard(従量、メッセージ最大256KB)/ Premium(専有リソース、最大100MB、VNet・Private Link、安定したレイテンシ)

#### at-least-once の仕組み

- 受信モードは2種類
  - **PeekLock(既定)**: 受信するとメッセージがロックされ、`Complete` で削除。ロック期間内に完了しなければ再配信 → **at-least-once**
  - ReceiveAndDelete: 受信時点で削除 → at-most-once(失敗時は消失)
- 主なAPI: `Complete`(削除)/ `Abandon`(即再配信)/ `DeadLetter`(DLQへ)/ `Defer`(後で取り出す)
- ロック期間(LockDuration): 既定1分、最大5分。処理が長いと重複配信の原因になるので、ロック更新(自動更新)を使う

#### 重要機能

| 機能 | 内容 |
|---|---|
| **DLQ** | エンティティごとに組み込み(`/$deadletterqueue`)。MaxDeliveryCount(既定10)超過、TTL期限切れ、アプリからの明示送信で移動 |
| **セッション** | `SessionId` が同じメッセージは**FIFO**で、同時に1コンシューマのみが処理。ユーザー単位の順序保証に使える |
| **重複検出** | `MessageId` で一定期間(既定10分〜最大7日)内の重複送信を排除。送信側リトライによる重複を防ぐ |
| スケジュール送信 | 指定時刻に配信(遅延リトライ、予約通知) |
| TTL | メッセージ有効期限。期限切れはDLQへ移動可能 |
| トランザクション | 複数操作(受信完了+送信)をアトミックに |
| 自動転送(Auto-forward) | キュー/サブスクリプション間の連結 |

#### 設計上の注意

- 順序が必要な場合、セッション単位で並列化する(セッション数 ≒ 並列度の上限)
- 組み込みの**優先度機能はない**。緊急/通常はキューを分ける
- リトライ待機(バックオフ)は自前実装が基本。スケジュール送信で再投入するか、Abandon後に再取得
- 「重複検出」は送信側の重複を防ぐだけ。受信側の再配信による重複は**冪等処理**が必要

---

### 2. Azure Storage Queue

Azure Storage アカウント内のシンプルで安価なキュー。

#### 基本

- メッセージ最大**64KB**、キューあたりの容量はストレージアカウント上限まで(実質大容量)
- REST API(HTTP/HTTPS)。AMQPなどのプロトコルは使わない
- TTL: 既定7日(無期限も指定可)

#### at-least-once の仕組み

- `Get Messages` で取得すると**可視性タイムアウト**(既定30秒、最大7日)の間、他のコンシューマから見えなくなる
- 処理後に `Delete Message` しないとタイムアウト後に再表示 → **at-least-once**
- `DequeueCount` が取得でき、リトライ回数を判断できる

#### 制約

- **順序保証なし**(おおむねFIFOだが保証されない)
- **DLQなし**: DequeueCountを見て自前で別キュー(poison queue)へ移動する。Azure Functionsのキュートリガーは `<name>-poison` に自動で移す
- 重複検出、セッション、トピックなし
- 通知基盤では、順序要件がない大量バルク通知やジョブキューに向く

---

### 3. Azure Event Hubs

大量イベントを取り込む**ストリーム型**のサービス(Kafka互換エンドポイントあり)。

#### 基本

- **パーティション**に分かれたログに追記。メッセージは削除されず、**保持期間**(Standard: 最大7日 / Premium・Dedicated: 最大90日)内なら再読み込み可能
- **コンシューマグループ**ごとに独立してオフセットを持つ
- 順序: **同一パーティション内**のみ保証。パーティションキー(例: userId)で同一パーティションに寄せる

#### at-least-once の仕組み

- コンシューマは**チェックポイント**(オフセット)を保存(通常はBlob Storage)
- 処理済み〜チェックポイント保存前にクラッシュすると、その区間が再読み込みされる → **at-least-once**
- 公式SDKのEventProcessorがパーティション割り当て(負荷分散)とチェックポイントを担当

#### 制約

- **個別メッセージのACK・DLQ・遅延リトライはない**。失敗メッセージのスキップや退避、リトライは自前実装(別Hub/キューへの再送など)
- 1件の失敗でそのパーティションが止まる(Head-of-line blocking)ため、設計上の工夫が必要
- 並列度の上限 = パーティション数
- 通知基盤では、取り込み口(イベント集約)や、後段のキューへ振り分けるルーターとして使うのが現実的

---

### 4. Azure Event Grid

イベント駆動のルーティングサービス(Pub/Sub)。

- 配信保証: **at-least-once**
- 失敗時はエクスポネンシャルバックオフでリトライ(最大24時間 / 最大試行回数を設定可)
- 配信できなかったイベントは**Blob Storageにデッドレター**として保存可能
- サブスクライバ側は**Webhook / Functions / Service Bus / Event Hubs / Storage Queue** など
- 用途: Azureリソースイベント(Blob作成など)の通知、サービス間疎結合。高スループットな通知配信のキューには不向き(個別の取得制御・順序保証がない)
- Event Grid Namespace(新しいモデル)では、**pull配信(キューのような取得・ACK・リリース・Reject)**やMQTTブローカーもサポートされる

---

### 使い分け早見表

| 用途 | 推奨 |
|---|---|
| ユーザー単位の順序保証+DLQ+リトライ | Service Bus(セッション) |
| 順序不要・安価・大量のジョブ | Storage Queue |
| 超高スループットの取り込み・再処理 | Event Hubs |
| Azureイベントの通知・疎結合 | Event Grid |

### 参考

- Service Bus: https://learn.microsoft.com/azure/service-bus-messaging/
- Storage Queue: https://learn.microsoft.com/azure/storage/queues/
- Event Hubs: https://learn.microsoft.com/azure/event-hubs/
- Event Grid: https://learn.microsoft.com/azure/event-grid/

**at-least-once をサポートするAzure・AWSのメッセージングサービス**

問題: [queue-notification-problem.md](queue-notification-problem.md)

- [azure.md](queue-notification-problem-facts.md) … Azureのサービス詳細
- [aws.md](queue-notification-problem-facts.md) … AWSのサービス詳細

### at-least-once とは

- メッセージは**最低1回**は配信される。失敗やタイムアウト時は再配信されるので、**重複して届く可能性がある**
- 仕組みは共通: 「受信 → 処理 → **ACK(削除/チェックポイント)**」。ACKが届く前にコンシューマが落ちたり、可視性タイムアウト/ロックが切れると再配信される
- したがって**コンシューマ側は冪等に作る**のが前提(exactly-onceの代替は「at-least-once + 冪等性」)
- 対比: at-most-once(ACK先行で、失敗時は消失)、exactly-once(ブローカー内のみ成立するなど条件付き)

### 全体比較

| 分類 | Azure | AWS | 特徴 |
|---|---|---|---|
| キュー(メッセージブローカー) | Service Bus Queue | SQS Standard / FIFO | 1メッセージ=1コンシューマ、個別ACK、DLQ、リトライ |
| Pub/Sub(ファンアウト) | Service Bus Topic | SNS(+SQS) | 1メッセージを複数サブスクライバに配信 |
| シンプルなキュー | Storage Queue | SQS Standard | 安価・大容量、機能は少なめ |
| ストリーム(ログ型) | Event Hubs | Kinesis Data Streams / MSK | パーティション順序、オフセット管理、リプレイ可能 |
| イベントルーティング | Event Grid | EventBridge | イベント通知、リトライ+DLQ |
| 互換ブローカー | (Service Bus: AMQP) | Amazon MQ | ActiveMQ/RabbitMQ互換 |

### 機能比較(キュー系・ストリーム系の主要サービス)

| 項目 | Service Bus | Storage Queue | Event Hubs | SQS Standard | SQS FIFO | Kinesis |
|---|---|---|---|---|---|---|
| 配信保証 | at-least-once(PeekLock) | at-least-once | at-least-once | at-least-once | FIFOで重複排除(処理は実質at-least-once) | at-least-once |
| 順序 | セッションでFIFO | 保証なし(おおむねFIFO) | パーティション内 | ベストエフォート | メッセージグループ内 | シャード内 |
| 個別ACK | あり | あり(削除) | なし(チェックポイント) | あり(削除) | あり(削除) | なし(チェックポイント) |
| DLQ | 標準装備 | なし(ポイズンキューを自作) | なし | あり(設定) | あり(設定) | なし(自作) |
| 重複排除 | あり(MessageId) | なし | なし | なし | あり(5分) | なし |
| リプレイ | 不可 | 不可 | 可(保持期間内) | 不可 | 不可 | 可(保持期間内) |

### 通知配信問題との対応(目安)

| 要件 | 使えそうな機能 |
|---|---|
| 同一ユーザー内の順序 | Service Bus セッション(SessionId=userId)、SQS FIFO(MessageGroupId=userId)、Event Hubs/Kinesis(パーティションキー=userId) |
| 失敗し続けるメッセージの隔離 | Service Bus DLQ(MaxDeliveryCount)、SQS DLQ(maxReceiveCount) |
| 重複抑制 | Service Bus 重複検出、SQS FIFO 重複排除、いずれもコンシューマ側冪等性が別途必要 |
| チャネル別の分離(HoL回避) | チャネルごとにキュー/サブスクリプションを分ける(Topic+フィルタ、SNS+SQS) |
| 緊急通知の優先 | 優先度キューは未サポートが基本。**キューを分ける**(urgent / bulk)のが定石 |

> 注: クォータや上限値はリージョン・SKU・時期で変わる。設計時は必ず公式ドキュメントで確認すること。
