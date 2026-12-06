---
authors: [se4ki6]
created: 2026-11-28
updated: 2026-12-06
---

# ユーザーの権限管理画面

お題: [ユーザーの権限管理画面](../../../practice/system/user-role-admin.md)

> 補足（AI）: 元の回答は手書き風の構成図1枚だった。黒・橙・青の書き込みを回答として文章と Mermaid に起こし、赤の書き込みは後から付いた講評とみなして振り返りに回した。

## 回答

![同じブラウザの2つのタブのうち、1つ目ではログイン済みの人が開いた鍵と砂時計のそばに立ち、2つ目では別の人が扉の前で盾に止められている](img/second-tab-blocked.webp)

### 構成

ログインと一覧取得を、API Gateway の後ろの別々の Lambda で受ける。ユーザーとログインの状態（Cookie の値）は同じ DB に置く。

```mermaid
flowchart LR
    Browser["ブラウザ<br>ログイン画面・管理画面"]
    APIGW["API Gateway"]

    subgraph Lambdas["Lambda"]
        Auth["認証情報取得"]
        List["一覧取得"]
    end

    DB[("DB<br>ユーザー・role・Cookie の値")]

    Browser -->|"認証リクエスト（POST）"| APIGW
    Browser -->|"一覧情報リクエスト（Cookie ヘッダ）"| APIGW
    APIGW --> Auth
    APIGW --> List
    Auth -->|"ID・パスワードの確認、Cookie の値を UPDATE"| DB
    List -->|"Cookie でユーザーを解決、一覧を SELECT"| DB
```

### ログイン

```mermaid
sequenceDiagram
    participant B as ブラウザ（ログイン画面）
    participant G as API Gateway
    participant A as Lambda（認証情報取得）
    participant DB as DB

    B->>G: 認証リクエスト（POST、ID・パスワード）
    G->>A: 転送
    A->>DB: ID・パスワードの組があるか
    A->>DB: UPDATE（ユーザーに Cookie の値を持たせる）
    A-->>B: レスポンスで改ざんできない Cookie を返す
    B->>B: 成功したら管理画面へ
```

### 一覧の取得

```mermaid
sequenceDiagram
    participant B as ブラウザ（管理画面）
    participant G as API Gateway
    participant L as Lambda（一覧取得）
    participant DB as DB

    B->>G: 一覧情報リクエスト（Cookie ヘッダに Cookie の値）
    G->>L: 転送
    L->>DB: SELECT id, role FROM DB WHERE Cookie = xxx
    Note over L: リクエストしたユーザーを解決
    alt role が管理者
        L->>DB: SELECT Top100（一覧情報）FROM DB
        L-->>B: 一覧
    end
```

- ログインの状態は、改ざんできない Cookie と、DB に持たせた Cookie の値の組で表す。リクエストのたびに Cookie からユーザーを引き、role をサーバー側で確かめる。

## 振り返り

- **良かった判断**
  - ログインの状態をサーバー側（DB の Cookie の値）でも持ち、一覧のリクエストのたびに Cookie からユーザーと role を引き直していること。画面の表示だけに頼らず、管理者かどうかをサーバーで判定している。
- **残った問い**
  - 毎回のリクエストで DB から Cookie を引くと、DB の負荷はどれくらいか。Cookie の値と有効期限を Redis などのキャッシュに持たせたら、何が軽くなり、何に気を付けることになるか。
  - 「最後の操作から1時間は再ログイン不要」を、Cookie の値と有効期限のどこで、どう延ばすか。
  - 同じブラウザの別のタブで別のユーザーがログインしようとしたとき、それを拒否する仕組みは、この構成のどこに入るか。
  - 名前の部分一致検索（2文字以上・最大1,000人で打ち切り）と、管理者だけの絞り込みを、どの問い合わせとインデックスで実現するか。10万人で最悪どのくらいかかるか。
  - 一覧の Top100 は、名前の昇順の何ページ目をどう指定するか。2ページ目以降はどう取るか。
  - 権限を変える流れはどうなるか。管理者 A が誰かの権限を UPDATE している間に、別の管理者 B が A を一般ユーザーに降格したら、A の UPDATE は通ってよいか。1つの問い合わせの条件で防ぐのと、トランザクションで防ぐのとでは、何が違うか。
  - 一覧の結果を API Gateway のキャッシュに持たせられないか。持たせるなら、キャッシュのキーと、権限が変わったときの古さはどう考えるか。
  - ユーザーが増えたときに DB をどうスケールさせるか。DynamoDB のようなキー・バリューのストアに移すなら、名前の部分一致検索や名前順の一覧はどうなるか。
  - パスワードは DB にどんな形で持つか。
- **次に試すなら**
  - 権限変更の API を足し、2人の管理者が同時に互いを降格したときの結果を決める。
  - 部分一致検索の候補（DB の機能だけで行う・全文検索エンジンを足す）を比べ、10万人での最悪の応答時間を見積もる。
