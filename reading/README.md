# 読み物

完成した設計を読み、分からないところを質問する。質問の回答は各題材の `QA.md` に残る。書き方は [AGENTS.md](AGENTS.md)。

## system

| 題材 | 一言 | 派生 |
| --- | --- | --- |
| [EC の共有 DB 権限設計](platform/access-control/ec-shared-db-roles/README.md) | モノリスから分割を始めた EC サイト。 | — |
| [社内ドキュメント RAG チャット](data/search/internal-rag-chat/README.md) | 社員が自然言語で質問すると、社内ドキュメントを検索し、根拠付きで回答するチャットサービス。 | — |
| [IoT テレメトリ](messaging/event-driven/iot-telemetry/README.md) | 工場のセンサーなど 50 万台のデバイスが 1 分ごとに計測値を送る。 | — |
| [ライブチケット販売サービス](data/consistency/live-ticket-sales/README.md) | 1万席の座席指定チケットを、販売開始に殺到する10万人へ売る。 | — |
| [ライブ文字起こし](realtime/media/live-transcript/README.md) | オンライン会議の発言を、話している途中から文字で見せる。 | — |
| [記事メディアの読み取り分散](data/read-scaling/media-read-replicas/README.md) | 記事の閲覧・コメント・編集部の入稿を持つメディア。 | — |
| [ホームタイムライン](data/read-scaling/news-feed/README.md) | 短いテキストを投稿すると、フォローしている人のホームに新しい順で並ぶ。 | aws |
| [決済台帳の高可用構成](data/consistency/payment-ledger-ha/README.md) | ウォレットサービスの残高と取引の台帳。 | — |
| [社内業務システムの閉域ネットワーク設計](platform/network/private-network-app/README.md) | 社員が社内 LAN から VPN 経由で利用する経費精算システム。 | — |
| [商品検索](data/search/product-search/README.md) | 検索バーに入れた語で商品を部分一致で探す。 | — |
| [API レート制限](platform/traffic/rate-limiter/README.md) | API サーバがリクエストを受ける直前に、その API キーの残り回数を判定する。 | aws |
| [リアルタイムチャット(Slack ライク)](realtime/push/realtime-collab-chat/README.md) | ワークスペース・チャンネル単位でメッセージをリアルタイムにやり取りするチャットサービス。 | — |
| [マルチテナント SaaS](platform/access-control/saas-multi-tenant/README.md) | B2B のタスク管理 SaaS。 | — |
| [発災時の安否登録](data/modeling/safety-check/README.md) | 本人が安否を送り、家族が電話番号で最新の 1 件を見る。 | — |
| [サーバーレス関数による出品・画像処理バックエンド](messaging/queue/serverless-media-pipeline/README.md) | フリマアプリでユーザーが出品情報を登録し、商品画像(最大 15MB × 4 枚)をアップロードする。 | — |
| [URL 短縮サービス](data/modeling/url-shortener/README.md) | 長い URL を `https://sho.rt/aZ3k9Qx` のような短い URL に変換し、アクセスされたら元の URL へリダイレクトする。 | aws |
| [Web クローラ](messaging/queue/web-crawler/README.md) | 与えられた URL からページを取得し、リンクを正規化して次の取得キューへ入れる。 | aws |

## code

まだ無い。
