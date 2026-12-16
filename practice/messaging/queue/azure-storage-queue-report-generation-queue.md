---
authors: [seiwan]
created: 2026-11-26
updated: 2026-12-06
focus: Azure Storage Queue
---

# レポート生成ジョブキューの基本設計

## 状況

社内向け SaaS で、ユーザーが「月次レポートを作成」ボタンを押すと PDF レポートを生成する機能がある。生成は重いので、Storage Queue で非同期化したい。

- **Web アプリ** は、ジョブ ID とレポート条件(対象月、テナント ID など)を JSON にしてキューに送り、すぐに「作成中」を返す
- **ワーカー**(VM 上の常駐プロセス、3台)はキューからメッセージを取得し、**集計 DB** を読んで PDF を作り、**ファイル置き場** に保存する。最後に **ジョブ DB** のステータスを「完了」にする
- 1件の処理時間は **通常 30 秒〜2 分、大きいテナントでは最大 15 分**
- 1メッセージは数百バイト程度
- ワーカーは SDK の既定値のまま `ReceiveMessages` → 処理 → `DeleteMessage` という素朴な実装になっている

```mermaid
flowchart LR
    WEB[Web アプリ] -->|送信| Q[(Storage Queue)]
    Q -->|取得| W1[ワーカー]
    Q -->|取得| W2[ワーカー]
    Q -->|取得| W3[ワーカー]
    W1 --> AGG[(集計 DB)]
    W1 --> FILE[ファイル置き場]
    W1 --> JOB[(ジョブ DB)]
```

リリース後、次のことが分かった。

1. 大きいテナントのレポートが **2〜3 個同時に生成される** ことがある。ファイル置き場には同じレポートが上書きされ、集計 DB の負荷も跳ね上がる
2. 対象月の指定が壊れたメッセージがまれに混ざる。このメッセージは何度処理しても例外になり、いつまでもキューから消えない
3. ワーカーを再起動すると、処理中だったレポートの生成が **しばらく再開されない** ことがある

<details><summary>参考: Azure Storage Queue の資料</summary>

Azure Storage Queue は、レポート生成のジョブを預かり、ワーカーが受け取るまで保持する。

### 機能マップ

#### 基本

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| メッセージの送信・取得・削除 | Put / Get / Delete、`PopReceipt`、取得しただけでは消えない | [01](azure-storage-queue-report-generation-queue.md) |
| 可視性タイムアウト | 既定 30 秒・最大 7 日、処理時間を超えたときの重複処理 | [01](azure-storage-queue-report-generation-queue.md) |
| メッセージの更新(UpdateMessage) | リースの延長・解放、処理の進捗をメッセージに書き戻す | [01](azure-storage-queue-report-generation-queue.md) |
| DequeueCount と有害メッセージ | DLQ がないので、取得回数を見てアプリ側で退避する | [01](azure-storage-queue-report-generation-queue.md) |
| Peek | ロックせずに中身を確認する | - |
| TTL / 有効期限 | 既定 7 日、`-1` で無期限、期限切れは黙って消える | - |
| 送信時の初期非表示 | `visibilitytimeout` を付けて送信し、遅延実行させる | - |
| 順序 | 順序保証なし、FIFO が崩れるケース | - |

#### 性能・制限

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| メッセージサイズ | 64 KB 上限、Base64 エンコードによる目減り、Claim Check パターン | - |
| スループット | キューあたり 2,000 msg/秒、アカウントあたり 20,000 msg/秒、キューの分割 | - |
| バッチ取得 | 最大 32 件、可視性タイムアウトとの関係 | - |
| ポーリング | ノンブロッキング受信、空ポーリングのトランザクションコスト、バックオフ | - |
| スロットリング | 503 / 500 と指数バックオフ | - |
| 課金 | 容量 + トランザクション、固定の時間課金なし | - |

#### 運用・セキュリティ・DR

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| 認証・認可 | アカウントキー、SAS(保存されたアクセスポリシー)、Entra ID RBAC、マネージド ID | - |
| ネットワーク | ストレージファイアウォール、Private Endpoint | [azure-storage/01](../../platform/network/azure-storage-private-endpoint-lockdown.md)(アカウント共通の話として) |
| 冗長性 | LRS / ZRS / GRS / GZRS、フェイルオーバー時のキューの扱い | - |
| 監視 | キューの長さ(概算)、最古メッセージの滞留時間、Storage のメトリクス・診断ログ | - |
| 暗号化 | Microsoft 管理キー / CMK | - |
| Azure Functions との連携 | キュートリガーの再試行(5 回)、`-poison` キュー、クラッシュ時の 10 分、`batchSize` | - |
| Event Grid 等からの出力先 | 他サービスのイベントの受け皿としての Storage Queue | - |

### 似たサービス・競合サービス

| サービス | 一言でいうと | 比較シナリオ |
| --- | --- | --- |
| [Azure Service Bus](azure-service-bus-order-queue-basics.md) | 順序保証、DLQ、重複検出、トランザクション、トピックを持つエンタープライズ向けブローカー。キューは最大 80 GB | - |
| Azure Event Grid | イベント通知を push 型で配信する | - |
| Azure Event Hubs | 大量のイベントストリームを取り込む。ログ型で、読み直しができる | - |
| Amazon SQS | AWS のキュー。可視性タイムアウトの考え方が近い | - |

**Azure Queue Storage の概要と制限値**

調査日: 2026-10-23

### 概要

- 大量のメッセージを保存するためのサービス。HTTP/HTTPS の認証付き呼び出し(REST)でアクセスする
- ストレージアカウントの中に作る。URL は `https://<storage account>.queue.core.windows.net/<queue>`
- キュー名はすべて小文字
- メッセージは任意の形式で最大 64 KB
- TTL(有効期限)の既定は 7 日。バージョン 2017-07-29 以降は任意の正の値、または `-1`(期限なし)を指定できる
- 用途の例: 非同期に処理する作業のバックログ([Web-Queue-Worker](https://learn.microsoft.com/azure/architecture/guide/architecture-styles/web-queue-worker))
- 出典: https://learn.microsoft.com/azure/storage/queues/storage-queues-introduction

### スケーラビリティの目標値

| 項目 | 目標値 |
| --- | --- |
| 1キューの最大サイズ | 500 TiB |
| 1メッセージの最大サイズ | 64 KiB |
| キューあたりの保存されたアクセスポリシー数 | 5 |
| ストレージアカウントあたりの最大リクエスト率 | 20,000 メッセージ/秒(1 KiB のメッセージを前提) |
| 1キューのスループット目標(1 KiB のメッセージ) | 最大 2,000 メッセージ/秒 |

- パーティションの限界に達すると 503 (Server Busy) または 500 (Operation Timeout) が返る。503 には指数バックオフでのリトライを検討する
- 出典: https://learn.microsoft.com/azure/storage/queues/scalability-targets

### メッセージの取得(Get Messages)

- `numofmessages`: 1回で取得する件数。既定 1、最大 32
- `visibilitytimeout`: 取得後、他のクライアントから見えなくする時間(秒)。既定 30 秒、1 秒以上 7 日以下
- 取得してもメッセージは自動では削除されない。応答に含まれる `PopReceipt` を使って `Delete Message` で削除する
- `TimeNextVisible` までに削除しないと、メッセージは再び他のクライアントから見えるようになる
- `PopReceipt` は取得のたびに変わる。削除・更新が 404 になったら、別のクライアントがすでに取得している
- クロックスキューにより、可視性タイムアウトより前に再出現することがある(予約は保証されない)
- `DequeueCount` は初回取得で 1、削除されずに再取得されるたびに増える
- 出典: https://learn.microsoft.com/rest/api/storageservices/get-messages

### Service Bus キューとの主な違い

| 項目 | Storage Queue | Service Bus キュー |
| --- | --- | --- |
| 順序保証 | なし(通常は FIFO だが、可視性タイムアウト切れなどで順序が入れ替わる) | あり(セッション使用時) |
| 配信保証 | At-Least-Once | At-Least-Once(Peek-Lock)/ At-Most-Once(Receive-and-Delete) |
| 受信の挙動 | ノンブロッキング(メッセージがなければすぐ返る) | ブロッキング(ロングポーリング) |
| 受信モード | Peek & Lease | Peek & Lock / Receive & Delete |
| リース/ロック期間 | 既定 30 秒、最大 7 日。`UpdateMessage` で延長・解放できる | 既定 30 秒(※)。手動更新または自動ロック更新 |
| リース/ロックの粒度 | メッセージ単位(メッセージごとに異なるタイムアウトを設定・更新できる) | キュー単位 |
| バッチ受信 | あり(最大 32 件) | あり(プリフェッチ、トランザクション) |
| バッチ送信 | なし | あり |
| キューの最大サイズ | 500 TiB | 80 GB |
| 重複検出・トランザクション・DLQ・トピック | なし | あり |

- ※ 比較ページの記載のまま。Service Bus 側のロック期間の既定値は Service Bus のドキュメントも確認すること
- 出典: https://learn.microsoft.com/azure/service-bus-messaging/service-bus-azure-and-storage-queues-compared-contrasted

### Azure Functions のキュートリガー

- 失敗時、同じメッセージに対して最初の試行を含め最大 5 回実行する。5 回とも失敗すると `<元のキュー名>-poison` キューに移す
- 実行失敗時は `host.json` の `visibilityTimeout` に従って再表示する(既定 0 = すぐ再表示)
- ホストがクラッシュした場合は `visibilityTimeout` が適用できず、ストレージ側の既定 10 分後に再表示される(変更不可)
- アイドル時はランダム指数バックオフでポーリングし、トランザクションコストを抑える。最大間隔は `maxPollingInterval`
- 出典: https://learn.microsoft.com/azure/azure-functions/functions-bindings-storage-queue-trigger

</details>

## 周りの役割

- Web アプリは、レポート条件を送ってすぐ「作成中」を返す。
- ワーカーは、集計を読み、ファイルを置き、ジョブの状態を完了にする。
- 集計、ファイル置き場、ジョブの記録は、別々の役割である。

<details><summary>考える観点の例</summary>

- 分かったこと 1(同じレポートが同時に生成される)の原因を、Storage Queue のメッセージ取得の仕組み(可視性タイムアウト)を使って説明してください
- 問題 1 への対処を考えてください。「可視性タイムアウトを 15 分より長くする」だけで解決しますか? それ以外の方法(`UpdateMessage` など)も含めて、トレードオフを答えてください
    - ヒント: 分かったこと 3 との関係も考えてみてください
- 分かったこと 2(壊れたメッセージ)について、Storage Queue には Service Bus のような自動のデッドレターキューがありません。どの情報を使って、どう対処しますか? その後の運用(原因調査や再投入)も含めて答えてください
- 対処をしても、同じジョブが2回処理される可能性は残りますか? 残るなら、どこで防ぎますか?
- (おまけ)このワーカーを Azure Functions のキュートリガーに置き換えると、問題 2・3 のどの部分が楽になり、どの部分は残りますか?

</details>
