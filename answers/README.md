# 共有した回答

> **解いてから読む。** ここには練習のお題（[practice/](../practice/README.md)）への回答が入っている。先に読むと練習にならないので、自分で書いてから開く。

練習の回答のうち、共有・記録したいものを置く。後で見返して復習できるよう、最終状態の回答と振り返りだけを残している。書き方は [AGENTS.md](AGENTS.md)。

## 回答

回答は `{分野}/{単元}/{slug}/{YYYY-MM-DD}-{名前}.md`（お題 `practice/{分野}/{単元}/{slug}.md` と同じ位置）に置く。一覧はお題の順（正本の並び順）に並ぶ。

<!-- 一覧は curriculum.yaml（生成コピー）と answers/ のフォルダから `just index` で生成する。手で編集しない -->
<!-- topics:start -->
| お題 | 回答 | 書いた人 |
| --- | --- | --- |
| [友だち申請](../practice/data/modeling/friend-request.md) | [RDB（RDS）と申請・友だちテーブルの複合インデックス](data/modeling/friend-request/2026-12-12-rdb-index.md) | se4ki6 |
| [会議室予約](../practice/data/modeling/meeting-room-booking.md) | [Lambda + PostgreSQL、room_id・start・end のインデックス](data/modeling/meeting-room-booking/2026-11-28-lambda-postgres.md) | seiwan |
| [アンケート回答者への抽選と当選通知](../practice/data/consistency/survey-lottery.md) | [受付と毎時の抽選バッチを分ける（Lambda + RDS + SES）](data/consistency/survey-lottery/2026-11-21-hourly-batch.md) | se4ki6 |
| [ライブチケット販売サービス](../practice/data/consistency/live-ticket-sales.md) | [Lambda + DynamoDB、座席範囲ごとのキャッシュ](data/consistency/live-ticket-sales/2026-11-21-lambda-dynamodb.md) | seiwan |
| [ユーザーの権限管理画面](../practice/platform/access-control/user-role-admin.md) | [改ざんできない Cookie と DB でのセッション確認（API Gateway + Lambda）](platform/access-control/user-role-admin/2026-11-28-cookie-session.md) | se4ki6 |
<!-- topics:end -->
