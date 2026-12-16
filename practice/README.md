# 練習のお題

お題を1つ選び、`workspace/{slug}/answer.md`（Git 外）に自由に書く。AI に「見て」と頼むと、フィードバックと追加課題が返ってくる。お題の書き方は [AGENTS.md](AGENTS.md)。

## お題

分野 > 単元の順に並べている（上から解くのが推奨の順）。規模（system / code）と掘る部品は列で示す。正本に未登録の新しいお題は [inbox/](inbox/README.md) に置く。

<!-- 一覧は curriculum.yaml（生成コピー）と answers/ のフォルダから `just index` で生成する。手で編集しない -->
<!-- topics:start -->
### データの持ち方と読み書き（`data`）

#### データモデルの基本（`data/modeling`）

| お題 | 一言 | 規模 | 掘る部品 |
| --- | --- | --- | --- |
| [友だち申請](data/modeling/friend-request.md) | メッセージアプリに、ほかのユーザーを探して友だちになる機能を作る。 | system | — |
| [会議室予約](data/modeling/meeting-room-booking.md) | 社内向けの、会議室を予約する Web アプリを作る。 | system | — |

#### 同時実行と整合性（`data/consistency`）

| お題 | 一言 | 規模 | 掘る部品 |
| --- | --- | --- | --- |
| [アンケート回答者への抽選と当選通知](data/consistency/survey-lottery.md) | 商品のキャンペーンで、Web のアンケートフォームを公開する。 | system | — |
| [ECカートシステムの設計(中級〜上級)](data/consistency/ec-cart.md) | 中規模のECサイト(登録会員 1,000万人、商品 SKU 500万点)で、カート機能をリニューアルする。 | system | — |
| [ライブチケット販売サービス](data/consistency/live-ticket-sales.md) | 1万席の座席指定チケットを、販売開始に殺到する10万人へ売る。 | system | — |

### 非同期処理（`messaging`）

#### キュー（`messaging/queue`）

| お題 | 一言 | 規模 | 掘る部品 |
| --- | --- | --- | --- |
| [レポート生成ジョブキューの基本設計](messaging/queue/azure-storage-queue-report-generation-queue.md) | 社内向け SaaS で、ユーザーが「月次レポートを作成」ボタンを押すと PDF レポートを生成する機能がある。 | system | Azure Storage Queue |
| [注文処理キューの基本設計](messaging/queue/azure-service-bus-order-queue-basics.md) | EC サイトの「注文確定」処理を非同期化したい。 | system | Azure Service Bus |
| [通知配信システムの設計(キュー中級〜上級)](messaging/queue/queue-notification.md) | あるSaaSで、ユーザーへの通知(メール/プッシュ/SMS)を送る基盤を作る。 | system | — |

#### イベント駆動（`messaging/event-driven`）

| お題 | 一言 | 規模 | 掘る部品 |
| --- | --- | --- | --- |
| [注文イベント配信をKafkaで組む(Kafka初級)](messaging/event-driven/kafka-order-events.md) | フードデリバリーサービス「はやメシ」では、注文の状態が変わるたびに 注文イベントを発行し、複数のサービスが受け取る。 | system | — |
| [注文イベントを「確実に出して、正しく反映する」(Kafka中級)](messaging/event-driven/kafka-outbox-read-model.md) | フードデリバリーサービス「はやメシ」では、前回の設計どおり注文イベントを Kafka で配信し始めた。 | system | — |
| [EC 注文処理（イベント駆動マイクロサービス）](messaging/event-driven/ec-order-processing.md) | EC サイトの注文確定から決済・在庫引当・出荷指示までを、サービス間のイベント連携で処理するバックエンド。 | system | — |

### リアルタイム（`realtime`）

#### サーバーからの配信（`realtime/push`）

| お題 | 一言 | 規模 | 掘る部品 |
| --- | --- | --- | --- |
| [注文ステータスを画面に出す経路](realtime/push/azure-signalr-order-status-channel.md) | EC サイトの注文ステータスの変化を、購入者の画面へ即時に出す。 | system | Azure SignalR Service |
| [店舗在庫ボードへの即時反映](realtime/push/azure-signalr-store-inventory-push.md) | 小売チェーンの店舗端末に、在庫の変動を表示している。 | system | Azure SignalR Service |
| [全員配信の unit とメッセージ課金](realtime/push/azure-signalr-broadcast-unit-sizing.md) | 社内の販売ダッシュボードを、全員へ1秒ごとに配信する。 | system | Azure SignalR Service |

#### 音声と文字起こし（`realtime/media`）

| お題 | 一言 | 規模 | 掘る部品 |
| --- | --- | --- | --- |
| [1対1音声通話サービスの設計(初級)](realtime/media/voice-call-basic.md) | スマホ向けのメッセージアプリに、友だち同士で1対1の音声通話ができる機能を追加したい。 | system | — |

### 基盤とアクセス制御（`platform`）

#### 閉域ネットワーク（`platform/network`）

| お題 | 一言 | 規模 | 掘る部品 |
| --- | --- | --- | --- |
| [Azure VNet・Subnet設計と閉域化(初級)](platform/network/azure-vnet-private-network.md) | ある企業の社内向け経費精算システムを Azure に構築する。 | system | — |
| [閉域化したら一部だけつながらない](platform/network/azure-storage-private-endpoint-lockdown.md) | 社内の帳票システムが、ストレージアカウント `contosodocs`(Standard GPv2、HNS なし、東日本リージョン)を使っている。 | system | Azure Storage |

#### 権限とテナント分離（`platform/access-control`）

| お題 | 一言 | 規模 | 掘る部品 |
| --- | --- | --- | --- |
| [ユーザーの権限管理画面](platform/access-control/user-role-admin.md) | 社内向けの Web アプリに、ログインと、管理者がユーザーの権限を変える画面を作る。 | system | — |
| [分析基盤のフォルダ単位アクセス制御](platform/access-control/azure-storage-data-lake-acl.md) | 全社の分析基盤として、階層型名前空間(HNS)を有効にしたストレージアカウント `contosolake` を使っている。 | system | Azure Storage |
| [共有AKSプラットフォームの設計(AKS中級)](platform/access-control/aks-multi-tenant-platform.md) | ある企業で、5つのプロダクトチームが利用する社内向けコンテナ基盤を Azure Kubernetes Service (AKS) 上に構築する。 | system | — |

### フロントエンド（`frontend`）

#### React（`frontend/react`）

| お題 | 一言 | 規模 | 掘る部品 |
| --- | --- | --- | --- |
| [検索付き商品一覧のパフォーマンスと正しさ(React 中級)](frontend/react/react-search-list.md) | ECサイトの管理画面で、商品一覧(約 5,000 件)に検索ボックス・カテゴリ絞り込み・お気に入りトグルを持つ画面を React で作っている。 | code | — |
| [Server Components で作り直す管理ダッシュボード(React 中級〜上級)](frontend/react/react-server-components-dashboard.md) | SaaS の管理画面にあるダッシュボードを React(Next.js App Router / React 19)で作っている。 | code | — |
<!-- topics:end -->

## 次の題材（お題の候補）

1. **ライブオークション**（`live-auction`）。終了30秒前の入札で時計を延長し、同時に入った入札の勝者は1人だけにする。落札後の決済が失敗したら次点に回す。
2. **抽選販売**（`fair-lottery`）。先着順にしない限定商品。締め切り後に当選を決め、あとから結果を差し替えていないと示せるようにする。
3. **使用量の請求締め**（`usage-billing`）。イベントは遅れ、重複し、あとから訂正される。一度発行した請求書の金額は動かさない。
4. **Webhook配送**（`webhook-delivery`）。届ける義務と、相手のサーバーを守る流量制御。
