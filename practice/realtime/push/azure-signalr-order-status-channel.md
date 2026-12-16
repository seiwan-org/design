---
authors: [seiwan]
created: 2026-11-26
updated: 2026-12-06
focus: Azure SignalR Service
---

# 注文ステータスを画面に出す経路

## 状況

EC サイトの注文は、すでに次の形で処理している。

- 注文 API は受け付けたあと、メッセージをキューへ入れてすぐ「受付完了」を返す
- ワーカーがキューから取り、在庫の引き当てと決済をして、注文 DB のステータスを更新する
- この処理の設計は [注文処理キューの基本設計](../../messaging/queue/azure-service-bus-order-queue-basics.md) で扱っている。こちらではキューの中身は変えない

追加の要望は次のとおり。

- 注文した客のブラウザに、「決済できました」「在庫がなくて止まりました」を、客がページを開いたままならすぐに出したい
- 客はスマホと PC の両方で注文履歴を開いていることがある
- ページを閉じている客もいる。あとから注文履歴を開けば、最新のステータスが読めなくてはならない
- 決済は 1 件を 2 回実行してはいけない。ワーカーが途中で落ちても、注文が消えてはいけない

実装の打ち合わせで、次の 3 案が出た。

| 案 | 内容 |
| --- | --- |
| A | ワーカーが注文 DB を更新したあと、この部品 でその客のブラウザへ知らせる |
| B | キューをやめ、注文 API から この部品 だけでワーカーへ仕事を渡す |
| C | ASP.NET Core SignalR はやめて、Azure Web PubSub でブラウザへ配る。アプリは .NET のまま、ハブメソッドで「この注文の更新を購読する」と書きたい |

アプリは ASP.NET Core。ハブに「この接続の利用者は、この注文を見てよいか」を書く予定がある。常時動かすアプリサーバーは、今の注文 API とワーカーとは別に、新しくは持ちたくない、という意見もある。

```mermaid
flowchart LR
    API[注文 API]
    Q[注文キュー]
    W[ワーカー]
    DB[(注文 DB)]
    BR[客のブラウザ]
    RT[リアルタイム配信]

    API -->|投入| Q --> W --> DB
    W -.-> RT
    RT -.-> BR
    BR -->|履歴の再表示| DB
```

<details><summary>参考: Azure SignalR Service の資料</summary>

Azure SignalR Service は、注文の状態が変わったことを、開いている客の画面へ押し出す。

機能の一覧は [azure-signalr-store-inventory-push.md](azure-signalr-store-inventory-push.md) にある。

**可用性とネットワーク**

調査日: 2026-11-18

### 障害の種類ごとの動き

Azure SignalR Service は単一リージョンのサービス。リージョンが止まると、そのリソースも止まる。メッセージは保存しないので、バックアップと復元の機能はない。構成は Bicep などのテンプレートをソース管理に置いて再作成する。

契約上の可用性のパーセンテージは、オンラインサービスの SLA 文書が正。スケールの解説ページには 99.9% と書かれている。

- SLA 文書: https://aka.ms/CSLA
- 出典(99.9% の記載): https://learn.microsoft.com/azure/azure-signalr/signalr-concept-scale-aspnet-core
- 出典: https://learn.microsoft.com/azure/reliability/reliability-signalr

#### 可用性ゾーン

- Premium で、可用性ゾーンに対応したリージョンなら、ゾーン冗長は自動で有効になる。追加料金はなく、Premium の単価のまま。構成の追加手順はない
- Standard から Premium への変更では停止しない
- 複数ゾーンが active-active でトラフィックを処理する。あるゾーンのクライアントが送ったメッセージは、別ゾーンにつながっているクライアントへも届く
- 顧客データのレプリケーションはない(保存しない)。接続状態はその接続が生きているあいだのもの
- ゾーン障害では、影響を受けたゾーンのノードへの接続は切れる。短時間で再接続するクライアントなら影響は小さい、と信頼性ガイドは書いている。転送中のデータは失われることがある
- 検知と、健全なゾーンへの振り分けはサービスが行う。復旧したゾーンへ、既存の接続が強制的に移動されることはない。新しい接続から戻っていく
- 調査日時点で、Japan West は Azure SignalR Service のゾーン冗長に対応していない、と信頼性ガイドは書いている
- 出典: https://learn.microsoft.com/azure/reliability/reliability-signalr

#### geo レプリケーション

- Premium。プライマリ 1 つに対しレプリカは最大 8。レプリカを置けるのはサービスが使えるリージョン
- クライアントは `*.service.signalr.net` を引く。中身は Traffic Manager で、近い健全なリージョンのレプリカへ CNAME される
- レプリカ同士はメッセージを同期する。あるレプリカへ届いたメッセージは、他のレプリカにつながっているクライアントへ届ける必要があるとき転送される。保存はしない。転送したうえでクライアントかサーバーへ届けば、そのアウトバウンドも課金される。リージョンをまたぐ送信には egress 料金がある
- レプリカは unit とオートスケールをそれぞれ持つ。課金も別。含まれるメッセージ数の枠も別
- フェイルオーバーは自動。ヘルスチェックに失敗したレプリカは DNS の答えから外れる。DNS TTL は 90 秒。全体としては数分かかることがある。DNS キャッシュにより、反映まで数分かかることがある
- 障害中のレプリカへの接続は切れる。クライアントは再接続する。再接続が DNS の更新より早いと、まだ止まったリージョンを向いて失敗することがある
- 復旧後、すでに他リージョンへつながっているクライアントはそのまま。新しい接続から、近いレプリカへ戻る
- プライマリのコントロールプレーンが止まると、構成変更はできなくなる。健全なレプリカのデータプレーンは動き続ける。オートスケールは、セカンダリが止まっていても動くが、プライマリのコントロールプレーンが止まっていると動かない
- フェイルオーバーに備えるなら、各レプリカの unit は「普段さばく分」ではなく「全体を引き受ける分」にする。またはレプリカごとにオートスケールを有効にする
- 同期の Server Load への影響は、大きいグループ(人数 10 超)や単一接続への送信ではほとんど目立たない。小さいグループ(10 未満)や個別ユーザーではオーバーヘッドが増える
- レプリカが受け継ぐもの: アクセスキー、ID、アプリケーションファイアウォール、カスタムドメイン、Private Endpoint、アクセス制御、など
- レプリカごとに別に設定するもの: SKU(unit 数を含む)とオートスケール、ログの出力先(未設定だとプライマリのログだけ)、アラート。共有プライベートエンドポイントはレプリカへ複製されるが、接続先での承認はレプリカ側でも要る。承認が終わるまでレプリカを有効にしない
- エンドポイントを無効にすると、プライマリの FQDN の名前解決からそのレプリカが外れる。既存接続は切れるまで残る。削除の前や、リージョン障害の試験に使う
- geo レプリケーションを使わず、リージョンごとに別リソースを置いてアプリ側で切り替える方法もある。クライアント同士の通信を止めずに切り替える、という性質は geo レプリケーション側の説明にある
- 出典: https://learn.microsoft.com/azure/azure-signalr/howto-enable-geo-replication
- 出典: https://learn.microsoft.com/azure/reliability/reliability-signalr

#### 計画メンテナンス

- 接続を一度に全部切るのではなく、時間窓の中で少しずつ切る。クライアントには切断として見えるので、再接続を実装する
- 出典: https://learn.microsoft.com/azure/reliability/reliability-signalr

### Private Endpoint

- VNet のアドレスからプライベート IP を割り当て、Microsoft のバックボーン経由でサービスへつなぐ。パブリックインターネットに出さない
- 接続文字列はパブリックと同じものを使う。`privatelink` サブドメインの URL で接続しない。向き先は DNS で決まる
- Private Endpoint を作っても、パブリックエンドポイントは自動では閉じない。閉じるにはネットワークアクセス制御でパブリックを拒否する
- 作成者がリソースの所有者なら承認は自動。それ以外は所有者の承認が要る
- DNS: `foobar.service.signalr.net` の CNAME が `foobar.privatelink.service.signalr.net` を向く
    - Private Endpoint のある VNet の外から引くと、`privatelink` 名はパブリック IP になる
    - その VNet から引くと、プライベート IP になる
- 推奨ゾーン名は `privatelink.service.signalr.net`。カスタム DNS を使う場合は、このサブドメインを Private DNS ゾーンへ委任するか、A レコードを自分で持つ
- Free では Private Endpoint を作れない
- 既知の制約: VNet N1 にインスタンス S1 の Private Endpoint があるとき、別インスタンス S2 も(別 VNet で)Private Endpoint を持っているなら、N1 のクライアントは S2 にも Private Endpoint 経由でアクセスする。S2 が Private Endpoint を持っていなければ、N1 から S2 へは Private Endpoint なしでアクセスできる
- geo レプリケーションと組み合わせるとき、Private Endpoint はレプリカごとには作らない。親リソースに 1 つあれば、健全性と性能に基づいてレプリカへ振り分けられる。プライベート IP は VNet 内で変わらない。フェイルオーバーには数分かかることがある
- グループ ID は `signalr`
- 出典: https://learn.microsoft.com/azure/azure-signalr/howto-private-endpoints

#### 共有プライベートエンドポイント

インバウンドの Private Endpoint とは別。Serverless モードで、サービスからアップストリーム(Azure Functions や Web App など)へ出ていく通信を、サービスの実行環境の中に作ったプライベートエンドポイント経由にする。外からはそのエンドポイントを使えない。

- 出典: https://learn.microsoft.com/azure/azure-signalr/howto-shared-private-endpoints

### ネットワークアクセス制御

規則を設けても、要求自体の認可は別途必要。

#### パブリックネットワークアクセス

- `Disabled`: パブリックからのアクセスを止める。パブリック向けの他の規則は無視される
- `Enabled`: パブリックを許可し、追加の規則で絞る
- 出典: https://learn.microsoft.com/azure/azure-signalr/howto-network-access-control

#### 要求の種類と既定の動作

- どの規則にも当たらなければ `defaultAction`(`Allow` または `Deny`)
- パブリックと、Private Endpoint ごとに、許可する要求の種類を指定できる
- ドキュメントの例にある種類: `ClientConnection`、`ServerConnection`、`RESTAPI`、`Trace`
- サーバー接続は権限が高いので、パブリックではクライアント接続だけ許可し、サーバー接続と REST は特定の Private Endpoint からのみ、という分け方が例示されている
- 出典: https://learn.microsoft.com/azure/azure-signalr/howto-network-access-control

#### IP 規則

- パブリックな IP 範囲を CIDR で許可または拒否する。最大 30 件。IPv4 と IPv6
- 定義した順に評価し、どれにも当たらなければ既定の動作
- パブリックのトラフィックにだけ効く。Private Endpoint からの通信は止められない
- 出典: https://learn.microsoft.com/azure/azure-signalr/howto-network-access-control

#### 規則の対象外

次の API は常に到達できる。ヘルスプローブ用。

- `/status`
- `/api/health`
- `/api/v1/health`

- 出典: https://learn.microsoft.com/azure/azure-signalr/howto-network-access-control

</details>

## 周りの役割

- 注文を受ける API は、仕事をキューへ入れてすぐ受付完了を返す。
- ワーカーは、在庫と決済のあと、注文の記録を更新する。
- 客の画面は、開いていれば状態を出し、閉じていれば履歴を読み直す。

<details><summary>考える観点の例</summary>

`resource/overview-and-modes.md` と `resource/reliability-and-network.md` の「メッセージは保存されない」を前提にしてください。

- 案 A で、次の 3 つをそれぞれどの構成要素が担当しますか? 注文キュー、注文 DB、Azure SignalR Service の役割が重ならないように書いてください
    - ワーカーが落ちても注文の処理が残ること
    - ページを閉じている客が、あとから最新ステータスを見られること
    - ページを開いている客の画面がすぐ変わること
- 案 B にした場合、ワーカーが処理の途中で落ちた注文と、そのときブラウザを開いていなかった客の知らせは、どうなりますか? Azure SignalR Service のどの性質からそうなるかを書いてください
- 案 C について、この状況なら Azure SignalR Service と Azure Web PubSub のどちらが近いですか? Web PubSub を選ぶ方が自然になる条件も 1 つ書いてください
- 「新しいアプリサーバーは持ちたくない」という意見を聞くと、Serverless が候補になります。この状況の「見てよいかの判断」と「ワーカーが DB 更新のあとブラウザへ知らせる」は、Serverless でどう実現しますか? ハブサーバーが必要な Default のままにする理由が残るなら、それも書いてください
- スマホと PC の両方に出す、という要件は、接続単位とユーザー単位のどちらで満たしますか?

</details>
