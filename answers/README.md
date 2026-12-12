# 共有した回答

> **解いてから読む。** ここには練習のお題（[practice/](../practice/README.md)）への回答が入っている。先に読むと練習にならないので、自分で書いてから開く。

練習の回答のうち、共有・記録したいものを置く。後で見返して復習できるよう、最終状態の回答と振り返りだけを残している。書き方は [AGENTS.md](AGENTS.md)。

## 回答

回答は `{scale}/{slug}/{YYYY-MM-DD}-{名前}.md`（`{scale}` は `system` か `code`。お題と同じ規模）に置く。行を足すときは「お題」に `../practice/{scale}/{slug}.md`、「回答」に `{scale}/{slug}/{YYYY-MM-DD}-{名前}.md` へのリンクを書き、規模ごとの節（`### system`・`### code`）に分ける。節は最初の回答を足すときに作る。

### system

| お題 | 回答 | 書いた人 |
| --- | --- | --- |
| [ライブチケット販売サービス](../practice/system/live-ticket-sales.md) | [Lambda + DynamoDB、座席範囲ごとのキャッシュ](system/live-ticket-sales/2026-11-21-lambda-dynamodb.md) | seiwan |
| [アンケート回答者への抽選と当選通知](../practice/system/survey-lottery.md) | [受付と毎時の抽選バッチを分ける（Lambda + RDS + SES）](system/survey-lottery/2026-11-21-hourly-batch.md) | se4ki6 |
| [会議室予約](../practice/system/meeting-room-booking.md) | [Lambda + PostgreSQL、room_id・start・end のインデックス](system/meeting-room-booking/2026-11-28-lambda-postgres.md) | seiwan |
| [ユーザーの権限管理画面](../practice/system/user-role-admin.md) | [改ざんできない Cookie と DB でのセッション確認（API Gateway + Lambda）](system/user-role-admin/2026-11-28-cookie-session.md) | se4ki6 |
| [友だち申請](../practice/system/friend-request.md) | [RDB（RDS）と申請・友だちテーブルの複合インデックス](system/friend-request/2026-12-12-rdb-index.md) | se4ki6 |
