---
type: Build Note
status: recorded
build: internal-rag-chat
---

# ADR 03: 権限トリミング (ACL フィルタ) と Entra ID グループ解決方式

## 段

### 背景

- 社員が閲覧権限を持たない社内文書が RAG の検索結果や回答に混入することを防ぐ必要がある。
- 5 万人規模の Entra ID テナントでは、1 人の社員がネストされたセキュリティグループや M365 グループを含めて 200 個以上のグループに所属することがあり、JWT トークンの `groups` クレーム上限(Group Overage)に達する。
- また、SharePoint 側の権限変更は 15 分〜1 時間以内に反映する必要がある。

### 選択肢

1. **選択肢 A: 検索後に SharePoint API でリアルタイム権限チェック (Post-filtering)**
   - AI Search では権限を見ずに上位 K 件を取得し、その後 MS Graph API で各文書へのアクセス権を都度確認して除外する。
2. **選択肢 B: インデックスへの ACL 同期 (Pre-filtering) + Graph API グループ展開の短期キャッシュ**
   - 取り込み時に SharePoint の権限を Entra ID の User/Group Object ID リスト(`allowed_principals`)に正規化して AI Search の各チャンクに格納する。
   - 検索時はユーザーの所属グループ一覧(`transitiveMemberOf`)をキャッシュ(TTL 10 分)付きで取得し、`search.in(allowed_principals, ...)` で事前フィルタ(Pre-filtering)する。

## 決めたこと

**選択肢 B (インデックス ACL 事前フィルタ + Graph API グループ展開の短期キャッシュ)** を採用する。

## 理由

1. **Recall (検索再現率) の確保**: 選択肢 A (Post-filtering) では、たとえば上位 50 件のチャンクがすべて「他部署の機密文書」だった場合、フィルタ後に 0 件になってしまい、本来ユーザーが読めるはずの 51 位以下の文書を見落とす。AI Search の Pre-filtering (`search.in`) を使えば、最初から権限のあるチャンク集合の中で上位 K 件を取得できる。
2. **レイテンシ (TTFT 3 秒以内) の達成**: 検索のたびに数十件の文書に対して SharePoint API で権限確認を行うと数秒の遅延が発生するが、グループ一覧キャッシュ(TTL 10 分) + `search.in` であれば数十ミリ秒で完了する。
3. **Group Overage 問題の回避**: JWT の `groups` クレームに依存せずバックエンドで `getMemberObjects` を呼んでキャッシュするため、所属グループ数が 200 を超える社員でも確実に動作する。

### トレードオフ

- ユーザーのグループ脱退から最大 10 分(キャッシュ TTL)、SharePoint 側の ACL 変更から最大 15〜60 分(Delta Sync 間隔 + キュー処理)の反映タイムラグが生じる(非機能要件の許容範囲内)。
- SharePoint 上で「拒否(Deny)権限」や特殊な独自権限継承破壊がある場合は、取り込みワーカー側で有効な許可プリンシパル一覧へ展開・正規化するロジックが必要になる。
