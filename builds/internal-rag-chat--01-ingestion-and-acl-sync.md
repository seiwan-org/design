---
type: Build Note
status: recorded
build: internal-rag-chat
---

# ADR 01: SharePoint 文書取り込みと ACL 同期パイプラインの方式

## 段

### 背景

- SharePoint Online / OneDrive for Business 上の 100 万文書(約 1,000 万ページ、1,500 万チャンク)を検索対象とし、文書更新は 1 時間以内、権限(ACL)変更は 15 分〜1 時間以内に検索インデックスへ反映する必要がある。
- 取り込み時のテキスト抽出コストおよび Embedding 再計算コストを抑えつつ、確実に権限トリミング用の ACL を同期したい。

### 選択肢

1. **選択肢 A: Azure AI Search 組み込みの SharePoint Indexer (Pull 型)**
   - AI Search のマネージド機能で SharePoint から定期クロールする。
2. **選択肢 B: Microsoft Graph Delta API + Service Bus + カスタム Worker (Push 型) + ハイブリッド抽出**
   - 自前のスケジューラで Graph `delta` API を叩き、変更イベントを「本文更新」と「ACL 更新」に分けて Service Bus キューへ投入し、Container Apps Jobs で並列処理して AI Search に Push する。
   - テキスト抽出は Office 文書・テキスト PDF をコンテナ内 OSS パーサーで処理し、スキャン PDF・複雑帳票のみ Azure AI Document Intelligence にフォールバックする。

## 決めたこと

**選択肢 B (カスタム Push パイプライン + ハイブリッド抽出)** を採用する。

## 理由

1. **ACL のみ変更時のコストと速度**: SharePoint 上でフォルダやファイルの権限だけが変更された場合、選択肢 B であれば Blob Storage 上のチャンク ID リストを参照して AI Search の `allowed_principals` フィールドだけを `merge` 更新でき、再テキスト抽出・再 Embedding が一切不要になる。
2. **1,000 万ページの抽出コスト削減**: 全ページを Document Intelligence (Layout: 約 \$10 / 1,000 ページ) に通すと初回だけで約 \$100,000 かかる。ネイティブ Office ファイルやテキスト PDF を OSS パーサーで処理し、必要な文書だけ Document Intelligence を使うことで抽出コストを 80〜90% 以上削減できる。
3. **100 万文書規模でのスループット制御**: Service Bus と KEDA によるワーカー並列度制御により、優先度の高い「ACL 変更キュー」を「大量の本文更新キュー」に詰まらせず 15 分〜1 時間以内に反映できる。

### トレードオフ

- マネージド Indexer と比べて、Delta Token の状態管理、リトライ・デッドレターキュー(DLQ)処理、パーサーのメンテナンスを自前で実装・運用するコストが発生する。
