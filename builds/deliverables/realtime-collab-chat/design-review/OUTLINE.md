---
title: リアルタイムチャットシステム設計（Slack ライク）
status: OK
audience: 設計レビューの参加エンジニア（バックエンド・インフラ）
purpose: ピーク150万接続・最大10万人チャンネルに対応し、厳密な順序保証と低遅延配信（p99 500ms以内）を両立するAWSアーキテクチャの全体像と設計判断を共有する
duration: 10分（全11枚）
source:
  - README.md
  - work/01-requirements.md
  - work/02-estimation.md
  - work/03-high-level.md
  - work/04-api.md
  - work/05-data-model.md
  - work/deep-dive/scalability-and-resilience.md
  - decisions/01-websocket-gateway.md
  - decisions/02-sequence-and-fanout.md
---

# リアルタイムチャットシステム設計（Slack ライク） 構成案

## 全体の流れ

1. **導入（スライド 1〜3）**: サービス概要・機能要件・非機能要件と規模見積もりから、設計上のボトルネック（150万常時接続、5万QPSハートビート、10万人チャンネルのファンアウト）を明らかにする。
2. **基本設計（スライド 4〜7）**: AWS 全体アーキテクチャ、WebSocket 基盤の選定理由（ADR 01）、連番採番とハイブリッド・ファンアウト（ADR 02）、API・データモデル設計を示す。
3. **深掘り・耐障害性（スライド 8〜11）**: 本番運用で課題となる 3 つの限界シナリオ（10万人チャンネルのホットパーティション、Gateway 停止時の再接続ストーム、デュアルライトのクラッシュによる配信ロスト）への対策とまとめ。

## スライド一覧

### 1. タイトルスライド

- メッセージ: Slack ライクなチャンネル型リアルタイムチャットの AWS システム設計レビュー
- 内容:
  - タイトル: リアルタイムチャットシステム設計（Slack ライク）
  - サブタイトル: 150万同時接続・10万人チャンネルを支える低遅延・高可用アーキテクチャ
- 図: なし
- 話すこと: 本日は Slack のようなワークスペース・チャンネル型リアルタイムチャットシステムの AWS アーキテクチャ設計について発表します。特に大規模接続の管理、メッセージ順序保証、巨大チャンネルへのファンアウト、そして障害耐性に焦点を当てて説明します。

### 2. 要件定義：機能スコープと非機能要件

- メッセージ: チャンネル単位の厳密な順序保証と p99 500ms 以内の低遅延配信を、ピーク 150 万接続の規模で実現する
- 内容:
  - 必須機能（10項目）: メッセージ送受信、チャンネル管理、履歴取得、スレッド返信、既読・未読同期、プレゼンス（選択的購読）、オフライン差分同期、Push通知、ファイル添付、編集・削除
  - スコープ外（後半の深掘り候補）: 音声/ビデオ通話、共同編集、E2E暗号化、全文検索・リアクション・Webhook
  - 主要な非機能要件: DAU 300万人 / ピーク 150万接続、最大チャンネル人数 10万人、同一リージョン p99 500ms 以内、チャンネル単位の厳密な連番順序保証、At-least-once 配信 + 重複排除、可用性 99.95%（単一リージョン + DR）
- 図: なし（要件の要点テーブル）
- 話すこと: まず要件です。PC とスマホの同時利用を前提に、リアルタイム送受信や未読同期、スレッド、ファイル添付など基本 10 機能をスコープとします。非機能面ではピーク 150 万同時接続、最大 10 万人の全社告知チャンネル、p99 500ms 以内の配信遅延、そしてチャンネル単位で全員に同じ順序で見える厳密な順序保証がコア要件となります。

### 3. 規模見積もりと設計への示唆

- メッセージ: ハートビート（5万QPS）と大規模ファンアウト（1投稿5万配信）・ファイル帯域（1Gbps）をメイン経路から分離する必要がある
- 内容:
  - 書き込み・配信: 平均 1,400 QPS（ピーク 5,000 QPS）、通常ファンアウトはピーク 10万 msg/秒、10万人チャンネルは 1 投稿で 5万 msg のバースト
  - コネクション・プレゼンス: 150万 WebSocket 接続（30〜50タスク規模）、ハートビート 50,000 QPS（DBではなくインメモリ処理が必須）、プレゼンスは表示中・DM相手に絞り約 5,000 QPS
  - ストレージ・帯域: メッセージ 120 GB/日（44 TB/年）、添付ファイル 3 TB/日（1.1 PB/年、ピーク上り 1 Gbps）→ S3 Presigned URL 直接アップロード + CloudFront 配信が必須
- 図: なし（数値と設計への示唆の対応表）
- 話すこと: 規模見積もりから見える設計のポイントは3つです。1つ目はメッセージ書き込みピーク 5,000 QPS に対しハートビートが 10 倍の 5万 QPS あるため、DB ではなく ElastiCache 等で処理すること。2つ目は 10 万人チャンネルのバースト配信を通常パスから切り離すこと。3つ目は毎日 3TB 発生する添付ファイルを API サーバー経由にせず S3 に直接逃がすことです。

### 4. 全体アーキテクチャと通信の 3 経路分離

- メッセージ: 通信を「WebSocket」「REST API」「S3/CloudFront」の 3 経路に分離し、ステートフル層とステートレス層を切り分ける
- 内容:
  - WebSocket 経路（ALB/NLB + ECS Fargate 30〜50 tasks）: 150万常時接続の終端、リアルタイム受信、ハートビート・プレゼンス
  - REST API 経路（ALB + ECS Fargate）: メッセージ送信・編集、履歴取得、未読同期（HTTPの標準リトライ・冪等制御・WAFを活用）
  - ファイル直接経路（S3 Presigned URL + CloudFront）: クライアントからの直接アップロードと CDN 配信、S3 ライフサイクル管理
  - データ・非同期層: ElastiCache (Redis/Valkey)、DynamoDB + Streams、SQS + Lambda、SNS (Mobile Push)
- 図: `work/03-high-level.md` の「1. アーキテクチャ全体図」（スライド向けに視認性を整えた `flowchart LR`）
- 話すこと: 全体アーキテクチャです。クライアントからの通信は用途に応じて3経路に分離します。メッセージ送信や履歴取得はステートレスな REST API で受けてリトライや冪等制御を確実に効かせ、WebSocket はサーバーからのリアルタイム Push と軽量なプレゼンス・ハートビート専用にします。ファイルは S3 と CloudFront で直接やり取りします。

### 5. 設計判断①：WebSocket 接続管理基盤の選定（ADR 01）

- メッセージ: 10万人への一括配信効率と秒間5万回のハートビート処理コストから、ECS Fargate 自前 Gateway + ElastiCache Pub/Sub を採用する
- 内容:
  - 選択肢の比較:
    - 案A（採用）: ALB/NLB + ECS Fargate (WebSocket Gateway) + ElastiCache (Sharded Pub/Sub)
    - 案B: AWS AppSync / AWS IoT Core（フルマネージド Pub/Sub）
    - 案C: Amazon API Gateway WebSocket API（`@connections` API 呼び出し）
  - 採用理由:
    - グループ配信効率: API Gateway は 10万人配信に 10万回の HTTP POST が必要で破綻するが、ECS Gateway なら Redis から 30〜50 台へ 1 コピーずつ送るだけでメモリ上の接続に高速配信できる
    - ハートビート親和性とコスト: 秒間 5万回の Ping をコンテナ内で終端し、ElastiCache へバッチ TTL 延長することで従量課金爆発を防ぐ
- 図: 新規（API Gateway 方式の N 回呼び出し vs ECS Gateway + Redis Pub/Sub の集約配信の比較図 `flowchart LR`）
- 話すこと: 1つ目の重要な設計判断は WebSocket 基盤です。API Gateway WebSocket はグループブロードキャスト機能がなく、10万人への配信に10万回の API コールが必要になり 500ms 以内の要件を満たせません。一方、ECS Fargate で 30〜50 台の Gateway を立てて Redis Pub/Sub を購読させれば、Redis から最大 50 コピー送るだけで各 Gateway がローカル接続へ一斉配信でき、秒間5万回のハートビートも安価にさばけます。

### 6. 設計判断②：連番採番・永続化とハイブリッド・ファンアウト（ADR 02）

- メッセージ: Redis `INCR` + DynamoDB 保存直後の直接 Publish で低遅延を実現し、大規模チャンネルのみ SQS 非同期ワーカーへ逃がす
- 内容:
  - 連番採番と永続化: ElastiCache `INCR channel:{id}:seq` でサブミリ秒採番 → DynamoDB (`PK: channel_id, SK: seq`) に単一 `PutItem`（トランザクション不要で WCU 節約）
  - 小〜中規模チャンネル / DM: API が DB 保存直後に直接 ElastiCache `SPUBLISH`（Streams の 100〜500ms 遅延を回避し p99 500ms 以内を達成）
  - 大規模チャンネル（500人〜10万人）: Head-of-Line Blocking を防ぐため、DynamoDB Streams → SQS → 非同期ワーカー経由で Gateway の `channel:{id}` トピックへ配信
  - オフライン通知: Streams ワーカーがメンション/DM 宛先のプレゼンスを確認し、オフライン端末へ Amazon SNS (Mobile Push) 送信
- 図: `work/03-high-level.md` の「3.1 メッセージ送信シーケンス図」（小〜中規模の同期 Publish と大規模・Push の非同期分岐がわかる図）
- 話すこと: 2つ目の設計判断は、メッセージの順序採番とファンアウト方式です。チャンネルごとの連番は Redis の INCR で高速に採番し、DynamoDB に PutItem します。通常チャンネルは API サーバーが保存直後に直接 Redis Pub/Sub へ Publish することで数ミリ〜数十ミリ秒で配信します。一方、最大10万人の大規模チャンネルは通常のチャットを詰まらせないよう、DynamoDB Streams と SQS を経由して非同期ワーカーから配信するハイブリッド構成としています。

### 7. API・データモデル設計とクライアント側整合性制御

- メッセージ: `seq` ソートキーによる高速差分同期と、クライアント側の「重複排除・300ms 待機バッファ」で厳密な順序表示を保証する
- 内容:
  - DynamoDB マルチテーブル設計:
    - `Messages` (`PK: channel_id, SK: seq`): 履歴ページングもオフライン差分同期（`after_seq`）も単一パーティション `Query` で高速取得
    - `ThreadReplies` (`PK: channel_id#parent_seq, SK: reply_seq`): 親チャンネルの連番・未読数を汚染しないよう別テーブル分離
    - `ChannelMemberships` (`PK: user_id, SK: channel_id` + GSI): 起動時 `/sync` で `last_read_seq` と `mention_count` を一括取得（Slack 方式の未読表示）
  - 冪等性と順序ギャップ対策:
    - 送信時は `client_msg_id` (UUID) を Redis `SET NX` でチェックし二重投稿を防止
    - 並行書き込みで `seq=101` より先に `seq=102` が届いた場合、クライアントは **最大 300ms 待機**し、来なければ API で確認して永久欠番ならスキップ描画
- 図: `work/05-data-model.md` の「1. ER 図・テーブル関連図」
- 話すこと: データモデルとクライアント制御です。DynamoDB の Messages テーブルは channel_id を PK、連番 seq を SK とすることで、過去スクロールもオフライン復帰時の差分取得も単一 Query で一定速度で処理できます。また、並行処理で seq=102 が 101 より数ミリ秒先に届いた場合は、クライアント側で最大 300ms バッファリングして順序を整列し、DB書き込み失敗による永久欠番も安全にスキップする仕組みを備えています。

### 8. Deep Dive①：10万人チャンネルの DynamoDB ホットパーティション対策

- メッセージ: 直近 50 件の ElastiCache キャッシュと Singleflight により、3万人が同時にチャンネルを開いても DynamoDB RCU 消費をゼロにする
- 内容:
  - 課題: 10万人チャンネルで通知を見た3万人が一斉に開くと、単一パーティションの上限（3,000 RCU / 1,000 WCU）を超えてスロットリングする
  - Read 対策①（最新50件キャッシュ）: ElastiCache Sorted Set (`channel:{id}:recent_msgs`) に最新 50 件を保持し、初回表示リクエストの 100% をキャッシュ応答
  - Read 対策②（Singleflight）: キャッシュミス時も API コンテナ内で同一チャンネルへの DB Query を 1 つに統合し Cache Stampede を防止
  - Write 対策: 大規模チャンネル（`is_large_channel=true`）では Token Bucket で親チャンネル投稿を最大 50 msg/秒に制限し、反応は別パーティションの `ThreadReplies` へ誘導
- 図: `work/deep-dive/scalability-and-resilience.md` の「1.2 最新メッセージキャッシュ + Singleflight フロー図」
- 話すこと: ここからは本番運用で直面する3つの限界シナリオの深掘りです。1つ目は10万人チャンネルのホットパーティション問題です。全社告知の直後に数万人がチャンネルを開くと DynamoDB の 3,000 RCU 上限を突破してしまいます。そこで ElastiCache の Sorted Set に直近50件を常時キャッシュし、初回読み込みは100%キャッシュから返します。万が一のキャッシュミス時も Singleflight で DB アクセスを1リクエストに束ねて保護します。

### 9. Deep Dive②：WebSocket Gateway 停止時の再接続ストーム（Thundering Herd）対策

- メッセージ: 計画停止時の Jitter 付き事前移行通知と、突発切断時の `/sync` スキップにより、37,500 接続の同時再接続による雪崩を防ぐ
- 内容:
  - 課題: 150万接続 ÷ 40タスク ＝ 1タスクあたり約 37,500 接続。1台停止時に一斉再接続と全チャンネル `/sync` が走ると ALB と DynamoDB が過負荷に陥る
  - ケースA：計画停止（デプロイ・スケールイン）
    - `stopTimeout = 90s` を設定し、`SIGTERM` 受信時に ALB 新規流入を止めた上で `system.reconnect { jitter_max_sec: 45 }` を送信
    - クライアントは旧接続を維持したまま 0〜45 秒でランダムに移行（秒間約 830 接続に平準化、切断時間ゼロ）
  - ケースB：突発クラッシュ（OOM・AZ障害）
    - 初回再接続から必ず **1〜15 秒のランダム Jitter** を強制
    - **60秒未満の短時間切断**では重い `GET /sync` を呼ばず、現在開いているチャンネルのみ `after_seq` で軽量差分同期
- 図: `work/deep-dive/scalability-and-resilience.md` の「2.2 計画停止の段階的 Draining と突発切断時の軽量 Resume シーケンス図」（スライド向けに要点を絞った図）
- 話すこと: 2つ目の深掘りは、約3万7,500接続を抱える Gateway タスクが止まった際の再接続ストーム対策です。デプロイなどの計画停止では、SIGTERM 受信後にクライアントへ Jitter 付きの再接続指示フレームを送り、45秒かけて秒間830接続ずつ緩やかに別タスクへ移行させます。突発的なクラッシュ時も初回から1〜15秒の Jitter を入れ、さらに60秒以内の再接続なら重い全チャンネル同期 API をスキップして開いている画面だけ差分取得する軽量 Resume を行います。

### 10. Deep Dive③：デュアルライトの隙間でのクラッシュ・連番消失対策

- メッセージ: Fast Path（直接 Publish）に Safety Net Path（DynamoDB Streams）を重ねることで、低遅延と確実な配信保証を両立する
- 内容:
  - 課題1: `① Redis INCR` → `② DynamoDB PutItem` の直後、`③ Redis SPUBLISH` の前に API がクラッシュすると、DB には保存されたのにオンライン端末に配信されない
  - 対策1（Fast Path + Safety Net Path）:
    - 通常は API からの直接 Publish（約20ms）で即座に配信しつつ、DynamoDB Streams ワーカーからも約 300ms 後にセーフティネットとして Publish（クライアント側で `(channel_id, seq)` 重複破棄）
  - 課題2: Redis フェイルオーバーや再起動で `channel:{id}:seq` キーが消えると連番が `1` に巻き戻る
  - 対策2（Lua スクリプト + DB 強整合性復旧 + 条件付き書き込み）:
    - キー不在時は Lua スクリプトが `-1` を返し、DynamoDB から `ConsistentRead=true` で最大 `seq` を取得して `SET NX` で復旧。さらに `PutItem` 時の `attribute_not_exists(seq)` で上書きを防止
- 図: `work/deep-dive/scalability-and-resilience.md` の「3.2 Fast Path + Safety Net Path シーケンス図」
- 話すこと: 3つ目の深掘りは、Redis と DynamoDB への書き込みの隙間で起きる障害対策です。DynamoDB 保存直後に API がクラッシュして Redis Publish が飛ばない問題に対しては、API からの直接 Publish を Fast Path としつつ、裏の DynamoDB Streams からも300ミリ秒後に配信する Safety Net Path を併用します。重複分はクライアントが seq で破棄するため、通常時の20ミリ秒という速さと、クラッシュ時でも絶対に配信漏れしない信頼性を両立できます。また Redis の連番キー消失時も DynamoDB の最大 seq から安全に自動復旧します。

### 11. まとめ：要件に対するアーキテクチャの回答

- メッセージ: インメモリ高速処理と永続化・非同期ストリームの適材適所の組み合わせにより、大規模・低遅延・高信頼なチャット基盤を実現
- 内容:
  - **150万接続 & 5万QPS ハートビート**: ECS Fargate WebSocket Gateway (30〜50台) + ElastiCache バッチ TTL 更新で低コストに収容
  - **p99 500ms 以内 & 10万人ファンアウト**: 小〜中規模の直接 `SPUBLISH` (Fast Path) と、大規模チャンネルの SQS 非同期ワーカー + Gateway 集約配信のハイブリッド構成
  - **厳密な順序保証 & 配信信頼性**: Redis `INCR` + DynamoDB (`SK: seq`) + Streams Safety Net + クライアント 300ms 整列バッファ
  - **スパイク・障害耐性**: 直近50件キャッシュ + Singleflight、Graceful Draining + 軽量 Resume、Lua 連番自動復旧
- 図: なし
- 話すこと: まとめです。本設計では、150万接続と秒間5万回のハートビートを ECS Gateway と ElastiCache で効率的に受け止め、小規模チャンネルの直接 Publish と大規模チャンネルの非同期集約配信を組み合わせることで p99 500ms 以内の低遅延を実現しました。さらに、ホットパーティション対策や再接続ストーム対策、Streams による配信補完を組み込むことで、大規模なスパイクや単一コンポーネント障害にも耐えうる実践的なアーキテクチャとなっています。

## 確認事項

- **想定する聞き手・目的・発表時間**: 「設計レビューの参加エンジニア向け」「約10分（全11枚）」と仮置きしましたが、枚数の増減や重点を置きたいパート（例：Deep Dive をもっと詳しく／もっとコンパクトに、など）はありますか？
- **資料フォルダ名**: `builds/realtime-collab-chat/deliverables/design-review/` としましたが、この名前でよいでしょうか？
- この構成案（`OUTLINE.md`）で問題なければ **OK** とお伝えください（その後、`slides.md` と `pptx` の作成に進みます）。

