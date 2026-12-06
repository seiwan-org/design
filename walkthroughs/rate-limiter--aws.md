---
type: Walkthrough
status: answered
kind: variant
base: rate-limiter
axis: aws
---

# API レート制限: AWS

## 変える軸

[base](rate-limiter.md) の設計を AWS のマネージドサービスで具体化したもの。

### base との違い

- 追加・変更した要件
    - 前段に IP 単位の粗い制限を足す(API キーを持たない大量通信で、Redis まで負荷を届かせないため。base Q15 の改善案の一部)
- 具体化した対象
    - ロードバランサ → ALB(+ AWS WAF のレートベースルール)
    - API サーバ → ECS on Fargate(複数 AZ)
    - Redis → ElastiCache Serverless for Valkey
    - ルール DB(RDB) → DynamoDB(オンデマンド)
- base の前提(要件・規模・スコープ外)は、ここに書いたもの以外そのまま引き継ぐ
    - 想定リージョンは東京(ap-northeast-1)。料金は公式ページの us-east-1 の例を目安として使う

### スコープ外

- API キーの発行・保存の仕組み: base と同じくスコープ外
- IaC(CDK / Terraform)の全文: 構成の理解が主題のため、設定値だけを表で示す
- マルチリージョン: base と同じ(→ Q13)

### 読み方

1. [base の WALKTHROUGH.md](rate-limiter.md) を読んでいる前提
2. [WALKTHROUGH.md](rate-limiter--aws.md) を読む
3. 分からないことをそのまま質問する(浮かばなければ [QUESTIONS.md](rate-limiter--aws.md) から選ぶ)
4. 回答は [QA.md](rate-limiter--aws.md) に溜まっていく

### 進捗

- 質問集: 0 / 13 問
- 自由質問: 0 件

### 関連

- 外部プロバイダ側のレート制限を含む通知配信(クイズ): [queue-notification-problem](../quiz/queue-notification-problem.md)

## 差分

**設計: API レート制限(AWS)**

base: [../base/WALKTHROUGH.md](rate-limiter.md)

### 1. base との対応

| base の要素 | このバリアント | 変えた理由 | 関連質問 |
| --- | --- | --- | --- |
| ロードバランサ | ALB + AWS WAF(レートベースルール) | IP 単位の粗い制限を ALB の手前で済ませ、ECS と Valkey に届く量を減らす | Q01, Q06 |
| API サーバ | ECS on Fargate(3 AZ に分散) | ステートレスなコンテナをサーバ管理なしで横に増やせる | — |
| Redis | ElastiCache Serverless for Valkey | Lua(`EVALSHA`)が使え、容量計画・AZ 冗長・パッチ当てを任せられる | Q02, Q04 |
| ルール DB(RDB) | DynamoDB(オンデマンド) | 読み方が「API キーで 1 件引く」だけなので KV で足りる | Q05 |
| (無し) | CloudWatch メトリクス | 429 の数と fail-open の回数を見張る | Q08 |

アプリ内の判定ロジック(トークンバケット、Lua 1 回、fail-open、ルールの 60 秒キャッシュ)は base のまま。API Gateway の使用量プランは**使わない**(→ Q03)。

### 2. 全体構成

```mermaid
flowchart LR
    Client[クライアント] --> WAF[AWS WAF<br/>IP ごと 5 分で N 回]
    WAF --> ALB[ALB]
    ALB --> ECS[ECS on Fargate<br/>API タスク × 複数・3 AZ]

    ECS -->|EVALSHA<br/>TLS| VK[(ElastiCache Serverless<br/>for Valkey)]
    ECS -->|GetItem<br/>キャッシュミス時| DDB[(DynamoDB<br/>api_key_rule)]
    ECS -.->|メトリクス| CW[CloudWatch]
```

- 制限は 2 段。WAF は **IP 単位・分単位の粗い上限**で、ECS の判定は **API キー単位の正確な上限**(→ Q01)
- Valkey は Serverless なので、アプリから見えるのは 1 つのエンドポイントだけ。裏ではプロキシがシャードに振り分ける(→ Q02)
- ECS・Valkey・DynamoDB はすべて VPC 内(DynamoDB は VPC ゲートウェイエンドポイント経由)。Valkey は Serverless なので通信は常に TLS

### 3. 変わったフロー

#### 3.1 許可されるリクエスト(AWS のサービス名で)

```mermaid
sequenceDiagram
    participant C as クライアント
    participant W as WAF + ALB
    participant A as ECS タスク
    participant V as Valkey(Serverless)
    participant D as DynamoDB

    C->>W: リクエスト(API キー付き)
    Note over W: IP の直近 5 分の回数が<br/>上限未満なら通す
    W->>A: 転送
    alt ルールがメモリに無い
        A->>D: GetItem(api_key)
        D-->>A: rate_per_min=60, burst=10
    end
    A->>V: EVALSHA sha 1 rl:{key} 60 10 600000
    Note over V: プロキシ → キーのシャードで実行
    V-->>A: [1, 7, 0]
    A-->>C: 200 + X-RateLimit-Remaining: 7
```

- WAF の判定は base のトークンバケットとは別物。直近の評価ウィンドウ内の回数を見る(→ Q06)
- Valkey へのコマンドにはクライアント側のタイムアウト(例 10ms)をかけ、超えたら fail-open で通す(→ Q08)

#### 3.2 WAF で止まるリクエスト

```mermaid
sequenceDiagram
    participant C as クライアント
    participant W as WAF + ALB
    participant A as ECS タスク

    C->>W: リクエスト
    Note over W: IP の回数が上限超え
    W-->>C: 429(カスタムレスポンス)
    Note over A: ECS にも Valkey にも届かない
```

- WAF のブロックは既定で 403。base と揃えるため、カスタムレスポンスで 429 を返す設定にする
- ここで止まった分は Valkey の ECPU を消費しない(→ Q09)

### 4. サービス固有の詳細

#### 4.1 設定値

| 項目 | 設定・値 | 理由・出典 | 関連質問 |
| --- | --- | --- | --- |
| WAF 評価ウィンドウ | 300 秒(5 分) | 選べるのは 60 / 120 / 300 / 600 秒で既定は 300。正確さは求めず、極端な IP だけ止める([WAF rate-based settings](https://docs.aws.amazon.com/waf/latest/developerguide/waf-rule-statement-type-rate-based-high-level-settings.html)) | Q06 |
| WAF 上限 | 例: IP ごと 5 分で 3,000 回(= 10 回/秒) | 有料プランの 600 回/分を 1 IP から使っても引っかからない値。最小設定は 10。上限ちょうどでは止まらない(同上) | Q06 |
| WAF 集計キー | 送信元 IP | ALB の手前なので IP は信頼できる。CloudFront を挟むなら `X-Forwarded-For` を指定(同上) | — |
| Valkey 種別 | ElastiCache Serverless for Valkey | `EVAL` / `EVALSHA` / `SCRIPT LOAD` がサポート対象。`SCRIPT FLUSH` は no-op でスクリプトキャッシュはサービスが管理([Supported commands](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/SupportedCommands.html)) | Q04 |
| Valkey 可用性 | 複数 AZ に自動で複製、SLA 99.99% | 障害ノードは自動で置き換え([How ElastiCache works](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/WhatIs.corecomponents.html)) | Q07 |
| Valkey 接続 | 1 エンドポイント(プロキシ経由)、TLS 必須 | クライアントがクラスタのトポロジーを追わなくてよい(同上) | Q02 |
| コマンドタイムアウト | 10ms、失敗時は fail-open | 判定の p99 5ms 目標に対し、たまの遅延は許容しつつ API を待たせ続けない | Q08 |
| `NOSCRIPT` 対策 | `EVALSHA` が `NOSCRIPT` なら `EVAL` で再送 | スクリプトキャッシュはサービス管理なので、スケールやノード交換で消えうる前提にする | Q07 |
| DynamoDB | オンデマンド、PK = `api_key` | キャッシュミスは最大でも 5 万キー ÷ 60 秒 ≒ 830 回/秒。キャパシティ計画が不要な量 | Q05 |

#### 4.2 アプリ側の呼び出し(実装例)

Valkey で動かすスクリプトは base と同じもの([../base/LUA_SCRIPT.md](rate-limiter.md))。ここでは ECS タスク(Node.js + iovalkey)側の呼び出しだけを示す。ルールの取得は省略。

```ts
import Valkey from "iovalkey";

const vk = new Valkey.Cluster([{ host: process.env.VALKEY_ENDPOINT!, port: 6379 }], {
  dnsLookup: (addr, cb) => cb(null, addr), // Serverless のエンドポイントは TLS 証明書のホスト名で繋ぐ
  redisOptions: { tls: {}, commandTimeout: 10 },
});
vk.defineCommand("tokenBucket", { numberOfKeys: 1, lua: LUA_SOURCE }); // EVALSHA → NOSCRIPT なら EVAL

export async function check(apiKey: string, rule: { ratePerMin: number; burst: number }) {
  try {
    const [allowed, remaining, retryAfter] = await (vk as any).tokenBucket(
      `rl:{${apiKey}}`, rule.ratePerMin, rule.burst, 600_000, // TTL 10 分
    );
    return { allowed: allowed === 1, remaining, retryAfter };
  } catch {
    metrics.increment("ratelimit.fail_open"); // CloudWatch に出して見張る
    return { allowed: true, remaining: -1, retryAfter: 0 }; // fail-open(base Q12)
  }
}
```

- キーを `rl:{api_key}` と波かっこで囲むのはハッシュタグ。今は 1 キーなので不要だが、日次バケットを足したとき同じスロットに載せるため(base Q18)

#### 4.3 料金の目安(us-east-1)

| 項目 | 前提 | 計算 | 1 か月(730 時間) |
| --- | --- | --- | --- |
| Valkey データ保存 | 実データは数 MB だが最小課金 100 MB | 0.1 GB × $0.084/GB-時 | 約 $6 |
| Valkey ECPU | 平均 2,000 req/秒。Lua は GET の約 3 倍の vCPU と**仮定**して 3 ECPU/回 | 2,000 × 3,600 × 3 = 2,160 万 ECPU/時 × $0.0023/100 万 | 約 $36 |

- 単価は [ElastiCache 料金](https://aws.amazon.com/elasticache/pricing/) の例(Valkey: $0.084/GB-時、$0.0023/100 万 ECPU、最小 100 MB)。東京は少し高い
- 「Lua 1 回 = 3 ECPU」は仮定。実際は CloudWatch の `ElastiCacheProcessingUnits` で測って直す(→ Q09)
- WAF・ALB・Fargate・DynamoDB の料金は別途。DynamoDB の読み取りはルールのキャッシュミス時だけなので小さい

### 5. 設計判断の要約

| 論点 | 選んだもの | 主な理由 | 関連質問 |
| --- | --- | --- | --- |
| API キー単位の制限 | アプリ内 + Valkey(base のまま) | API Gateway の使用量プランはベストエフォートで、アカウント全体の既定上限 10,000 RPS がピークと同じ | Q03, Q11 |
| IP 単位の制限 | WAF レートベースルール | アプリに届く前に止められ、Valkey の ECPU を使わない | Q01, Q06 |
| Valkey の形態 | Serverless | 規模が小さく(数 MB・平均 2,000 回/秒)、ノード選定より運用の手間を減らしたい | Q04, Q09 |
| ルールの正本 | DynamoDB | 1 件引くだけで JOIN も集計も無い | Q05, Q12 |
| 障害時 | タイムアウト 10ms で fail-open | base の方針どおり。CloudWatch で fail-open の回数を見張る | Q07, Q08 |

## 問い

**質問集**

質問が浮かばないときはここから選ぶ。「Q03 教えて」のように ID で聞けばよい。回答は [QA.md](rate-limiter--aws.md) に記録される。

### 理解確認

- [ ] Q01: WAF とアプリ内の判定は、それぞれ何を単位に、どんな方式で数えている?両方が必要なのはなぜ?
- [ ] Q02: Serverless のエンドポイントは 1 つだけなのに、`rl:{api_key}` はどこで実行される?

### なぜ

- [ ] Q03: API Gateway の使用量プラン(API キーごとのスロットリング)を使わないのはなぜ?
- [ ] Q04: ノードベースの ElastiCache ではなく Serverless を選んだのはなぜ?どうなったら逆転する?
- [ ] Q05: ルール DB を RDS / Aurora ではなく DynamoDB にしたのはなぜ?

### エッジケース

- [ ] Q06: WAF の評価ウィンドウ(最短 60 秒)は、上限を超えた IP をどれくらい遅れて止め、いつ解除する?

### 障害

- [ ] Q07: Serverless のスケールやノード交換の最中、`EVALSHA` と判定結果はどうなる?
- [ ] Q08: コマンドタイムアウトを 10ms にした根拠は?短すぎ・長すぎると何が起きる?

### スケール

- [ ] Q09: ピーク 10 万 req/秒になったら ECPU 料金はいくらになり、ノードベースとどちらが安い?
- [ ] Q10: 1 つの API キーに集中する負荷(base Q15 のホットキー)に、Serverless の自動スケールは効く?

### 別の設計

- [ ] Q11: API Gateway + Lambda オーソライザーで判定し、ECS には通ったものだけ渡す構成と比べると?
- [ ] Q12: Valkey を使わず、DynamoDB の条件付き書き込みでトークンバケットを作ったら?

### 発展

- [ ] Q13: マルチリージョン(東京 + 大阪)で同じ上限をかけるなら、Valkey をどう持つか?

## 学習者の答え

**質問と回答**

### F01: 「EVALSHA sha 1 `rl:{key}` 60 10 600000」とは?

**結論**: 「Valkey にあらかじめ登録してあるトークンバケットの Lua スクリプトを、キー `rl:{key}`、引数 60 / 10 / 600000 で実行する」コマンド。判定 1 回につき送るのはこの 1 コマンドだけ。

| 部分 | 意味 | スクリプト内での受け取り |
| --- | --- | --- |
| `EVALSHA` | 登録済みスクリプトを SHA1 ハッシュで指定して実行 | — |
| `sha` | スクリプト本文の SHA1(40 文字の 16 進数)。図では省略 | — |
| `1` | この後に続く引数のうち、先頭何個が**キー**か(numkeys) | — |
| `rl:{key}` | バケットのキー。`{key}` は API キー(例 `rl:{ak_123}`) | `KEYS[1]` |
| `60` | 1 分あたりの回数(rate_per_min) | `ARGV[1]` |
| `10` | バースト = バケットの容量 | `ARGV[2]` |
| `600000` | キーの TTL(ミリ秒)= 10 分 | `ARGV[3]` |

返り値 `[1, 7, 0]` は「許可(1)・残り 7 トークン・待ち 0 秒」。スクリプト本体と入出力の表は [../base/LUA_SCRIPT.md](rate-limiter.md)。

**理由**:

- **`EVAL` ではなく `EVALSHA`**: `EVAL` は毎回スクリプト本文(数百バイト)を送る。`EVALSHA` は 40 文字のハッシュだけで済み、ピーク 10,000 回/秒でも転送量が小さい。サーバ側に無ければ `NOSCRIPT` エラーが返るので、そのときだけ `EVAL` で本文ごと送り直す(4.1 の `NOSCRIPT` 対策。iovalkey の `defineCommand` がこれを自動でやる)
- **numkeys(`1`)でキーを分けて書く**: Valkey は `KEYS` 側を見てどのスロット(シャード)で実行するかを決める。Serverless のプロキシもこれでルーティングする。キーを `ARGV` に紛れ込ませるとシャードが分からず、クラスタで正しく動かない
- **rate / burst を毎回引数で渡す**: ルールは DynamoDB にあり、ECS のメモリにキャッシュしている。Valkey にはルールを持たせないので、プラン変更時に Valkey を更新する処理が要らない(base Q10)
- **TTL 10 分**: しばらく使われない API キーのバケットを自動で消し、メモリを食い続けないため。burst 10・60 回/分なら 10 秒で満タンに戻るので、10 分放置されたキーは消しても「満タンから」と同じ結果になる

**トレードオフ**:

- `EVALSHA` はスクリプトキャッシュが消えると初回だけ `NOSCRIPT` → `EVAL` の往復が 1 回増える。Serverless ではキャッシュをサービスが管理しており、スケールやノード交換で消えうる(Q07)
- TTL は「満タンに戻るまでの時間(burst ÷ rate)」より長くしないと、消えたときに途中のトークン数が失われて満タン扱いになり、本来より多く通してしまう。プランで burst を大きくするなら TTL も見直す

**次に聞くと良い質問**: Q04(Serverless で Lua が使えるか・制約), Q07(ノード交換時にスクリプトやバケットはどうなるか)
