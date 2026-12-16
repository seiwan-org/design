---
authors: [seiwan]
created: 2026-11-26
updated: 2026-12-06
focus: Azure SignalR Service
---

# 店舗在庫ボードへの即時反映

## 状況

小売チェーンの店舗端末に、在庫の変動を表示している。

- 各店舗にブラウザが 2〜5 台ある。見たいのは **その店舗の在庫** だけ
- 店長は、自分の店舗の欠品だけを知らせてほしい。店長は売り場の PC と手元のスマホの両方で同じ画面を開いていることがある
- いまは各ブラウザが **5 秒ごと** に在庫 API を呼んでいる。店舗数が増えてから、在庫が動いていない時間帯でも API の呼び出しが多い、とインフラ担当が言っている
- 在庫が動いてから画面に出るまで、最大で約 5 秒かかる。売り場では「棚を見た直後に画面がまだ古い」という指摘がある
- アプリは ASP.NET Core で、次の判断をサーバー側でしたい
    - 接続してきた人が、その店舗のボードを見てよいか
    - 欠品の知らせを受け取ってよいか
- アプリサーバーは、今後 2 台以上に増やす。デプロイのときは、台数を一時的に減らすことがある
- ブラウザは、端末の再起動や回線の瞬断で読み込み直す

```mermaid
flowchart LR
    BR[店舗のブラウザ]
    API[在庫を更新する処理]
    APP[アプリサーバー<br/>ハブ]
    SB[(この部品)]

    API --> APP
    BR -.->|いまは 5 秒ごとに取得| API
    APP --- SB
    BR --- SB
```

在庫の数値そのものは、すでにある在庫 DB が正とする。このシナリオで決めるのは、**今開いている画面へどう届けるか** まで。

<details><summary>参考: Azure SignalR Service の資料</summary>

Azure SignalR Service は、開いている店舗の画面へ在庫の変動を押し出す。

### 機能マップ

#### 接続と配信

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| サービスがクライアント接続を持つ | アプリサーバーは少数のサーバー接続だけ。自前ホストとの違い | [01](azure-signalr-store-inventory-push.md) |
| トランスポート | WebSocket / Server-Sent Events / Long Polling。自動選択。性能差 | - |
| 配信先 | 接続 / ユーザー(複数端末) / グループ / 全員 | [01](azure-signalr-store-inventory-push.md) |
| グループの寿命 | 再接続では入り直す。自前ホストではアプリのメモリ上 | [01](azure-signalr-store-inventory-push.md) |
| メッセージは保存されない | オフラインのクライアントには届かない。キューの代わりにならない | [02](azure-signalr-order-status-channel.md) |
| プロトコル | JSON と MessagePack。転送時にサービスはペイロードを解釈しない | - |

#### サービスモード

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| Default | ハブサーバー必須、接続のスティッキネス、ハブサーバー停止でその接続は切れる | [01](azure-signalr-store-inventory-push.md) |
| Serverless | ハブサーバー不要。REST / Functions / アップストリーム。サーバー接続は拒否される | [02](azure-signalr-order-status-channel.md) |
| Classic | Default と Serverless が分かれる前の互換モード。新規では使わない | [01](azure-signalr-store-inventory-push.md) |
| アップストリーム | Serverless だけで、クライアントからのメッセージを Webhook でアプリへ戻す | - |
| ASP.NET SignalR(旧) | プロトコルが違う。Serverless は非対応。ライブラリ自体は非推奨 | - |

#### 容量・課金・性能

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| Tier(Free / Standard / Premium_P1 / Premium_P2) | 接続数、unit の上限、ゾーン冗長と geo レプリケーションの有無 | [03](azure-signalr-broadcast-unit-sizing.md) |
| Unit | 1 unit = Standard/Premium で同時 1,000 接続。選べる刻み | [03](azure-signalr-broadcast-unit-sizing.md) |
| メッセージ課金 | アウトバウンドのみ。2 KB 超は分割して数える。受信は無料 | [03](azure-signalr-broadcast-unit-sizing.md) |
| 帯域の目安 | エコー / ブロードキャスト / グループ / 接続指定。ルーティングコスト | [03](azure-signalr-broadcast-unit-sizing.md) |
| メッセージサイズ | WebSocket にサービスの上限はほぼない。Long Polling / SSE のクライアント送信は 1 MB。REST は本文 1 MB | - |
| サーバー接続 | ハブあたり初期 5 本。ポータルの接続数に含まれる | - |
| Server Load | 70% 未満ならサービス内レイテンシは低い。小さいグループは指標に乗りきらない | [03](azure-signalr-broadcast-unit-sizing.md) |
| オートスケール | unit の自動増減。レプリカごとに別設定 | - |
| Tier 変更時の停止 | Free との行き来はパブリック IP が変わり、DNS 伝播で届かなくなる時間がある | - |

#### 可用性・ネットワーク・セキュリティ

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| ゾーン冗長 | Premium のみ、対応リージョンでは自動。ゾーン障害でそのゾーンの接続は切れる | - |
| geo レプリケーション | Premium、最大 8 レプリカ。DNS で近いレプリカへ。接続中のものは落ちてから繋ぎ直す | - |
| バックアップ | ステートレス。メッセージのバックアップ機能はない | [02](azure-signalr-order-status-channel.md) |
| 計画メンテナンス | 接続を時間をかけて少しずつ切る。クライアントの再接続が前提 | - |
| Private Endpoint | Free では作れない。作ってもパブリックは自動では閉じない。DNS ゾーン `privatelink.service.signalr.net` | - |
| パブリックネットワークアクセス / ACL | Disabled でパブリックを止める。要求種別、IP 規則(最大 30)。ヘルス API は対象外 | - |
| 共有プライベートエンドポイント | Serverless のアップストリームへ、サービスから出ていく閉域 | - |
| 認証 | ネットワーク規則とは別。アプリ側の認可はハブ(Default)か呼び出し元で行う | [01](azure-signalr-store-inventory-push.md) |

### 似たサービス・競合サービス

| サービス | 一言でいうと | 比較シナリオ |
| --- | --- | --- |
| 自前の ASP.NET Core SignalR + Redis バックプレーン | アプリサーバーが接続を持つ。サーバー間のファンアウトに Redis などを使う | [01](azure-signalr-store-inventory-push.md) |
| Azure Web PubSub | WebSocket の汎用 pub/sub。SignalR プロトコルの置き換えではない | [02](azure-signalr-order-status-channel.md) |
| [Azure Service Bus](../../messaging/queue/azure-service-bus-order-queue-basics.md) | 処理を確実に渡すブローカー。ブラウザへの即時プッシュではない | [02](azure-signalr-order-status-channel.md) |
| [Azure Storage Queue](../../messaging/queue/azure-storage-queue-report-generation-queue.md) | シンプルなジョブキュー。同じく処理の受け渡し用 | - |
| 短い間隔のポーリング | クライアントが取りにいく。接続を持たない代わりに遅延と無駄な要求が増える | [01](azure-signalr-store-inventory-push.md) |

**Azure SignalR Service の概要とサービスモード**

調査日: 2026-11-18

### 何をするサービスか

- HTTP 上で、サーバーからクライアントへ内容を押し出すリアルタイム機能を足すためのフルマネージドサービス
- クライアントは更新のたびに取りにいかない。接続したまま、サービスから届く
- 典型的な用途: 高頻度の更新(ゲーム、投票、オークション)、ダッシュボード、チャット、地図上の位置、共同編集、プッシュ通知、ライブの字幕や実況、IoT の状態
- 配信先は次の単位で選べる
    - 特定の接続
    - 特定のユーザー(そのユーザーの接続すべて)
    - 名前を付けたグループに入っている接続
    - 接続中の全員
- サービスは顧客データを保存しない。メッセージも保存しない。届ける途中で切れたものはサービス側には残らない
- 出典: https://learn.microsoft.com/azure/azure-signalr/signalr-overview
- 出典: https://learn.microsoft.com/azure/azure-signalr/signalr-resource-faq
- 出典: https://learn.microsoft.com/azure/reliability/reliability-signalr

### ASP.NET Core SignalR との関係

- ASP.NET Core SignalR は、サーバー側の .NET からクライアントの関数を呼ぶ(RPC)ライブラリ。接続の維持、全員・特定クライアント・グループへの送信、再接続を扱う
- Azure SignalR Service はそのライブラリの接続とスケールを引き受ける
- 自前ホストでは、クライアントはアプリサーバーに直接つながる。Azure SignalR Service では、クライアントもアプリサーバー(ハブサーバー)もサービスにつながり、サービスが間に入る
- クライアントがサーバーへ接続を始めると、サービスへ向き直される。結果としてクライアント接続はサービスが持ち、各アプリサーバーがサービスへ張る接続は少数で足りる
- この形にすると、ロードバランサーのスティッキーセッション(クライアントアフィニティ)は不要になる。クライアントは最初からサービスへつながるため
- アプリのスケールは「メッセージをさばく量」に合わせ、接続の本数はサービス側の unit で増やす、という分け方になる
- 自前で複数台に広げるときの定番は、SQL Server、Azure Service Bus、Azure Managed Redis などをバックプレーンにしてサーバー間でメッセージを配ること。Azure SignalR Service はその役割を含む
- Azure 上の ASP.NET Core SignalR(App Service、VM、コンテナー)では、Azure SignalR Service を使うことが案内されている
- ASP.NET SignalR(Core より前)と ASP.NET Core SignalR は別プロトコルで、後方互換はない。サービスは両方を受け付ける。旧 ASP.NET SignalR に Serverless モードはない
- 出典: https://learn.microsoft.com/azure/azure-signalr/signalr-concept-scale-aspnet-core
- 出典: https://learn.microsoft.com/aspnet/core/signalr/introduction
- 出典: https://learn.microsoft.com/aspnet/core/signalr/scale

### トランスポートとプロトコル

- 使えるトランスポートは WebSocket、Server-Sent Events、Long Polling。サーバーとクライアントが対応するものを SignalR が選ぶ。同じ条件なら WebSocket が最も速く、次が Server-Sent Events、Long Polling が最も遅い
- メッセージ形式は ASP.NET Core SignalR と同じ JSON と MessagePack。サービスはクライアントとサーバーの間で転送するときペイロードを解釈しないので、形式の違いだけではサービスの性能はほとんど変わらない
- 出典: https://learn.microsoft.com/azure/azure-signalr/signalr-overview
- 出典: https://learn.microsoft.com/azure/azure-signalr/signalr-concept-messages-and-connections
- 出典: https://learn.microsoft.com/azure/azure-signalr/signalr-concept-performance

### ユーザーとグループ

ライブラリ側の仕様。Azure SignalR Service を Default モードで使うときの宛先の意味はこれと同じ。

- 1人のユーザーは複数の接続を持てる(PC とスマホなど)。ユーザー宛に送ると、そのユーザー識別子に結び付いた接続すべてに届く
- 既定のユーザー識別子は、接続に結び付いた `ClaimsPrincipal` の `ClaimTypes.NameIdentifier`。大文字小文字は区別される
- グループは、名前に結び付いた接続の集まり。1つの接続は複数グループに入れる。同じ接続を同じグループへ重ねて入れても例外にはならない
- グループ名は大文字小文字を区別する
- 接続が切れて再接続したとき、グループ所属は残らない。入り直す
- 自前ホストではグループはメモリ上にあり、そのサーバーの再起動では残らない。公式ドキュメントは、サーバー再起動をまたいでグループ所属を残したい場合に Azure SignalR Service を検討するよう案内している
- グループの人数は、複数サーバーに広がっていると数える API がない
- グループは認可の仕組みではない。入れてよい人だけを入れる、権限を失ったら明示的に外す、のはアプリの仕事。有効期限や取り消しはクレーム側の機能
- 出典: https://learn.microsoft.com/aspnet/core/signalr/groups

### サービスモード

リソース作成時に指定する。後から変更できる。モードで、クライアント接続を誰が扱うかが変わる。

| | Default | Serverless | Classic |
| --- | --- | --- | --- |
| ハブサーバー | 必須。1台もつながっていないとクライアントは接続できない | 不要。サーバー接続を張ろうとすると拒否される | 接続時点でハブサーバーがいれば Default 側、いなければ制限付きの Serverless 側 |
| 接続の張り付き | クライアントは寿命のあいだ同じハブサーバーへルーティングされる | ない | ハブサーバーへルーティングされた接続は、そのサーバーに張り付く |
| クライアントからサーバーへのメッセージ | ハブのメソッドとして届く | アップストリーム(Webhook)か、REST では送る側に回る | ハブサーバーがいない接続ではハブへ届かない |
| サーバーからクライアントへ | ハブ経由。あわせて REST / Management SDK / Functions バインディングでも直接送れる | REST、Management SDK の WebSocket、Functions の出力バインディング | 混在 |
| アップストリーム | 使えない | 使える | このモードの Serverless 側接続では一部の機能(アップストリームを含む)が使えない |

- Default が、既存の SignalR アプリをサービスへ載せるときの通常の選択。プログラミングモデルは自前ホストと同じで、サービスがプロキシになる
- Default では、ハブサーバーが落ちると、そのサーバーにルーティングされていたクライアント接続は切れる。メンテナンスで切れる前提で、クライアントの再接続を用意する
- ハブサーバーがすべて切れると、新規クライアントは「サーバーがつながっていない」というエラーになる。1台は残す(同時に全部止めない)のは利用者側の責任
- Serverless は、ハブサーバーとサーバー接続を自分で持たないときに選ぶ。Azure Functions と組み合わせる形が案内されている。全二重にはできるが、SignalR ライブラリのハブとは書き方が違う
- REST API / Management SDK / Functions バインディングは Default でも Serverless でも使える。モードの分かれ目は「ハブサーバーがいて、クライアント接続がそこへルーティングされるか」
- 1つのリソースで「普通のハブ」と「Functions だけのハブ」を混ぜたいときは Classic ではなく、モードの違うリソースを2つに分ける
- Classic は、Default と Serverless が導入される前のアプリとの互換用。新規には使わない。既存も Classic をやめる方向で見直す
- 出典: https://learn.microsoft.com/azure/azure-signalr/concept-service-mode

### Azure Web PubSub との位置づけ

どちらも、大量のクライアントへリアルタイムに届ける基盤で、接続の管理をサービスに任せる。置き換え関係にはない。

- Azure SignalR Service が近い条件: すでに ASP.NET / ASP.NET Core SignalR を使っている、.NET や Blazor と組み合わせる、対象プラットフォームに SignalR クライアントがある、RPC やストリーミングと、WebSocket / SSE / Long Polling と、接続寿命をクライアントが面倒見るプロトコルが要る
- Azure Web PubSub が近い条件: WebSocket とその上の pub/sub で組み立てる、自分でサブプロトコルを書くか既存のもの(MQTT、AMQP over WebSocket など)を載せる、決めたバックエンドを経由せずクライアントへ送りたい
- 出典: https://learn.microsoft.com/azure/azure-signalr/signalr-resource-faq
- 出典: https://learn.microsoft.com/azure/azure-web-pubsub/resource-faq

</details>

## 周りの役割

- 店舗の画面は、その店舗の在庫だけを表示する。
- 在庫を更新する処理は、数値の正を持つ。
- アプリのサーバーは、その接続が見てよいかを判断する。

<details><summary>考える観点の例</summary>

`resource/overview-and-modes.md` を前提にしてください。

- 5 秒ごとの取得を、サーバーからのプッシュに変えると、何が楽になりますか? 「画面の遅れ」と「在庫が動いていないときの負荷」の両方について書いてください
- アプリサーバーを 2 台以上にするとき、Azure SignalR Service を使わず自前の SignalR だけで構成すると、なぜバックプレーンが必要になりますか? Azure SignalR Service を使うと、クライアントとの接続は誰が持ちますか? ロードバランサーのスティッキーセッションは必要ですか?
- サービスモードは Default / Serverless / Classic のどれにしますか? 状況にある「見てよいかをサーバー側で判断したい」を、そのモードでどこが担当するかも含めて書いてください
- 次の 2 種類の送信を、接続 / ユーザー / グループ / 全員のどれで届けますか? 理由も書いてください
    - ある店舗の在庫が動いたこと
    - ある店長への欠品(PC とスマホの両方に出したい)
- ブラウザを読み込み直したあと、その店舗の更新は届きますか? 届けるためにアプリがやることを書いてください
- デプロイで、ハブサーバーが **全部** 止まっているあいだ、新しいブラウザは接続できますか? ハブサーバーが **1 台だけ** 止まったとき、それまでその台が担当していたブラウザの接続はどうなりますか?

</details>
