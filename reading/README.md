# 読み物

完成した設計を読み、分からないところを質問する。質問の回答は各題材の `QA.md` に残る。書き方は [AGENTS.md](AGENTS.md)。

分野 > 単元の順に並べている（上から読むのが推奨の順）。規模（system / code）は列で示す。

<!-- 一覧は curriculum.yaml（生成コピー）と answers/ のフォルダから `just index` で生成する。手で編集しない -->
<!-- topics:start -->
## データの持ち方と読み書き（`data`）

### データモデルの基本（`data/modeling`）

| 題材 | 一言 | 規模 | 派生 |
| --- | --- | --- | --- |
| [URL 短縮サービス](data/modeling/url-shortener/README.md) | 長い URL を `https://sho.rt/aZ3k9Qx` のような短い URL に変換し、アクセスされたら元の URL へリダイレクトする。 | system | aws |
| [発災時の安否登録](data/modeling/safety-check/README.md) | 本人が安否を送り、家族が電話番号で最新の 1 件を見る。 | system | — |

### 読み取りを捌く（`data/read-scaling`）

| 題材 | 一言 | 規模 | 派生 |
| --- | --- | --- | --- |
| [記事メディアの読み取り分散](data/read-scaling/media-read-replicas/README.md) | 記事の閲覧・コメント・編集部の入稿を持つメディア。 | system | — |
| [ホームタイムライン](data/read-scaling/news-feed/README.md) | 短いテキストを投稿すると、フォローしている人のホームに新しい順で並ぶ。 | system | aws |

### 検索（`data/search`）

| 題材 | 一言 | 規模 | 派生 |
| --- | --- | --- | --- |
| [商品検索](data/search/product-search/README.md) | 検索バーに入れた語で商品を部分一致で探す。 | system | — |
| [社内ドキュメント RAG チャット](data/search/internal-rag-chat/README.md) | 社員が自然言語で質問すると、社内ドキュメントを検索し、根拠付きで回答するチャットサービス。 | system | — |

### 同時実行と整合性（`data/consistency`）

| 題材 | 一言 | 規模 | 派生 |
| --- | --- | --- | --- |
| [ライブチケット販売サービス](data/consistency/live-ticket-sales/README.md) | 1万席の座席指定チケットを、販売開始に殺到する10万人へ売る。 | system | — |
| [決済台帳の高可用構成](data/consistency/payment-ledger-ha/README.md) | ウォレットサービスの残高と取引の台帳。 | system | — |

## 非同期処理（`messaging`）

### キュー（`messaging/queue`）

| 題材 | 一言 | 規模 | 派生 |
| --- | --- | --- | --- |
| [サーバーレス関数による出品・画像処理バックエンド](messaging/queue/serverless-media-pipeline/README.md) | フリマアプリでユーザーが出品情報を登録し、商品画像(最大 15MB × 4 枚)をアップロードする。 | system | — |
| [Web クローラ](messaging/queue/web-crawler/README.md) | 与えられた URL からページを取得し、リンクを正規化して次の取得キューへ入れる。 | system | aws |

### イベント駆動（`messaging/event-driven`）

| 題材 | 一言 | 規模 | 派生 |
| --- | --- | --- | --- |
| [IoT テレメトリ](messaging/event-driven/iot-telemetry/README.md) | 工場のセンサーなど 50 万台のデバイスが 1 分ごとに計測値を送る。 | system | — |

## リアルタイム（`realtime`）

### サーバーからの配信（`realtime/push`）

| 題材 | 一言 | 規模 | 派生 |
| --- | --- | --- | --- |
| [リアルタイムチャット(Slack ライク)](realtime/push/realtime-collab-chat/README.md) | ワークスペース・チャンネル単位でメッセージをリアルタイムにやり取りするチャットサービス。 | system | — |

### 音声と文字起こし（`realtime/media`）

| 題材 | 一言 | 規模 | 派生 |
| --- | --- | --- | --- |
| [ライブ文字起こし](realtime/media/live-transcript/README.md) | オンライン会議の発言を、話している途中から文字で見せる。 | system | — |

## 基盤とアクセス制御（`platform`）

### 閉域ネットワーク（`platform/network`）

| 題材 | 一言 | 規模 | 派生 |
| --- | --- | --- | --- |
| [社内業務システムの閉域ネットワーク設計](platform/network/private-network-app/README.md) | 社員が社内 LAN から VPN 経由で利用する経費精算システム。 | system | — |

### 権限とテナント分離（`platform/access-control`）

| 題材 | 一言 | 規模 | 派生 |
| --- | --- | --- | --- |
| [EC の共有 DB 権限設計](platform/access-control/ec-shared-db-roles/README.md) | モノリスから分割を始めた EC サイト。 | system | — |
| [マルチテナント SaaS](platform/access-control/saas-multi-tenant/README.md) | B2B のタスク管理 SaaS。 | system | — |

### 流量制御（`platform/traffic`）

| 題材 | 一言 | 規模 | 派生 |
| --- | --- | --- | --- |
| [API レート制限](platform/traffic/rate-limiter/README.md) | API サーバがリクエストを受ける直前に、その API キーの残り回数を判定する。 | system | aws |
<!-- topics:end -->
