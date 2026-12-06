---
authors: [se4ki6]
created: 2026-11-21
updated: 2026-12-06
---

# アンケート回答者への抽選と当選通知

お題: [アンケート回答者への抽選と当選通知](../../../practice/system/survey-lottery.md)

> 補足（AI）: 元の回答は構成図1枚（レビュー指摘付き）だけだった。図に書かれていたことを文章と Mermaid に起こしている。

## 回答

![回答用紙が次々と抽選機に入り、時計の下で回る抽選機から当選の封筒が1通だけ飛び出して、1人に届く](img/lottery-drum.webp)

### 構成

回答の受付と、抽選・当選通知を分ける。受付は API Gateway と Lambda で回答を RDS に保存するだけにし、抽選とメール送信は EventBridge が1時間に1回起動するバッチの Lambda にまとめる。フォームの画面は S3 の静的サイトを CloudFront で配信する。

```mermaid
flowchart TB
    User(["ユーザー"])
    Browser["ブラウザ"]

    subgraph Form["フォームの表示"]
        CF["CloudFront<br>CDN 配信"]
        S3[("S3<br>静的サイト")]
    end

    subgraph Accept["回答の受付"]
        APIGW["API Gateway<br>回答受付 API"]
        Reg["Lambda<br>回答登録"]
    end

    RDS[("RDS<br>回答テーブル")]

    subgraph Draw["抽選・当選通知（1時間に1回）"]
        EB["EventBridge Scheduler"]
        Batch["Lambda<br>抽選・メール送信バッチ"]
        SES["SES<br>メール配信"]
    end

    User --> Browser
    Browser -->|フォーム取得| CF
    CF --> S3
    Browser -->|回答データの送信| APIGW
    APIGW --> Reg
    Reg -->|INSERT| RDS
    EB -->|起動| Batch
    RDS <-->|SELECT・UPDATE| Batch
    Batch -->|送信依頼| SES
    SES -.->|当選通知メール| User
```

- 抽選とメール送信は1つの Lambda にまとめる。分けると障害のリスクが増え、2つの処理の時間差も考えなければならなくなる。
- バッチの起動は EventBridge Scheduler の cron 式 `cron(0 * * * ? *)`（毎時0分）。

### 抽選バッチの流れ

```mermaid
sequenceDiagram
    participant EB as EventBridge
    participant L as Lambda（抽選・メール送信）
    participant DB as RDS（回答テーブル）
    participant SES as SES

    EB->>L: 1時間に1回起動
    L->>DB: ① SELECT … WHERE ステータス = 未抽選
    L->>L: ② 抽選
    L->>SES: ③ 当選者へのメール送信を依頼
    L->>DB: ④ UPDATE ステータス（抽選済み・送信済み）
```

> 補足（AI）: 元の図の番号は ①②④ で、③が書かれていなかった。図の中で番号の無い処理は「SES へ送信依頼」だけで、④の更新後の値に「送信済み」があるので、③をメール送信と読んだ。

### データの持ち方

| テーブル | 列 |
| --- | --- |
| 回答テーブル（RDS） | ID、回答欄（設問ごと）、ステータスフラグ |

- ステータスフラグで「未抽選」の回答だけを抽選の対象にする。抽選したら「抽選済み」、メールを送ったら「送信済み」に更新する。

## 振り返り

- **良かった判断**
  - 回答の受付（INSERT だけ）と抽選・通知（定期バッチ）を分けたこと。回答が集中しても、受付は抽選の重さに引きずられない。
  - ステータスフラグで未抽選の回答だけを選ぶので、バッチが毎時動いても同じ回答を2回抽選しない。
- **残った問い**
  - 入力されたメールアドレスを、どこで・何を検証するか（形式だけか、届くことまで確かめるか）。届かないアドレスに当選メールを送ったらどうなるか。
  - 同じメールアドレスからの複数の回答を許すか。許さないなら、受付と抽選のどちらで、どうやって判別するか。
  - ③のメール送信が成功した後、④の UPDATE の前にバッチが落ちたら、次の回でもう一度同じ人に当選メールが届かないか。逆に、UPDATE を先にしたらどうなるか。
  - 「抽選済み」と「送信済み」は、落選者と当選者でどう使い分けるか。落選した回答は「抽選済み」で止まるのか。
  - 回答登録の Lambda が告知直後に大量に同時実行されたとき、RDS への接続数は足りるか。
- **次に試すなら**
  - 当選数に上限がある抽選（期間の終わりに、全回答から N 人を選ぶ）に変えたときの設計。
  - 回答から抽選結果が出るまでの待ち時間を、1時間から数分に縮めるとしたら何を変えるか。
