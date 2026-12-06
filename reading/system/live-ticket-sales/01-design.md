# ライブチケット販売サービス

## 動いているもの

人気アーティストの公演も扱う、座席指定のライブチケット販売。販売開始の瞬間にアクセスが殺到する。公平性（先着順）はベストエフォートでよいが、二重予約は厳密に防ぐ。

### 前提

- 機能要件
    - ログイン → 公演を選ぶ → 空席を見て座席を選ぶ → 予約（仮押さえ）→ 決済
    - 座席表は表示した時点の空きでよい（画面を開いたまま自動更新しない）
    - 仮予約は10分。10分以内に決済が終わらなければ解放する
    - 同じ座席を2人に売らない
    - 受付はベストエフォートの先着順（ミリ秒単位の順序は保証しない）
- 規模
    - 1公演 1万席
    - 販売開始直後に 10万人/分。ピークは 10,000 RPS（やり直しを含む）

### スコープ外

- 外部の決済サービスそのもの（決済の開始・結果の通知・状態の照会ができる前提）
- 公演・座席表の登録

## 同時に動く部分

### 1. 全体構成（同期の経路）

殺到するアクセスは、裏側に届く前に CloudFront・WAF・仮想待合室で絞る。待合室で入場トークンを得た人だけが API に進む。

```mermaid
flowchart LR
    User[ブラウザ] --> CF[CloudFront]
    CF --> S3[(S3<br>静的コンテンツ)]
    CF --> WAF[AWS WAF<br>Bot Control]
    WAF --> Room[仮想待合室<br>入場トークン]
    Room --> APIGW[API Gateway<br>認証・流量制限]
    APIGW <--> Cognito[Cognito<br>ユーザー認証]
```

API Gateway の後ろ:

```mermaid
flowchart TB
    APIGW[API Gateway<br>認証・流量制限]
    APIGW --> Read[Lambda<br>公演・空席参照]
    APIGW --> Book[Lambda<br>予約・決済開始]
    Read <--> Cache[(ElastiCache<br>任意の参照キャッシュ)]
    Read --> DB[(DynamoDB<br>座席・予約・Outbox)]
    Book --> DB
    Book --> Pay[外部決済]
    Pay -->|結果の通知| Hook[API Gateway<br>Webhook 専用]
    Hook --> Confirm[Lambda<br>署名検証・確定]
    Confirm --> DB
```

- WAF は CloudFront に関連付ける。待合室の入場率は、下流（Lambda・DynamoDB）の容量に合わせる（→ Q01）。
- 空席の参照と予約は Lambda を分ける。参照は区画ごとの参照データやキャッシュから返し、予約の可否は DynamoDB の正本で判定する。
- 決済の結果は、外部決済からの Webhook を専用の API Gateway で受け、署名を検証してから確定する。

### 2. データモデル

| テーブル | パーティションキー | 属性・用途 |
| --- | --- | --- |
| Seats | `EventId#SeatId` | Status, ReservationId, UserId, ExpiresAt, Version |
| Reservations | ReservationId | EventId, SeatId, UserId, Status, ExpiresAt |
| Payments | PaymentId | ReservationId, IdempotencyKey, Status |
| Events | EventId | 公演情報 |
| Tickets | ReservationId | 電子チケット |
| Outbox | EventMessageId | 未配信イベント・配信状態 |

- 座席のキーは `公演ID#座席ID`。公演IDだけをキーにすると、人気公演の全座席が1つのキーに集まる（→ Q02）。
- 空席一覧は区画別の参照データやキャッシュから取る。1万席を毎回正本から読まない（→ Q03）。
- 期限切れの仮予約を探すための GSI は、キーを時間のバケット＋シャード番号にして分散する。

### 3. 二重予約の防止

座席の確保は、DynamoDB の条件付き書き込み1回で決める。

```text
UpdateItem: Seats
  Key: EventId#SeatId
  ConditionExpression: #status = :available
  UpdateExpression: SET #status = :reserved,
                        ReservationId = :rid, ExpiresAt = :expires
```

- 実際には `TransactWriteItems` で「座席の更新（上の条件付き）」「予約の作成」「Outbox への登録」をまとめて原子的に書く。どれか1つでも失敗すれば全部書かれない。
- 条件が成り立たない（もう空いていない）ときは `409 Conflict` を返す。
- 予約リクエストには冪等性キーを付け、DB に残す。同じキーで再送されたら、前の結果をそのまま返す（→ Q04）。

### 4. 状態遷移・期限・決済

```mermaid
stateDiagram-v2
    [*] --> AVAILABLE
    AVAILABLE --> RESERVED: 条件付き書き込みで確保
    RESERVED --> PAYMENT_PENDING: 期限内に決済を開始
    PAYMENT_PENDING --> SOLD: 決済の成功を確認
    RESERVED --> AVAILABLE: 期限切れ
    PAYMENT_PENDING --> AVAILABLE: 失敗が確定・取消が完了
    SOLD --> [*]
```

- 仮予約は10分。ただし座席アイテムに DynamoDB の TTL は付けない。TTL は期限が来た瞬間に消す仕組みではなく、削除は期限から数日以内に行われる（→ Q05）。
- 解放は EventBridge の定期実行で行う。期限検索用の GSI を Query し、「予約ID・状態・期限がまだ一致する」ことを条件にして座席を AVAILABLE に戻す。
- GSI は遅れて反映されるので、予約 API でも期限を判定する（期限の切れた RESERVED は空席として扱い、条件付きで上書きする）。
- 期限内に始めた決済には猶予を認める。結果が分からない間（PAYMENT_PENDING）は解放しない。
- 決済の取りこぼしは、決済の冪等性キー・署名を検証した Webhook・決済サービスへの状態照会（定期実行の Lambda）の3つで回復する。

出典:

- TTL の削除時期（期限後、通常は数日以内）: <https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html>

### 5. 非同期処理・障害復旧

販売の確定と同じトランザクションで Outbox にイベントを書き、そこから後続の処理（チケット発行・メール・キャッシュ更新）を非同期に動かす。

```mermaid
flowchart LR
    DB[(DynamoDB<br>Outbox)] -.-> Streams[DynamoDB Streams]
    Streams -.-> Relay[Lambda<br>Outbox Relay]
    Relay -.-> SNS[SNS<br>ファンアウト]
    SNS -.-> SQS[[SQS<br>用途別キュー + DLQ]]
    SQS -.-> CacheUpd[Lambda<br>キャッシュ更新]
    SQS -.-> Ticket[Lambda<br>チケット発行]
    SQS -.-> Mail[Lambda<br>メール送信]
    Mail -.-> SES[SES]

    Cron[EventBridge<br>定期起動] -.-> Sweep[Lambda<br>期限切れ解放・決済照会]
```

- 用途ごとに SQS を分け、チケット発行・メール・キャッシュ更新を別々に再試行できるようにする。
- Streams もキューも同じイベントを2回届けうる。受け手はイベントIDで冪等にする（→ Q06）。
- 失敗し続けたものは DLQ へ。配信されないまま残った Outbox は定期的に再送する。
- メールはチケット発行の完了イベントから送る（発行前にメールが届かないように）。
- 監視（CloudWatch）: スロットリング、Lambda の同時実行数、Streams の遅延、SQS の滞留、DLQ。

### 6. 容量試算

| 前提 | 値 |
| --- | --- |
| ピーク | 10,000 RPS |
| 参照が 80%、キャッシュのヒット率 95% | DB の読み 400 回/秒（10,000 × 0.8 × 0.05） |
| 結果整合性・1件 4KB 以下 | 200 RCU 相当（結果整合性は 1 RCU で 2回） |
| 予約が 20%、3項目のトランザクション、各 1KB 以下 | 12,000 WCU 相当（2,000 × 3項目 × 2。トランザクションは1項目につき2回書く。全件成功と仮定） |

- GSI への書き込み、条件が成り立たずに失敗した書き込み、決済、再試行は別に見積もる。
- オンデマンドでも、瞬間的な負荷を無制限にさばけるわけではない。テーブルごとの容量・ホットキー・事前のウォーミングを確かめる（→ Q07）。

出典:

- RCU・WCU の数え方（4KB / 1KB 単位、結果整合性は半分）: <https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/read-write-operations.html>
- トランザクションは1項目ごとに2回の読み書きを行う: <https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html>
- 1パーティションの上限（3,000 RCU / 1,000 WCU）: <https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-partition-key-design.html>

## 問い

- Q01: 待合室を通さず API に直接来るリクエスト（入場トークンの使い回し・偽造）は、どこで止めるか。
- Q02: 座席IDが連番だと、DynamoDB のホットパーティションになるか。
- Q03: 1万席の空席一覧を、正本を読まずにどう返すか。キャッシュが古いと、利用者に何が起きるか。
- Q04: 同じ座席に100人が同時に予約したら、何人が成功するか。座席と予約の2つのテーブルの整合はどう保つか。
- Q05: DynamoDB の TTL で、10分後に仮予約を解放できるか。
- Q06: Streams やキューが同じイベントを2回届けたら、チケットが2枚発行されないか。
- Q07: オンデマンドモードにすれば、販売開始の負荷対策は要らないか。
- Q08: 期限検索用の GSI が古く、もう決済が始まった予約を拾ったら、解放してしまわないか。
