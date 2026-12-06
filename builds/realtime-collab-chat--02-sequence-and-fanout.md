---
type: Build Note
status: recorded
build: realtime-collab-chat
---

# ADR 02: メッセージ連番採番・永続化とファンアウト方式

## 段

### 背景

要件として「チャンネル単位で全員に厳密に同じ順序でメッセージが見えること」「送信成功を返したメッセージは失わないこと」「同一リージョン内 p99 500ms 以内の配信遅延」が求められている。また、10 万人規模の巨大チャンネルと数人の DM が混在する。

### 選択肢

#### 1. 連番(シーケンス番号)採番と永続化

- **案 1-A: ElastiCache (Redis) `INCR` で採番 + DynamoDB に永続化**
  - `INCR channel:{id}:seq` でアトミックに連番を取得し、`PK: channel_id, SK: seq` で DynamoDB に `PutItem` する。
- **案 1-B: DynamoDB のトランザクション / 条件付き更新のみで採番 + 永続化**
  - DynamoDB 上のチャンネルメタデータアイテムの `last_seq` をアトミックカウンタで更新しつつメッセージを挿入する。

#### 2. 永続化からリアルタイム配信への連携

- **案 2-A: API サーバーが DynamoDB 保存直後に ElastiCache Pub/Sub へ直接 Publish (非同期処理のみ DynamoDB Streams)**
- **案 2-B: リアルタイム配信も含め、すべて DynamoDB Streams → Lambda 経由で Publish**

#### 3. ファンアウト方式

- **案 3-A: ハイブリッド方式(小〜中規模は同期 Pub/Sub、大規模チャンネルは SQS 非同期ワーカー + Gateway グループ購読)**
- **案 3-B: 全チャンネル同一の同期ファンアウト**

## 決めたこと

- 採番・永続化: **案 1-A (ElastiCache `INCR` + DynamoDB)**
- 配信連携: **案 2-A (API から直接 Publish + DynamoDB Streams で Push 通知等を非同期処理)**
- ファンアウト: **案 3-A (ハイブリッド方式)**

## 理由

1. **低遅延と DB 負荷の分離**:
   - Redis `INCR` はサブミリ秒で完了し、DynamoDB 側でトランザクション(2 倍の WCU 消費とロック競合)を使わずに単純な `PutItem` だけで永続化できる。
   - API サーバーが `PutItem` 成功直後に Redis へ Publish することで、DynamoDB Streams のポーリング遅延(100〜500ms)を回避し、p99 500ms 以内を余裕をもって達成できる。
2. **大規模チャンネルによる Head-of-Line Blocking の防止**:
   - 10 万人チャンネルの投稿を通常の同期パスで処理すると、該当 API ワーカーや Gateway の書き込み処理が詰まり、他チャンネルの遅延を引き起こすため、SQS 経由で非同期ワーカーにオフロードするハイブリッド方式が安全。

### トレードオフ・対策

- **Redis 揮発・フェイルオーバー時の連番巻き戻り**:
  - Redis 上に `channel:{id}:seq` キーが存在しない(キャッシュミス / 再起動直後)場合は、DynamoDB に対して `PK = channel_id, ScanIndexForward = false, Limit = 1` で最大 `seq` を取得し、`SETNX` / Lua スクリプトで初期化する。
- **並行書き込み時の連番の逆転・欠番**:
  - `seq=101` の API タスクが DB 書き込みに遅延または失敗し、`seq=102` が先に到着するケースがあり得る。この扱いは API / データモデル設計で定義する。
