---
type: Build Note
status: recorded
build: realtime-collab-chat
---

# ADR 01: WebSocket 接続管理基盤の選定(AWS)

## 段

### 背景

ピーク時 150 万同時接続、通常ファンアウト 10 万 msg/秒、最大 10 万人規模のチャンネルへのブロードキャストを AWS 上で実現する必要がある。
AWS において WebSocket を扱う複数の選択肢から、スケーラビリティ・レイテンシ・コストの観点で最適な構成を選定する。

### 選択肢

#### 案 A: ALB/NLB + Amazon ECS (Fargate) 自前 WebSocket Gateway + ElastiCache (Redis) Pub/Sub

- ステートフルな WebSocket Gateway コンテナを ECS Fargate で稼働(30〜50 タスク規模)させ、裏側の ElastiCache (Sharded Pub/Sub) でタスク間のメッセージをルーティングする。

#### 案 B: AWS AppSync (Events / GraphQL Subscriptions) または AWS IoT Core

- フルマネージドの Pub/Sub WebSocket サービスを利用し、チャンネルをトピックとして購読させる。

#### 案 C: Amazon API Gateway (WebSocket API)

- API Gateway で WebSocket 接続を終端し、接続 ID を DynamoDB 等で管理、配信時は `@connections` (`PostToConnection`) API を呼び出す。

## 決めたこと

**案 A (ALB/NLB + Amazon ECS WebSocket Gateway + ElastiCache Pub/Sub)** を採用する。

## 理由

1. **グループ一括配信(ファンアウト)の効率**:
   - 案 C (API Gateway WebSocket) にはグループブロードキャスト機能がなく、10 万人に配信するには `PostToConnection` HTTP API を 10 万回呼び出す必要があり、レイテンシ(p99 500ms 以内)と API スロットリングの面で成立しない。
   - 案 A であれば、Redis から Gateway タスク(30〜50 台)へ 1 回ずつコピーを送るだけで、各 Gateway がメモリ上の接続リストに対して高速に WebSocket フレームを書き出せる。
2. **プレゼンス・ハートビート処理との親和性**:
   - 秒間 50,000 回のハートビートを毎回 Lambda やマネージドメッセージ課金に乗せると莫大なコストになる。ECS コンテナ上で終端し、数秒分をまとめて ElastiCache にバッチ更新する方が圧倒的に効率が良い。
3. **コストと柔軟性**:
   - 150 万常時接続・月間数十億配信の規模では、案 B / 案 C の従量課金(接続分単価 + メッセージ数単価)よりも ECS Fargate + ElastiCache の固定インスタンス/タスク課金の方がコスト予測性と単価に優れる。

### トレードオフ・対策

- **デメリット**: コンテナのスケールインやデプロイ時に WebSocket の一斉切断(Thundering Herd)が発生しうる。
- **対策**: ECS タスク停止時の SIGTERM を契機に、対象タスク上のクライアントへ「再接続ジッター指示フレーム(例: 1〜30 秒のランダム待機後に再接続)」を送信する Graceful Draining を実装する。
