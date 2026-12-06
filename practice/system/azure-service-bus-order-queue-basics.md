---
authors: [seiwan]
created: 2026-11-26
updated: 2026-12-06
focus: Azure Service Bus
---

# 注文処理キューの基本設計

## 状況

EC サイトの「注文確定」処理を非同期化したい。

- **送信側アプリ**(注文 API)は、注文を受け付けたらメッセージを送って、すぐに「受付完了」を返す
- **ワーカー**(複数台)はメッセージを受け取り、**在庫 DB** の引き当てと **決済サービス** の呼び出しをする
- 1件の処理は通常 2〜5 秒。セール時は注文数が平常時の約10倍になる
- 1メッセージは注文 ID と明細を含む JSON で、数 KB 程度

```mermaid
flowchart LR
    API[送信側アプリ<br/>注文 API] -->|送信| SB[(Service Bus)]
    SB -->|受信| W1[ワーカー]
    SB -->|受信| W2[ワーカー]
    W1 --> DB[(在庫 DB)]
    W1 --> PAY[決済サービス]
```

運用上、次のことが分かっている。

1. ワーカーは、デプロイやスケールインで処理の途中で落ちることがある
2. まれに、明細が壊れた注文データが混ざる。このメッセージはどのワーカーで何度処理しても例外になる
3. 1件の注文を2回処理すると、二重決済になってしまう

<details><summary>参考: Azure Service Bus の資料</summary>

Azure Service Bus は、注文のメッセージを預かり、ワーカーが受け取るまで保持する。

### 機能マップ

#### 基本

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| キュー | 1対1、競合コンシューマー、負荷平準化 | [01](azure-service-bus-order-queue-basics.md) |
| トピック/サブスクリプション | 1対多(Pub/Sub)、サブスクリプションごとの独立した配信 | - |
| フィルターとアクション | SQL / 相関フィルター、サブスクリプションルール | - |
| 受信モード | Peek-Lock と Receive-and-Delete、ロック期間とロックの更新 | [01](azure-service-bus-order-queue-basics.md) |
| メッセージの処理結果(Settlement) | Complete / Abandon / Dead-letter / Defer | - |
| 配信不能キュー(DLQ) | 最大配信回数、TTL 切れ、再投入の運用 | [01](azure-service-bus-order-queue-basics.md) |
| TTL / 有効期限 | メッセージの有効期限と、期限切れ時の DLQ 移動 | - |

#### 高度な機能

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| セッション | FIFO、順序保証、セッション状態、要求-応答パターン | - |
| 重複検出 | 送信側の再試行による重複、検出期間 | - |
| スケジュール配信 | 指定した時刻に処理させる | - |
| 遅延(Deferral) | 受信したが今は処理できないメッセージを後回しにする | - |
| トランザクション | 受信→送信→完了を1つのアトミックな処理にする | - |
| 自動転送(Auto-forwarding) | エンティティの連結、ファンアウト | - |
| アイドル時の自動削除 | 一時的なエンティティの後片付け | - |
| バッチ削除 | 不要メッセージの一括削除 | - |

#### 性能・制限

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| Tier(Basic / Standard / Premium) | 機能差、共有か専用か、課金モデル | - |
| Messaging Unit(Premium) | サイジング、オートスケール | - |
| パーティション | スループット、Tier による違い | - |
| 大きいメッセージ | Standard 256 KB / Premium 100 MB、Claim Check パターン | - |
| プリフェッチとバッチ処理 | スループットとロック期限切れのトレードオフ | - |
| スロットリング | クォータ超過時の挙動 | - |

#### 運用・セキュリティ・DR

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| 認証・認可 | SAS、Entra ID RBAC、マネージド ID | - |
| ネットワーク | IP ファイアウォール、Private Endpoint(Premium) | - |
| 暗号化 | Microsoft 管理キー / CMK(Premium) | - |
| 可用性 | 可用性ゾーン | - |
| DR | Geo-Replication、Geo-DR(メタデータのみ) | - |
| 監視 | メトリクス(アクティブメッセージ数、DLQ 数、サーバーエラーなど)、診断ログ | - |
| プロトコル・SDK | AMQP 1.0、SBMP の廃止(2026-09-30)、JMS | - |
| Azure Functions との連携 | Service Bus トリガーの完了処理と再試行の挙動 | - |

### 似たサービス・競合サービス

| サービス | 一言でいうと | 比較シナリオ |
| --- | --- | --- |
| [Azure Storage Queues](azure-storage-queue-report-generation-queue.md) | シンプルで安価な大容量キュー。順序保証・DLQ・トピックなどの高度な機能はない | - |
| Azure Event Grid | イベント通知(何かが起きたこと)を push 型で配信する | - |
| Azure Event Hubs | 大量のイベントストリームを取り込む。ログ型で、読み直しができる | - |
| RabbitMQ / ActiveMQ | 自前で運用する AMQP / JMS ブローカー | - |
| Amazon SQS / SNS | AWS のキュー / Pub/Sub | - |

**Service Bus のデッドレターキュー(DLQ)**

調査日: 2026-10-23

### 通常のキューとの違い

- キューとトピックのサブスクリプションに付いているサブキュー。明示的に作る必要はなく、親エンティティと別に削除・管理することもできない
    - パス: `<queue path>/$deadletterqueue`、`<topic path>/Subscriptions/<subscription path>/$deadletterqueue`
- API・プロトコル上は、ほぼ通常のキューと同じ(Peek-Lock、Receive-and-Delete、トランザクションが使える)。ただし次の点が違う
    - メッセージを入れる方法は、親エンティティでのデッドレター操作だけ(直接送信できない)
    - TTL が適用されない
    - DLQ のメッセージをさらにデッドレターにはできない
- 自動では削除されない。DLQ から取り出して Complete するまで残る

### ブローカーが自動で DLQ に移す主なケース

| 理由(`DeadLetterReason`) | 条件 |
| --- | --- |
| `MaxDeliveryCountExceeded` | 配信回数が上限(既定 10)を超えた。Abandon またはロック期限切れで回数が増える。この動作は無効化できない(上限を大きくすることはできる) |
| `TTLExpiredException` | 期限切れ時のデッドレターを有効にしている場合に、期限切れになった |

- アプリから明示的にデッドレターにすることもできる。その際、`DeadLetterReason` と `DeadLetterDescription` に例外の種類やスタックトレースを入れることが推奨されている
- 自動転送・Send via で転送できなかったメッセージは、転送元エンティティの転送デッドレターキュー(`$Transfer/$DeadLetterQueue`)に入る
- 出典: https://learn.microsoft.com/azure/service-bus-messaging/service-bus-dead-letter-queues

**Azure Service Bus の概要と価格レベル(Tier)**

調査日: 2026-10-09

### 概要

- フルマネージドのエンタープライズ向けメッセージブローカー。キュー(1対1)とトピック/サブスクリプション(1対多の Pub/Sub)を提供する
- メッセージは受信側が要求したときだけ届く **pull 型**。ロングポーリングなので、メッセージが来るまで受信操作が待機する
- ブローカーが受け付けたメッセージは3重冗長ストレージに永続化される(ゾーン対応の名前空間なら可用性ゾーンにまたがる)
- 名前空間(Namespace)= キューやトピックを入れるコンテナ。他ブローカーでいう「サーバー」に近いが、実体は巨大クラスタの一部の容量
- 主プロトコルは AMQP 1.0。HTTP/REST も使える。SBMP は 2026-09-30 でサポート終了
- 出典: https://learn.microsoft.com/azure/service-bus-messaging/service-bus-messaging-overview

### Tier の違い

| 項目 | Basic | Standard | Premium |
| --- | --- | --- | --- |
| キュー | ○ | ○ | ○ |
| トピック/サブスクリプション | × | ○ | ○ |
| セッション、トランザクション、重複検出 | × | ○ | ○ |
| リソース | 共有 | 共有(操作数で課金) | 専用の Messaging Unit (MU)。1/2/4/8/16 から選択し、後から変更できる |
| 性能 | - | スループット・レイテンシは変動する | 予測可能 |
| 最大メッセージサイズ | - | 256 KB | 100 MB(AMQP のみ。SBMP/HTTP は 1 MB) |
| VNet / Private Endpoint | × | × | ○ |
| Geo-Replication | × | × | ○ |
| CMK(顧客管理キー) | × | × | ○ |
| JMS | - | 1.1(キューのみ) | 2.0 |
| パーティション | - | エンティティ単位で有効化(16 パーティション) | 名前空間の作成時に指定(全エンティティがパーティション化される) |

- Basic 列の「-」は今回の調査範囲で確認していない項目
- MU の目安: CPU が 25% 未満なら減らす候補、75% 超なら増やす、メモリが 60% 超なら増やす
- MU の課金は1時間単位で、その時間内の最大 MU 数で決まる
- 出典: https://learn.microsoft.com/azure/service-bus-messaging/service-bus-premium-messaging

</details>

## 周りの役割

- 送信側の API は、注文を受け付けてメッセージを送り、すぐ受付完了を返す。
- ワーカーは、在庫の引き当てと決済の呼び出しをする。
- 在庫の記録と決済は、別々の役割である。

<details><summary>考える観点の例</summary>

- **キュー** と **トピック/サブスクリプション** のどちらを使いますか? 理由も答えてください
- 受信モードには **Peek-Lock** と **Receive-and-Delete** があります。どちらを選びますか? 運用上の分かっていること 1(ワーカーが途中で落ちる)が起きたとき、それぞれのモードでメッセージがどうなるかを説明してください
- 運用上の分かっていること 2(壊れたメッセージ)を放置すると、何が起きますか? Service Bus のどの機能・設定で対処し、その後の運用はどうしますか?
- 運用上の分かっていること 3(二重決済)について、問題 2 で選んだモードで重複処理は起こりえますか? 起こりうるなら、どこで防ぎますか?
- (おまけ)この要件なら、Basic / Standard / Premium のどの Tier を選びますか?

</details>
