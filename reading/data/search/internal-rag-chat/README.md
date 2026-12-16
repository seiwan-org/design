---
authors: [seiwan]
created: 2026-11-26
updated: 2026-12-06
---

# 社内ドキュメント RAG チャット

社員が自然言語で質問すると、社内ドキュメント(規程・手順書・設計書など)を検索し、根拠付きで回答するチャットサービス。

## 目次

- [01-design.md](01-design.md) — 設計の本文（要件・規模見積もり・全体構成・API・データモデル・深掘り）
- [decisions/01-ingestion-and-acl-sync.md](decisions/01-ingestion-and-acl-sync.md) — ADR 01: SharePoint 文書取り込みと ACL 同期パイプラインの方式
- [decisions/02-llm-gateway-and-multi-region.md](decisions/02-llm-gateway-and-multi-region.md) — ADR 02: LLM 推論のマルチリージョン分散と AI Gateway (APIM) の導入
- [decisions/03-security-trimming-and-group-cache.md](decisions/03-security-trimming-and-group-cache.md) — ADR 03: 権限トリミング (ACL フィルタ) と Entra ID グループ解決方式
