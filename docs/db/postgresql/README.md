---
summary: 高機能なオープンソース RDB。権限(ロール・RLS)、拡張(pg_trgm など)、レプリケーションまで 1 つで賄える範囲が広い
category: db
level: 中級(SQL・トランザクション・インデックスの基本は理解済み)
status: 未読
---

# PostgreSQL

## 一言でいうと

**「MVCC と WAL を土台に、権限・インデックス・レプリケーションを組み合わせて育てていけるオープンソース RDB」**。
小さく始めて、検索・キュー・時系列のような用途まで、別の製品を足す前に PostgreSQL の機能で粘れる範囲が広い。

## 何を解決するか

- トランザクションと制約で、データの正しさを DB 側で守る
- ロールと Row Level Security で「誰がどの行を触れるか」を DB 側で強制する
- インデックスの種類が豊富で、あいまい検索や時系列にも専用の手が打てる
- レプリカで読み取りのスケールと可用性を確保する

## いつ使う / 使わない

| 使う | 使わない(別の製品を足す) |
| --- | --- |
| 業務データの正本、整合性が重要なデータ | 単一ノードに収まらない書き込み量(→ シャーディング製品) |
| 中規模までの検索・サジェスト | 形態素解析・スコアチューニングが要る本格検索(→ 検索エンジン) |
| 中規模までの時系列、ジョブキュー | 大規模なストリーム基盤(→ Kafka など) |
| マルチテナント SaaS の共有 DB | 超低レイテンシのカウンタ・ランキング(→ [Redis](../redis/README.md)) |

## 読む順番

1. [01-overview.md](01-overview.md): 全体像(プロセス、MVCC、WAL、VACUUM)。以降の章の土台
2. [02-roles-and-privileges.md](02-roles-and-privileges.md): ロールと権限。サービス間・人の権限をどう分けるか
3. [03-row-level-security.md](03-row-level-security.md): Row Level Security。マルチテナントの行分離と落とし穴
4. [04-pg-trgm.md](04-pg-trgm.md): pg_trgm。あいまい検索と、日本語での注意点
5. [05-scaling-under-load.md](05-scaling-under-load.md): 負荷に耐える道具箱(接続プール、インデックス、VACUUM、パーティション)
6. [06-replication.md](06-replication.md): レプリカ(物理・論理、同期、遅延、フェイルオーバー)
7. [QA.md](QA.md): 質問と回答のログ

## 設計サンプル(読み解き)

解説で学んだ機能を、実際のシステム設計の中で読む。軸と難易度で選べる。

| 題材 | 主な軸 | 使う機能 | level |
| --- | --- | --- | --- |
| [EC の共有 DB 権限設計](../../../walkthroughs/ec-shared-db-roles.md) | 権限 | ロール、スキーマ、既定権限、ビュー | 初級 |
| [商品検索](../../../walkthroughs/product-search.md) | 負荷(検索) | pg_trgm、GIN、正規化列 | 初級〜中級 |
| [記事メディアの読み取り分散](../../../walkthroughs/media-read-replicas.md) | レプリカ | ストリーミング、遅延対策、read-your-writes | 中級 |
| [マルチテナント SaaS](../../../walkthroughs/saas-multi-tenant.md) | 権限 × 負荷 | RLS、PgBouncer、ノイジーネイバー対策 | 中級〜上級 |
| [IoT テレメトリ](../../../walkthroughs/iot-telemetry.md) | 負荷(書き込み) | パーティション、BRIN、ロールアップ | 中級〜上級 |
| [決済台帳の高可用構成](../../../walkthroughs/payment-ledger-ha.md) | レプリカ × 耐久 | 同期レプリケーション、Patroni、PITR | 上級 |

## 前提バージョン

- **PostgreSQL 18** を前提に書いている(18.6 時点)。バージョン依存の挙動は本文中で明記する
- 2026-10-15 に **PostgreSQL 19 RC 1** が公開された。関連する新機能は「19 では」と書き分ける
- 14 系は 2026-11-12 で公式サポート終了([Versioning Policy](https://www.postgresql.org/support/versioning/))
- 本文中の「検証」は、PostgreSQL 18.6(Windows x64 の公式バイナリ、ローカル環境)で実際に実行して確認した結果。実行計画やサイズは傾向を見るためのもので、性能の保証値ではない
