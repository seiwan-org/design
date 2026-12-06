# 02. ロールと権限

サービス間や人の権限を、DB 側でどう分けるか。行単位の制御は [03-row-level-security.md](03-row-level-security.md) で扱う。

## 1. 4 層の関門

1 つのクエリが通るまでに、外側から順に検査される。**どこか 1 層でも許可がなければ拒否**される。

```mermaid
flowchart LR
  C[接続要求] --> H["① pg_hba.conf<br/>どこから・どの認証方式"]
  H --> D["② データベース<br/>CONNECT"]
  D --> S["③ スキーマ<br/>USAGE / CREATE"]
  S --> T["④ テーブル・列<br/>SELECT / INSERT など"]
  T --> R["(任意)RLS<br/>どの行か"]
```

- 検証: テーブルに権限があってもスキーマの `USAGE` がなければ `permission denied for schema` で止まる

## 2. ロール — ユーザーとグループの区別はない

ロールは 1 種類だけ。`LOGIN` 属性があればユーザー、なければグループのように使う。

```sql
CREATE ROLE orders_rw NOLOGIN;                    -- 権限の入れ物
CREATE ROLE svc_orders LOGIN IN ROLE orders_rw;   -- 接続用
```

| 属性 | 意味 | 運用方針 |
| --- | --- | --- |
| `SUPERUSER` | 全検査を素通り | アプリに与えない |
| `CREATEROLE` | ロールの作成 | 16 以降、自分が `ADMIN` を持つロールしか操作できない |
| `BYPASSRLS` | RLS を無視 | バックアップや夜間バッチ専用 |
| `REPLICATION` | レプリケーション接続 | レプリカ接続専用ロールのみ |

**メンバーシップの 3 オプション(16 以降)**

```sql
GRANT shop_owner TO migrator WITH INHERIT FALSE, SET TRUE;
```

| オプション | 意味 |
| --- | --- |
| `ADMIN` | そのロールのメンバーを管理できる |
| `INHERIT` | 普段からそのロールの権限を持つ |
| `SET` | `SET ROLE` でそのロールになれる |

`INHERIT FALSE, SET TRUE` は「明示的に切り替えたときだけ強い権限を使う」設定。検証では、`migrator` は `SET ROLE shop_owner` しないとスキーマに触れなかった。

## 3. 所有者は別格

- テーブルの **DDL(ALTER / DROP)は所有者だけ**ができる。GRANT では渡せない
- 所有者は RLS も既定で素通りする
- だから **サービスのログインロールに所有させない**。所有専用の `NOLOGIN` ロールを作る

### 定番のロール構成

```mermaid
flowchart TB
  Owner["shop_owner<br/>NOLOGIN・全オブジェクトを所有"]
  Mig["migrator<br/>LOGIN・CI からのみ"] -->|SET ROLE| Owner
  OR["orders_rw<br/>NOLOGIN・権限の入れ物"]
  S1["svc_orders<br/>LOGIN"] --> OR
  Owner -.->|GRANT| OR
```

## 4. public スキーマと既定権限

- 15 以降、一般ユーザーは `public` スキーマに `CREATE` できない(検証: `permission denied for schema public`)
- `public` スキーマの所有者は `pg_database_owner`
- データベースの `CONNECT` は既定で `PUBLIC`(全ロール)に許可されている。閉じるなら明示的に外す

```sql
REVOKE ALL ON DATABASE shop FROM PUBLIC;
```

### GRANT は「今あるもの」にしか効かない

`GRANT SELECT ON ALL TABLES IN SCHEMA ...` は既存のテーブルだけが対象。あとから作るテーブルのために **既定権限** を設定する。

```sql
ALTER DEFAULT PRIVILEGES FOR ROLE shop_owner IN SCHEMA orders
  GRANT SELECT, INSERT, UPDATE ON TABLES TO orders_rw;
ALTER DEFAULT PRIVILEGES FOR ROLE shop_owner IN SCHEMA orders
  GRANT USAGE ON SEQUENCES TO orders_rw;
```

**落とし穴**: 既定権限は「`FOR ROLE` に指定したロールが作ったオブジェクト」にしか効かない。`migrator` のままテーブルを作ると、権限が付かず本番でだけ `permission denied` になる。マイグレーションの先頭で `SET ROLE shop_owner` を強制する。

## 5. 列・ビュー・関数での絞り込み

### 列権限

```sql
GRANT SELECT (id, total) ON orders.orders TO analyst_ro;
```

検証: `SELECT *` は拒否され、許可した列だけ読める。列が増えても安全側に倒れる。

### ビュー

ビューは既定で **ビュー所有者の権限** でテーブルにアクセスする。これを利用すると、元テーブルの権限を与えずに公開列だけ読ませられる。

| 種類 | 元テーブルの権限 | RLS |
| --- | --- | --- |
| 通常のビュー | 不要(所有者の権限で読む) | **所有者として評価**。素通りの恐れ |
| `security_invoker=true`(15 以降) | 呼び出し側に必要 | 呼び出し側として評価 |

検証: 元テーブルの権限がないロールは、通常のビューは読め、`security_invoker` のビューは `permission denied` になった。**RLS を使うテーブルの上に作るビューは `security_invoker` にする**。

### SECURITY DEFINER 関数

関数の所有者の権限で実行する。「行の削除は許さないが、キャンセル関数は呼べる」のように操作を絞れる。

```sql
CREATE FUNCTION orders.cancel_order(p bigint) RETURNS void
LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp          -- 必須
AS $$ DELETE FROM orders.orders WHERE id = p $$;

REVOKE ALL ON FUNCTION orders.cancel_order(bigint) FROM PUBLIC;  -- 既定で全員に EXECUTE がある
GRANT EXECUTE ON FUNCTION orders.cancel_order(bigint) TO orders_rw;
```

- `search_path` を固定しないと、呼び出し側が同名の関数や演算子を仕込める
- 関数の `EXECUTE` は既定で `PUBLIC` に与えられる

## 6. 組み込みロール

| ロール | 用途 | 注意 |
| --- | --- | --- |
| `pg_monitor` | 監視エージェント | 読み取り系の統計のみ |
| `pg_read_all_data` | 全テーブル読み取り | **列権限を無視する**(検証済み)。RLS は素通りしない |
| `pg_write_all_data` | 全テーブル書き込み | 同上 |
| `pg_maintain` | VACUUM、REINDEX など(17 以降) | 個別には `GRANT MAINTAIN ON ...` |
| `pg_signal_backend` | 他のバックエンドの停止 | スーパーユーザーのものは止められない |
| `pg_read_server_files` など | サーバー上のファイル操作 | スーパーユーザー相当になり得る。与えない |

## 7. ロール単位のガードレール

ログインロールごとに既定値を強制できる。**暴走したサービスが他を巻き込まないため**の主要な道具。

```sql
ALTER ROLE svc_orders CONNECTION LIMIT 100;
ALTER ROLE svc_orders SET statement_timeout = '3s';
ALTER ROLE svc_orders SET idle_in_transaction_session_timeout = '10s';
ALTER ROLE analyst SET default_transaction_read_only = on;
```

- 検証: ログイン時に上の設定が反映され、`default_transaction_read_only` のロールの INSERT は `cannot execute INSERT in a read-only transaction` で拒否された
- `default_transaction_read_only` は事故防止であり、権限の代わりではない(本人が `SET` で外せる)

## 8. 認証とサービス間の運用

| 方式 | 特徴 | 使いどころ |
| --- | --- | --- |
| `scram-sha-256` | 標準のパスワード認証。14 以降は既定の保存形式 | まず基本 |
| `cert` | クライアント証明書 | サービスメッシュ、内部 PKI があるとき |
| クラウドの IAM 認証 | 短命トークン | マネージドサービス |
| `oauth` | 18 で追加。バリデータが別途必要 | 人のアクセスを SSO に寄せるとき |

- `md5` は 18 で非推奨になり、19 では認証成功時に警告が出る
- **パスワードのローテーション**: 同じ権限の接続ロールを 2 本(`svc_orders_a` / `_b`)用意し、片方の認証情報を差し替えてから切り替えると無停止で回せる
- **人のアクセス**: 共有アカウントを避け、個人ロール + 読み取り専用を基本にする。書き込みは時限付きの昇格(`VALID UNTIL` やアクセス申請ツール)
- **誰が何をしたか**: `log_connections`、`application_name`。詳細な監査は pgAudit 拡張

## 9. サービスごとに DB を分けるか

| 構成 | 利点 | 欠点 |
| --- | --- | --- |
| 1 DB + サービスごとのスキーマ | トランザクションと JOIN が使える、運用が楽 | スキーマ変更が結合しやすい、負荷が相互に波及 |
| サービスごとに DB(インスタンス) | 障害と負荷が独立 | 跨いだ整合性は API やイベントで作る |

権限で分けても、**同じインスタンスにいる限り CPU と I/O は共有**する。ロール分離は「マイクロサービス分離の途中段階」として有効で、最終形とは限らない。

## 出典

- [Database Roles](https://www.postgresql.org/docs/current/user-manag.html)
- [Privileges](https://www.postgresql.org/docs/current/ddl-priv.html)
- [Predefined Roles](https://www.postgresql.org/docs/current/predefined-roles.html)
- [ALTER DEFAULT PRIVILEGES](https://www.postgresql.org/docs/current/sql-alterdefaultprivileges.html)
- [CREATE VIEW(security_invoker)](https://www.postgresql.org/docs/current/sql-createview.html)
- [Writing SECURITY DEFINER Functions Safely](https://www.postgresql.org/docs/current/sql-createfunction.html#SQL-CREATEFUNCTION-SECURITY)

## 関連

- 設計サンプル: [EC の共有 DB 権限設計](../../../walkthroughs/ec-shared-db-roles.md)
