# 01. PostgreSQL の全体像

権限・負荷対策・レプリカのどれを学ぶにも、**プロセスモデル / MVCC / WAL / VACUUM** の 4 つが土台になる。ここだけ押さえれば、以降の章の「なぜ」が読める。

## 1. 全体マップ

```mermaid
flowchart LR
  Client[クライアント] --> Pool[接続プール<br/>PgBouncer など]
  Pool --> BE[バックエンド<br/>接続ごとに 1 プロセス]
  BE --> SB[(shared_buffers<br/>ページキャッシュ)]
  BE -->|コミット時に書く| WAL[(WAL<br/>変更ログ)]
  SB -->|チェックポイントで書く| Data[(データファイル)]
  AV[autovacuum] -->|不要行を回収| SB
  WAL --> WS[walsender]
  WS --> Standby[(スタンバイ)]
```

## 2. プロセスモデル — 接続は高くつく

- **接続 1 本につきサーバープロセスが 1 つ**(スレッドではない)。接続を増やすほどメモリとコンテキストスイッチが増える
- 既定の `max_connections` は 100
- だからアプリのインスタンスが増える構成では、間に **接続プール** を挟むのが定石(→ [05-scaling-under-load.md](05-scaling-under-load.md))

## 3. MVCC — UPDATE は「新しい行を作る」

MVCC(多版型同時実行制御)は、行の版を複数持つことで、読み取りと書き込みが互いをブロックしないようにする仕組み。

```mermaid
flowchart LR
  subgraph Page["テーブルのページ"]
    V1["行 v1<br/>xmin=100<br/>xmax=105"]
    V2["行 v2<br/>xmin=105"]
  end
  T1["古いスナップショット"] -.->|v1 が見える| V1
  T2["新しいスナップショット"] -.->|v2 が見える| V2
```

- `xmin` は行を作ったトランザクション、`xmax` は消したトランザクション
- UPDATE は古い版を「消した印」を付け、新しい版を挿入する。DELETE も印を付けるだけ
- 古い版は **dead tuple(不要行)** として残る。回収するのが VACUUM

**ここから出てくる性質**

| 性質 | 影響 |
| --- | --- |
| 更新が多いとテーブルが膨らむ(bloat) | autovacuum の調整が要る |
| 長いトランザクションがあると古い版を回収できない | 1 本の放置トランザクションが全体を膨らませる |
| 既定の分離レベルは Read Committed | 文ごとにスナップショットを取る |

## 4. HOT 更新 — インデックスを触らずに済ませる

更新のたびに全インデックスにエントリを足すと重い。そこで次の 2 条件を満たすと **HOT(Heap-Only Tuple)更新** になり、インデックスの更新を省ける。

- インデックス対象の列を変えていない
- 同じページに新しい版を置く空きがある

空きを作るのが `fillfactor`。更新の多いテーブルでは 80〜90 に下げることがある。

- 検証: `fillfactor=90`、1,000 行のテーブルで 100 行を更新したら、HOT になったのは 18 行だけ。ページの空きが足りなくなるとすぐ HOT でなくなる
- HOT の比率は `pg_stat_user_tables` の `n_tup_hot_upd / n_tup_upd` で見る

## 5. WAL — 先にログ、あとでデータ

WAL(Write-Ahead Log)は、データファイルを変える前に変更内容を書くログ。

- コミット時に保証するのは「WAL がディスクに届いた」こと。データファイルへの反映はチェックポイントであとからまとめて行う
- クラッシュしたら WAL を再生して戻す
- **レプリケーションも WAL を流すだけ**。物理レプリカは、このログをそのまま再生している(→ [06-replication.md](06-replication.md))

`synchronous_commit=off` にすると WAL のディスク書き込みを待たずにコミットを返す。クラッシュで直近の数百ミリ秒分を失う可能性があるが、データは壊れない。

## 6. VACUUM — 3 つの仕事

| 仕事 | 内容 | 怠るとどうなるか |
| --- | --- | --- |
| 不要行の回収 | dead tuple の領域を再利用可能にする | テーブルとインデックスが膨らむ |
| 統計の更新 | `ANALYZE` で統計を取る | 実行計画が悪くなる |
| 凍結(freeze) | 古い行のトランザクション ID を「凍結済み」にする | ID の周回を防ぐために書き込みが止まる |

トランザクション ID は 32 ビットで有限なので、凍結は省略できない。`autovacuum_freeze_max_age`(既定 2 億)を超えると、autovacuum が無効でも強制的に走る。

**autovacuum の既定値(検証で確認)**

| パラメータ | 既定 | 意味 |
| --- | --- | --- |
| `autovacuum_vacuum_scale_factor` | 0.2 | 行数の 20% 分の不要行で起動 |
| `autovacuum_vacuum_max_threshold` | 1 億 | 18 で追加。起動しきい値の上限 |
| `autovacuum_vacuum_insert_scale_factor` | 0.2 | 挿入のみのテーブルでも起動(13 以降) |

## 7. 注意点

- **長いトランザクションを避ける**。`idle_in_transaction_session_timeout`(既定 0 = 無効)はサービス用ロールで必ず設定する
- **DDL はロックを取る**。短い DDL でも、前に長いクエリがあると待ち行列ができて全体が止まる(→ [05-scaling-under-load.md](05-scaling-under-load.md))
- **統計が古いと計画が崩れる**。大量ロードのあとは `ANALYZE`

## 8. 似た技術との比較

| 観点 | PostgreSQL | MySQL(InnoDB) |
| --- | --- | --- |
| 接続 | プロセス | スレッド |
| 古い版の置き場 | テーブル内(VACUUM で回収) | undo ログ(パージスレッドが回収) |
| 行レベルの権限 | RLS を標準で持つ | 標準機能はない |
| インデックスの種類 | B-tree / GIN / GiST / BRIN など | B-tree / 全文 / 空間 |

## 出典

- [MVCC](https://www.postgresql.org/docs/current/mvcc.html)
- [Routine Vacuuming](https://www.postgresql.org/docs/current/routine-vacuuming.html)
- [Write-Ahead Logging](https://www.postgresql.org/docs/current/wal-intro.html)
- [Heap-Only Tuples](https://www.postgresql.org/docs/current/storage-hot.html)
