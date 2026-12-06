---
authors: [seiwan]
created: 2026-11-26
updated: 2026-12-06
---

# API レート制限

API サーバがリクエストを受ける直前に、その API キーの残り回数を判定する。超えていれば `429` と `Retry-After` を返し、アプリの処理には入らない。

## 目次

- [01-design.md](01-design.md) — 設計の本文（前提・構成・判断・問い）
- [aws.md](aws.md) — 派生: API レート制限: AWS（基本との差分）
- [QA.md](QA.md) — 質問と回答
