---
type: Build Note
status: recorded
build: internal-rag-chat
---

# ADR 02: LLM 推論のマルチリージョン分散と AI Gateway (APIM) の導入

## 段

### 背景

- ピーク時(312 RPM)において、最終回答生成モデル(`gpt-4o` 等)で約 1.4M TPM、クエリ書き換えモデル(`gpt-4o-mini` 等)で約 0.16M TPM、さらに取り込みパイプラインの Embedding で約 0.3M TPM のトークンスループットが必要となる。
- 非機能要件として「社内機密データを日本リージョン内に保持すること」が求められる一方、Japan East 単一リージョンの標準クォータだけではピーク時の 429 (Too Many Requests) やリージョン障害時の停止リスクが高い。

### 選択肢

1. **選択肢 A: Japan East 単一リージョン限定 + アプリ内 SDK リトライ**
   - 推論も完全に Japan East 内に閉じ、APIM を挟まずChat API から直接 Azure OpenAI を呼び出す。
2. **選択肢 B: 保存データは日本限定 + ステートレス推論のマルチリージョン/Global Standard 許容 + APIM AI Gateway**
   - DB・ストレージ・検索インデックスは Japan East に固定しつつ、データを一切保存しない(Zero Data Retention / Abuse Monitoring オプトアウトまたは Global Standard)推論エンドポイントに限り他リージョンへのフェイルオーバー・負荷分散を許容する。
   - 前段に Azure API Management (APIM) を配置し、AI Gateway ポリシーで制御する。

## 決めたこと

**選択肢 B (保存データ日本限定 + ステートレス推論のマルチリージョン分散 + APIM AI Gateway)** を採用する。

## 理由

1. **ピーク 1.4M TPM の安定供給と TTFT 3 秒以内の達成**: 単一リージョンで 429 エラーによる待機リトライが発生すると、p95 3 秒以内の TTFT 目標を守れない。APIM のバックエンドプールで複数リージョンまたは Global Standard を束ねることで、クォータ上限と可用性(99.9%)を両立できる。
2. **ガバナンスとコスト管理の一元化**: APIM の `azure-openai-token-limit` ポリシーおよび `azure-openai-emit-token-metric` ポリシーにより、アプリケーションコードを複雑化させずに部署/ユーザー単位のトークン制限やコスト監視を行える。
3. **オンライン系と取り込み系のクォータ分離**: 取り込みバッチの Embedding が急増してもオンラインチャットの推論クォータを圧迫しないよう、APIM およびデプロイメントレベルで優先度・レート制限を分離できる。

### トレードオフ

- APIM (VNet 統合対応 SKU) の月額固定コストと、数ミリ秒〜十数ミリ秒のゲートウェイホップのオーバーヘッドが追加される。
- セキュリティ・法務部門に対し、「推論通信は暗号化され、他リージョン側には一切データが永続化されないこと」を説明・合意する必要がある。
