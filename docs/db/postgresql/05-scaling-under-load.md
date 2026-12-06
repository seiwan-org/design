# 05. 負荷に耐える道具箱

負荷が増えたときに PostgreSQL 単体でどこまで粘れるか。**安い手から順に打つ**のが原則。

## 1. 打つ順番

```mermaid
flowchart TB
  A["1. 測る<br/>pg_stat_statements"] --> B["2. クエリとインデックス"]
  B --> C["3. 接続プール"]
  C --> D["4. VACUUM と HOT"]
  D --> E["5. パーティション"]
  E --> F["6. 読み取りレプリカ"]
  F --> G["7. キャッシュ・機能分離"]
  G --> H["8. シャーディング"]
```

上ほどコストが小さく、下ほどシステムの複雑さが増える。

## 2. 測る

| 見るもの | 分かること |
| --- | --- |
| `pg_stat_statements` | 累積時間の長いクエリ(正規化されて集計) |
| `EXPLAIN (ANALYZE, BUFFERS)` | 実行計画とページの読み取り量 |
| `pg_stat_activity` | 今何をしているか、何を待っているか |
| `pg_stat_user_tables` | 不要行、VACUUM の最終実行、HOT 比率 |
| `pg_locks` | ロック待ちの連鎖 |

`pg_stat_statements` は `shared_preload_libraries` への追加と再起動が要る。

## 3. インデックスの選び方

| 種類 | 向くもの | 例 |
| --- | --- | --- |
| B-tree | 等価、範囲、ソート | `WHERE id = ?`、`ORDER BY created_at` |
| GIN | 1 行に複数の値 | 配列、JSONB、[pg_trgm](04-pg-trgm.md) |
| GiST | 範囲の重なり、近傍 | 予約期間、地理情報 |
| BRIN | 物理順に並ぶ巨大テーブル | 時系列の `ts` |

便利な形:

```sql
-- 部分インデックス: 未処理だけを索引(小さく速い)
CREATE INDEX ON jobs (created_at) WHERE status = 'queued';

-- カバリング: テーブルを読まずに返す(Index Only Scan)
CREATE INDEX ON orders (user_id, created_at DESC) INCLUDE (total);

-- 本番ではロックを避けて作る
CREATE INDEX CONCURRENTLY ON orders (user_id);
```

- インデックスは書き込みを遅くし、HOT を妨げる。**使われていないものは消す**(`pg_stat_user_indexes.idx_scan`)
- 18 の **skip scan** で、複合 B-tree の先頭列を指定しないクエリにも使える場面が増えた

### BRIN の威力(検証)

400 万行、`ts` の順に挿入したパーティションでのサイズ比較:

| 対象 | サイズ |
| --- | --- |
| テーブル本体 | 199 MB |
| 主キー `(device_id, ts)` | 164 MB |
| B-tree `(ts)` | 86 MB |
| BRIN `(ts)`、`pages_per_range=32` | **40 kB** |

BRIN はページ範囲ごとの最小値・最大値だけを持つので極端に小さい。ただし物理順と値の順が揃っていることが前提で、順序がばらばらだと絞れない。

## 4. 接続プール

`max_connections` を増やすのは最後の手段。**同時に実行中のクエリ数**はコア数の数倍で頭打ちになる。

見積もりにはリトルの法則を使う。

```
同時実行数 = 秒間クエリ数 × 平均実行時間
例: 2,000 QPS × 5 ms = 同時実行 10
```

```mermaid
flowchart LR
  A1[アプリ 50 台<br/>各 20 接続] -->|1,000 接続| P[PgBouncer<br/>transaction モード]
  P -->|50 接続| DB[(PostgreSQL)]
```

| モード | 接続を返すタイミング | 制約 |
| --- | --- | --- |
| session | クライアント切断時 | 全機能が使える |
| transaction | トランザクション終了時 | セッション状態が使えない |
| statement | 文の終了時 | 複数文のトランザクション不可 |

**transaction モードで使えないもの**

- `SET` / `RESET`(`SET LOCAL` は可)、`LISTEN`
- SQL の `PREPARE` / `DEALLOCATE`
- セッションレベルのアドバイザリロック、`WITH HOLD` カーソル
- プロトコルレベルのプリペアドステートメントは `max_prepared_statements` を非ゼロにすると使える

PgBouncer の `default_pool_size` の既定は 20 で、**ユーザーと DB の組ごと**のプール。ロールを分けるとプールも分かれるので、サービスごとの上限として使える。

## 5. 書き込みと更新

| 手法 | 効果 | 代償 |
| --- | --- | --- |
| `COPY` / 複数行 INSERT | 1 行ずつのコミットより桁違いに速い | バッチ化の設計が要る |
| `synchronous_commit=off` | コミット待ちが消える | クラッシュで直近の数百 ms を失う |
| `fillfactor` 調整 | HOT が増える | テーブルが大きくなる |
| インデックスを減らす | 全書き込みが軽くなる | 読み取りとの相談 |
| `uuidv7()`(18 以降) | 時刻順なので B-tree の局所性が保たれる | 生成時刻が ID から読める |

`synchronous_commit` はトランザクション単位で変えられるので、重要度の低い書き込みだけ緩めるのが実用的。

## 6. VACUUM を追いつかせる

更新の多い大きなテーブルは、テーブル単位で設定する。

```sql
ALTER TABLE events SET (
  autovacuum_vacuum_scale_factor = 0.01,  -- 既定 0.2 では 10 億行で 2 億行溜まるまで動かない
  autovacuum_vacuum_cost_limit = 2000
);
```

監視する値:

- `pg_stat_user_tables.n_dead_tup`
- `age(datfrozenxid)`: 周回までの余裕
- 最も古いトランザクション(`pg_stat_activity.xact_start`)

**VACUUM が効かない 3 大原因**: 長いトランザクション、放置されたレプリケーションスロット、`hot_standby_feedback` を有効にしたスタンバイの長いクエリ。

検証: `hot_standby_feedback=on` のスタンバイで 4 秒のクエリを実行中に更新と VACUUM を行うと、`100000 are dead but not yet removable` となり回収されなかった。

19 では autovacuum の並列ワーカーと優先度の採点が入り、`REPACK` コマンド(`CONCURRENTLY` で読み書きを止めずに再編成)が追加される。

## 7. パーティション

巨大なテーブルを範囲などで分割する。主な効果は性能より **古いデータを瞬時に消せること**。

```sql
CREATE TABLE events (
  device_id bigint NOT NULL,
  ts timestamptz NOT NULL,
  v double precision,
  PRIMARY KEY (device_id, ts)     -- 主キーにパーティションキーが必須
) PARTITION BY RANGE (ts);

CREATE TABLE events_2026_11 PARTITION OF events
  FOR VALUES FROM ('2026-11-01') TO ('2026-12-01');
```

検証で確認したこと:

| 確認 | 結果 |
| --- | --- |
| 主キーに `ts` を含めない | `unique constraint on partitioned table must include all partitioning columns` |
| 対応する子がない行の挿入 | `no partition of relation "ev" found for row` |
| 定数の範囲検索 | 該当パーティションだけを走査(計画時に除外) |
| `ts >= now() - interval '1 hour'` | 実行時に除外(`Subplans Removed: 1`) |
| `DETACH PARTITION ... CONCURRENTLY` | 3 ms 未満 |
| 200 MB のパーティションの `DROP` | 58 ms |

- **DELETE と違って不要行が出ない**
- パーティションキーを含まないクエリは全パーティションを走査する
- パーティションを増やしすぎると計画時間が増える
- 子の作成は `pg_partman` や cron で事前に行う。作り忘れると挿入が失敗する

## 8. ロックと変更作業

| 操作 | 注意 |
| --- | --- |
| `ALTER TABLE` 全般 | `lock_timeout` を短くして、取れなければ再試行 |
| `ADD COLUMN ... DEFAULT 定数` | 11 以降は書き換えなしで速い |
| 制約の追加 | `NOT VALID` で追加し、別途 `VALIDATE CONSTRAINT` |
| インデックス | `CREATE INDEX CONCURRENTLY` |

**キューとしての利用**: `SELECT ... FOR UPDATE SKIP LOCKED` で、複数のワーカーがロック待ちせず別の行を取れる。

```sql
SELECT id FROM jobs WHERE status = 'queued'
ORDER BY id LIMIT 10 FOR UPDATE SKIP LOCKED;
```

## 9. バージョンごとの改善

| バージョン | 内容 |
| --- | --- |
| 17 | VACUUM のメモリ効率改善、増分バックアップ |
| 18 | 非同期 I/O(`io_method`、既定 `worker`)、skip scan、`pg_upgrade` が統計を維持 |
| 19 | autovacuum の並列化、`REPACK`、I/O ワーカー数の自動調整(RC 時点) |

## 10. 別の製品へ分ける判断

| 症状 | 検討する先 |
| --- | --- |
| 同じ読み取りが大量 | Redis などのキャッシュ |
| 読み取りが主で主系が飽和 | [レプリカ](06-replication.md) |
| 検索が重くチューニングも限界 | 検索エンジン |
| 書き込みが 1 ノードの上限 | シャーディング(Citus など)、機能分割 |

## 出典

- [Routine Vacuuming](https://www.postgresql.org/docs/current/routine-vacuuming.html)
- [Table Partitioning](https://www.postgresql.org/docs/current/ddl-partitioning.html)
- [BRIN Indexes](https://www.postgresql.org/docs/current/brin.html)
- [PgBouncer features](https://www.pgbouncer.org/features.html) / [config](https://www.pgbouncer.org/config.html)
- [Release 18](https://www.postgresql.org/docs/18/release-18.html) / [Release 19](https://www.postgresql.org/docs/19/release-19.html)

## 関連

- 設計サンプル: [IoT テレメトリ](../../../walkthroughs/iot-telemetry.md)、[マルチテナント SaaS](../../../walkthroughs/saas-multi-tenant.md)
