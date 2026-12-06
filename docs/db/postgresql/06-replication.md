# 06. レプリケーション

PostgreSQL のレプリカは 2 種類ある。**物理(WAL をそのまま再生)と論理(行の変更を送る)**。目的が違うので使い分ける。

## 1. 物理と論理

| 観点 | 物理(ストリーミング) | 論理 |
| --- | --- | --- |
| 送るもの | WAL(バイト単位) | 行の変更(INSERT / UPDATE / DELETE) |
| 対象 | クラスタ全体 | テーブル単位 |
| レプリカ | 読み取り専用 | **書き込みできる**通常の DB |
| メジャーバージョン | 同じでないと不可 | 異なってもよい |
| DDL | 伝わる | **伝わらない** |
| 主な用途 | 読み取り分散、高可用 | 無停止アップグレード、CDC、一部データの配布 |

```mermaid
flowchart LR
  P[(プライマリ)] -->|WAL ストリーム| S1[(物理スタンバイ<br/>読み取り可)]
  S1 -->|カスケード| S2[(物理スタンバイ)]
  P -->|行の変更| L[(論理レプリカ<br/>別バージョンでも可)]
  P -->|WAL アーカイブ| A[(バックアップ<br/>PITR 用)]
```

## 2. 物理レプリカの基本

```bash
pg_basebackup -h primary -U repl -D /data -R -C -S standby1 -X stream
```

`-R` が接続設定を書き、`-C -S` がレプリケーションスロットを作る。検証ではこの手順でスタンバイが起動し、書き込みは拒否された。

```
ERROR: cannot execute UPDATE in a read-only transaction
```

### レプリケーションスロット

スタンバイがどこまで受け取ったかを主系が覚え、必要な WAL を消さない仕組み。

| | スロットあり | スロットなし |
| --- | --- | --- |
| スタンバイ停止中 | WAL を保持するので復帰できる | WAL が消えると作り直し |
| 危険 | **放置すると主系のディスクが埋まる** | 復帰できないことがある |

`max_slot_wal_keep_size`(既定 `-1` = 無制限)で上限を設ける。18 では `idle_replication_slot_timeout` も使える。

## 3. 同期の強さ

`synchronous_commit` と `synchronous_standby_names` の組み合わせで決まる。**トランザクション単位で変えられる**。

| 値 | コミットが待つもの | 主系クラッシュで失うもの | スタンバイで読めるか |
| --- | --- | --- | --- |
| `off` | 何も待たない | 直近の数百 ms | 不定 |
| `local` | 主系のディスク | スタンバイ未到達分 | 不定 |
| `remote_write` | スタンバイの OS | 両ノード同時の電源断でのみ | 不定 |
| `on`(既定) | スタンバイのディスク | 同期スタンバイが生きていれば無し | 不定 |
| `remote_apply` | スタンバイの再生 | 同上 | **読める** |

`synchronous_standby_names` が空なら `on` でも主系のローカルだけを待つ。

```
synchronous_standby_names = 'ANY 1 (s1, s2)'    -- どちらか 1 台(クォーラム)
synchronous_standby_names = 'FIRST 1 (s1, s2)'  -- 優先順に 1 台
```

### 同期スタンバイが消えると、コミットは止まる

検証: 存在しないスタンバイを指定して UPDATE を実行。

| 確認 | 結果 |
| --- | --- |
| コミット | 永久に待つ(`wait_event = SyncRep`) |
| `statement_timeout = 2s` | **効かなかった**(15 秒経過しても待機中) |
| `pg_cancel_backend()` | 待機を解除。ただし **ローカルではコミット済み** |
| `SET LOCAL synchronous_commit = local` | そのトランザクションは待たずに完了 |

キャンセル時の警告:

```
WARNING: canceling wait for synchronous replication due to user request
DETAIL: The transaction has already committed locally, but might not have been replicated to the standby.
```

クライアントのタイムアウトやキャンセルは「失敗」を意味しない。**コミットが成功したかどうか不明な状態**が残るので、冪等キーで再試行できる設計にする。

## 4. レプリカ遅延

```mermaid
flowchart LR
  W[主系がコミット] --> S[送信]
  S --> R[スタンバイが受信]
  R --> A[再生]
  A --> V[読める]
```

`pg_stat_replication` の `write_lag` / `flush_lag` / `replay_lag` で段階別に見える。

### read-your-writes

書いた本人が直後にレプリカを読むと、古いデータが見える問題。

| 方法 | 内容 | 欠点 |
| --- | --- | --- |
| 一定時間は主系を読む | 書き込み後 N 秒はプライマリへ | N の決め方が雑 |
| **LSN トークン** | 書き込み後の位置を覚え、レプリカが追いついていれば読む | 実装が要る |
| `remote_apply` | スタンバイの再生まで待つ | コミットが遅く、全同期スタンバイの影響を受ける |
| 19 の `WAIT FOR LSN` | レプリカ側で待機するコマンド | 19 以降 |

```sql
-- 主系: 書き込み後に位置を取得
SELECT pg_current_wal_lsn();
-- レプリカ: 追いついているか
SELECT pg_last_wal_replay_lsn() >= '0/BFC9F408'::pg_lsn;
```

検証: 上記の比較で追いつきを判定できた。

### レプリカのクエリがキャンセルされる

主系の VACUUM が消した行を、スタンバイの長いクエリが見ている場合に衝突する。

検証: `max_standby_streaming_delay=1s` で 5 秒のクエリを実行中、主系で更新と VACUUM を行うと:

```
ERROR: canceling statement due to conflict with recovery
DETAIL: User query might have needed to see row versions that must be removed.
```

| 設定 | 効果 | 代償 |
| --- | --- | --- |
| `max_standby_streaming_delay`(既定 30s)を増やす | 長いクエリが完走しやすい | そのスタンバイの遅延が増える |
| `hot_standby_feedback=on` | 衝突を減らす | **主系で不要行を回収できず膨らむ** |
| 分析専用のスタンバイを分ける | 遅延を分析用に閉じ込める | ノードが増える |

## 5. フェイルオーバー

**PostgreSQL 本体に自動フェイルオーバーはない**。`pg_promote()` で昇格するだけで、判断と切り替えは外部の仕組みが行う。

```mermaid
flowchart TB
  E[(etcd など<br/>リーダーロック)]
  N1[Patroni + 主系] <--> E
  N2[Patroni + スタンバイ] <--> E
  N3[Patroni + スタンバイ] <--> E
  HA[HAProxy など] -->|ヘルスチェック| N1
  HA -->|ヘルスチェック| N2
  HA -->|ヘルスチェック| N3
```

| 確認項目 | 内容 |
| --- | --- |
| リーダー判定 | Patroni の `ttl` 既定は 30 秒。`loop_wait + 2 * retry_timeout <= ttl` が必要 |
| 候補の選択 | 最も WAL が進んだ、遅延の許容内のノード |
| 同期モード | `synchronous_mode`(`on` / `quorum`)と `synchronous_mode_strict` |
| 切り替え | HAProxy の主系判定、または libpq の `target_session_attrs=read-write` |

### スプリットブレイン

検証: スタンバイを昇格させても、**旧プライマリは止まらず書き込みを受け付ける**。

| 確認 | 結果 |
| --- | --- |
| 旧プライマリへの INSERT | 成功(タイムライン 1) |
| 新プライマリへの同じキーの INSERT | 成功(タイムライン 2) |

2 系統に分岐したら自動では合流できない。旧プライマリを確実に止める **フェンシング**(Patroni の demote、watchdog、STONITH)が必須。復帰は `pg_rewind` で新プライマリに巻き戻す。

### 同期しても失う例

Patroni の公式ドキュメントにもある通り、`synchronous_mode_strict` でも、コミット待ちのバックエンドがキャンセルされるとレプリカ未達のコミットが主系に残る。これが見えている状態でフェイルオーバーすると、その行は消える。

## 6. 論理レプリケーション

```sql
-- 送信元
CREATE PUBLICATION pub FOR TABLE orders;
-- 受信先
CREATE SUBSCRIPTION sub CONNECTION '...' PUBLICATION pub;
```

検証で踏んだ制約:

| 状況 | 結果 |
| --- | --- |
| 主キーのないテーブルを UPDATE | `cannot update table "nopk" because it does not have a replica identity and publishes updates` |
| 送信元だけ列追加 | 受信側の適用が `is missing replicated column` で止まり、再試行を続ける。列を足すと追いつく |
| シーケンス | 受信側は進まない(送信元 6、受信側 1)。切り替え時に手で進める |

- **DDL は伝わらない**。受信側を先に変更する
- ラージオブジェクトは非対応
- 止まった購読のスロットは WAL を保持し続ける
- 17 で failover スロット(`failover=true` + `sync_replication_slots`)に対応し、スタンバイの昇格後も論理レプリケーションを継続できる
- 19 では **シーケンスの複製**と、再起動なしの論理レプリケーション有効化が入る

### 無停止メジャーアップグレード

```mermaid
sequenceDiagram
    participant O as 旧バージョン
    participant N as 新バージョン
    participant A as アプリ
    O->>N: スキーマをコピー
    O->>N: 論理レプリケーションで同期
    A->>O: 通常運用を継続
    Note over O,N: 遅延がゼロに近づくまで待つ
    A->>A: 書き込みを一時停止
    N->>N: シーケンスを進める
    A->>N: 接続先を切り替え
```

## 7. レプリカはバックアップではない

`DROP TABLE` も誤った UPDATE も、レプリカには即座に伝わる。

| 手段 | 守るもの |
| --- | --- |
| ベースバックアップ + WAL アーカイブ(PITR) | 誤操作からの復旧。任意の時点へ戻せる |
| 遅延スタンバイ(`recovery_min_apply_delay`) | 短時間の誤操作に素早く対応 |
| 論理ダンプ | テーブル単位の持ち出し |

## 出典

- [High Availability, Load Balancing, and Replication](https://www.postgresql.org/docs/current/high-availability.html)
- [Hot Standby](https://www.postgresql.org/docs/current/hot-standby.html)
- [Replication settings](https://www.postgresql.org/docs/current/runtime-config-replication.html)
- [Logical Replication Restrictions](https://www.postgresql.org/docs/current/logical-replication-restrictions.html)
- [Logical Replication Failover](https://www.postgresql.org/docs/current/logical-replication-failover.html)
- [Patroni: Replication modes](https://patroni.readthedocs.io/en/latest/replication_modes.html)
- [PostgreSQL 19 Beta 1(WAIT FOR LSN)](https://www.postgresql.org/about/news/postgresql-19-beta-1-released-3313/)

## 関連

- 設計サンプル: [記事メディアの読み取り分散](../../../walkthroughs/media-read-replicas.md)、[決済台帳の高可用構成](../../../walkthroughs/payment-ledger-ha.md)
