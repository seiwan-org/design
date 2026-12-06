# 03. Row Level Security(RLS)

テーブル単位の権限に加えて、**どの行を見られるか・変えられるか**を DB 側で強制する機能。マルチテナント SaaS で「`WHERE tenant_id = ?` の書き忘れ」が情報漏えいに直結するのを防ぐ。

## 1. 仕組み

ポリシーの条件が、クエリに自動で足されるイメージ。

```mermaid
flowchart LR
  Q["SELECT * FROM tasks<br/>WHERE id = 123"] --> P["ポリシーを合成"]
  P --> R["SELECT * FROM tasks<br/>WHERE tenant_id = 現在のテナント<br/>AND id = 123"]
  R --> E[実行]
```

```sql
ALTER TABLE app.tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.tasks FORCE ROW LEVEL SECURITY;  -- 所有者にも適用

CREATE POLICY tenant_isolation ON app.tasks
  USING      (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint);
```

| 句 | 効く場面 | 意味 |
| --- | --- | --- |
| `USING` | 既存の行を読む・変える | どの行が見えるか |
| `WITH CHECK` | 行を書き込む | どの行を作ってよいか。省略すると `USING` と同じ |

- **有効化してポリシーがないと全行拒否**(default deny)
- 複数のポリシーは既定で OR(permissive)。`AS RESTRICTIVE` を付けると AND で絞る

## 2. 誰に効かないか

| 対象 | RLS | 検証結果 |
| --- | --- | --- |
| スーパーユーザー | 素通り | |
| `BYPASSRLS` ロール | 素通り | 全 500,000 行が見えた |
| テーブル所有者 | 素通り(`FORCE` で適用) | `FORCE` 下では 0 行 |
| `pg_read_all_data` のメンバー | **適用される** | 0 行 |
| 通常のビュー経由 | ビュー所有者として評価 | → `security_invoker` |
| 外部キー・一意制約の検査 | 素通り | 下記「存在の漏えい」 |

**アプリの接続ロールは、所有者でも `BYPASSRLS` でもないこと**を必ず確認する。

## 3. 接続プールとの組み合わせ

アプリは 1 つのログインロールで接続するので、テナントは **セッション変数** で渡す。接続を使い回すプールでは、トランザクションに閉じる `SET LOCAL` を使う。

```sql
BEGIN;
SELECT set_config('app.tenant_id', '7', true);  -- 第 3 引数 true = SET LOCAL 相当
SELECT * FROM app.tasks;
COMMIT;                                          -- ここで値が消える
```

| 方法 | PgBouncer(transaction モード) |
| --- | --- |
| `SET app.tenant_id = '7'` | **使えない**。接続が別のクライアントに渡り、値が漏れる |
| `SET LOCAL` / `set_config(..., true)` | **使える**。トランザクション内で完結 |

### 落とし穴 1: 終了後の値は NULL ではなく空文字

一度 `SET LOCAL` したカスタム変数は、トランザクション終了後に **空文字** になる。単純にキャストすると `''::bigint` のエラーになる。

検証:

| 状態 | `current_setting('app.tenant_id', true)` |
| --- | --- |
| その接続で一度も設定していない | NULL |
| `SET LOCAL` のトランザクション終了後 | `''`(空文字) |

上のポリシーの `NULLIF(..., '')` はこのため。NULL との比較は偽になるので、未設定なら安全に 0 行になる。

### 落とし穴 2: セッション変数は誰でも書ける

`app.tenant_id` は権限で守られない。**SQL インジェクションで任意の SQL を実行されたら、別テナントの ID を設定できる**。RLS は「書き忘れ」に対する防御であり、インジェクション対策の代わりではない。

## 4. 性能 — LIKE はインデックスを使えない

RLS で最も見落とされやすい点。**ポリシーの評価より先に実行できるのは `LEAKPROOF` な関数だけ**。エラーメッセージなどで行の中身を漏らす恐れのある関数を、ポリシーの前に評価しないため。

検証:

| 演算子 | 関数 | `leakproof` |
| --- | --- | --- |
| `=`(text) | `texteq` | はい |
| `~~`(LIKE) | `textlike` | **いいえ** |
| `~~*`(ILIKE) | `texticlike` | **いいえ** |
| `%`(pg_trgm) | `similarity_op` | **いいえ** |

90 万行、1 テナントが 40 万行を持つデータで `title LIKE '%abcdef%'` を実行した結果:

| 条件 | 実行計画 | 実行時間 |
| --- | --- | --- |
| RLS あり | `tenant_id` のインデックスで 40 万行を読み、LIKE で 1 行ずつ絞る | 約 102 ms |
| RLS なし + 明示の `tenant_id` | trigram の GIN インデックスを使う | 約 2 ms |

大きいテナントほど遅くなる。`tenant_id = ?` は `texteq`・`int8eq` など leakproof の演算子なので、複合 B-tree は問題なく使える。

**回避策: 検索専用の SECURITY DEFINER 関数**

```sql
CREATE ROLE search_definer NOLOGIN BYPASSRLS;

CREATE FUNCTION app.search_tasks(q text) RETURNS SETOF app.tasks
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
  SELECT * FROM app.tasks
  WHERE tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint
    AND title LIKE '%' || q || '%'
  LIMIT 50
$$;
ALTER FUNCTION app.search_tasks(text) OWNER TO search_definer;
```

- 検証: 関数の中では複合 GIN(`btree_gin` で `tenant_id` と `title` を 1 本に)が使われた
- 代わりに、**関数の中のテナント条件は人間の責任**に戻る。関数を少数に絞り、レビュー対象にする
- `%` と `_` を含む入力はエスケープする(上の例は簡略化している)

## 5. その他の落とし穴

### パーティションの子は別テーブル

親に定義したポリシーは、**子パーティションを直接参照すると効かない**。

検証: 親テーブル経由は 0 行、`app.m_0` の直接参照は 2 行見えた。子テーブルに権限を与えない、または子にも RLS を設定する。

### 存在の漏えい(covert channel)

一意制約と外部キーは RLS を素通りする。別テナントの行が見えなくても、`INSERT` が一意制約違反になれば「その値が存在する」と分かる。

- 一意制約は `(tenant_id, 値)` の複合にする
- 主キーの連番から全体件数が推測できる点も考慮する

### 他テーブルを参照するポリシー

ポリシーの中でサブクエリを使うと、更新と競合して古い権限で読める場合がある(公式ドキュメントに競合の例がある)。行を見れば判定できる `tenant_id` 型を優先する。

### バックアップで行が欠けないように

`pg_dump` は `row_security=off` で動き、ポリシーで行が絞られると黙って欠ける代わりに **エラーで止まる**。

検証: `row_security=off` の状態で RLS のかかるテーブルを読むと `query would be affected by row-level security policy`。バックアップ用ロールには `BYPASSRLS` を与える。

## 6. 使う / 使わない

| RLS が向く | 向かない |
| --- | --- |
| テナント ID で単純に分けられる | 権限が組織階層やグラフで表される |
| 書き忘れの防止が最優先 | LIKE 系の検索が中心で迂回が多くなる |
| 接続ロールを 1 つに集約したい | テナントごとに DB を分けられる規模 |

| 分離の方式 | 分離の強さ | 運用コスト | 向く規模 |
| --- | --- | --- | --- |
| テナントごとに DB | 高 | 高(マイグレーションが N 回) | 〜数百 |
| テナントごとにスキーマ | 中 | 中(カタログが肥大) | 〜数千 |
| 共有テーブル + RLS | 中(アプリのバグに強い) | 低 | 数千〜 |

## 出典

- [Row Security Policies](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)
- [CREATE POLICY](https://www.postgresql.org/docs/current/sql-createpolicy.html)
- [PgBouncer features(モード別の機能対応)](https://www.pgbouncer.org/features.html)

## 関連

- 設計サンプル: [マルチテナント SaaS](../../../walkthroughs/saas-multi-tenant.md)
