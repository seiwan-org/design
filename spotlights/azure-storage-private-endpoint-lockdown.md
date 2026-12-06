---
type: Spotlight
status: answered
part: Azure Storage
---

# 01. 閉域化したら一部だけつながらない

## 動いている状況

社内の帳票システムが、ストレージアカウント `contosodocs`(Standard GPv2、HNS なし、東日本リージョン)を使っている。Blob に帳票 PDF を置き、Queue で帳票生成ジョブを受け渡している。

セキュリティ監査で「ストレージがインターネットから到達可能」と指摘され、インフラ担当が次の作業を行った。

1. **アプリ VNet**(`10.10.0.0/16`、東日本)の PE 用サブネットに、`contosodocs` の **blob** 向け Private Endpoint を作成した(IP は `10.10.5.4`)。ポータルの既定のまま、Private DNS ゾーン `privatelink.blob.core.windows.net` も作られ、アプリ VNet にリンクされた
2. ストレージアカウントのネットワーク設定を「**選択した仮想ネットワークと IP アドレスから有効**」にし、規則は何も追加しなかった
3. 認証はこれまでどおり。アプリはマネージド ID + RBAC、バッチは接続文字列(アカウントキー)

```mermaid
flowchart LR
    subgraph ONP[オンプレ拠点]
        DEV[開発者 PC]
        ODNS[社内 DNS サーバー]
    end
    subgraph HUB[ハブ VNet 10.0.0.0/16]
        VGW[VPN ゲートウェイ]
        CDNS[カスタム DNS サーバー<br>Azure DNS へ転送]
    end
    subgraph APP[アプリ VNet 10.10.0.0/16]
        WEB[帳票アプリ]
        PE[Private Endpoint<br>blob 10.10.5.4]
    end
    subgraph BAT[バッチ VNet 10.20.0.0/16]
        JOB[夜間バッチ VM]
    end
    ST[(contosodocs<br>Blob / Queue)]
    MON[診断ログの出力<br>Azure Monitor]

    DEV --- VGW
    HUB <-->|ピアリング| APP
    HUB <-->|ピアリング| BAT
    WEB --> PE --> ST
    JOB -.-> ST
    MON -.-> ST
```

- バッチ VNet は DNS サーバーとしてハブの **カスタム DNS サーバー** を指定している(このサーバーは、知らない名前を Azure の既定 DNS `168.63.129.16` に転送する)
- Private DNS ゾーンにリンクされているのは **アプリ VNet だけ**
- オンプレの社内 DNS は、`*.core.windows.net` を普通にインターネットの DNS で解決している

作業後、次のことが起きた。

| # | 誰が | 何をしたか | 結果 |
| --- | --- | --- | --- |
| A | 帳票アプリ | Blob から PDF を読む | 成功 |
| B | 帳票アプリ | Queue にジョブを送る | `403 AuthorizationFailure`(This request is not authorized to perform this operation) |
| C | 夜間バッチ VM | Blob に PDF を書く | `403 AuthorizationFailure`。VM 上で `nslookup contosodocs.blob.core.windows.net` すると **パブリック IP** が返る |
| D | 開発者 PC(VPN 接続中) | Storage Explorer で Blob を開く | 403。`nslookup` は **パブリック IP** |
| E | 開発者 PC(VPN 接続中) | Azure ポータルでストレージアカウントを開く | コンテナー一覧は表示される。コンテナーを開くと「このリクエストは、この操作を実行する権限がありません」 |
| F | Azure Monitor | 他リソースの診断ログを `contosodocs` に出力 | 出力が止まった |

さらに、別の担当者が C を直そうとして、IP 規則に `10.20.0.0/16` を追加しようとしたが、**保存時にエラー** になった。そこで今度はバッチ VM の NIC に付いているパブリック IP を IP 規則に追加したが、**C は直らなかった**。

## 掘る部品

Azure Storage は、帳票のファイルと、生成ジョブのキューを預かる。

### 最初に押さえる: 「ACL」は2種類ある

Azure Storage で「ACL」と言うと、まったく別の2つを指すことがある。混ざると理解が崩れるので、シナリオも分けている。

| 呼び方 | 正体 | 何を制御するか | シナリオ |
| --- | --- | --- | --- |
| ネットワーク ACL(`networkAcls`、ストレージファイアウォール) | ARM のプロパティ名が `networkAcls`。仮想ネットワーク規則 / IP 規則 / リソースインスタンス規則 / 信頼されたサービスの例外 | **どこから来た通信を** パブリックエンドポイントで受け付けるか | [01](azure-storage-private-endpoint-lockdown.md) |
| Data Lake の ACL(POSIX ライク ACL) | 階層型名前空間(HNS)を有効にしたアカウントで、ディレクトリ・ファイルごとに付ける `rwx` | **誰が** どのディレクトリ・ファイルに何をできるか | [02](azure-storage-data-lake-acl.md) |

さらにその上下に、Private Endpoint(経路)・DNS(名前解決)・RBAC / SAS / アカウントキー(認可)が重なる。通信は「名前解決 → 経路 → ネットワーク規則 → 認証・認可」の順に関門を通る、と考えると切り分けやすい。

### 機能マップ

#### ネットワーク

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| パブリックネットワークアクセス | `Enabled` / 選択したネットワークのみ / `Disabled`、`defaultAction` との関係 | [01](azure-storage-private-endpoint-lockdown.md) |
| 仮想ネットワーク規則 + サービスエンドポイント | サブネット単位の許可、宛先はパブリック IP のまま、同一リージョン / `Storage.Global` | [01](azure-storage-private-endpoint-lockdown.md) |
| IP 規則 | パブリック IP のみ、同一リージョンからの通信には効かない | [01](azure-storage-private-endpoint-lockdown.md) |
| リソースインスタンス規則 / 信頼されたサービスの例外 | VNet に入れられない Azure サービスをどう通すか | [01](azure-storage-private-endpoint-lockdown.md) |
| Private Endpoint | サブリソース(blob / dfs / file / queue / table / web)ごとに必要、承認フロー、ファイアウォールの対象外 | [01](azure-storage-private-endpoint-lockdown.md) |
| Private DNS ゾーン / カスタム DNS | `privatelink.*` の CNAME、VNet リンク、オンプレ・ピアリング先からの名前解決 | [01](azure-storage-private-endpoint-lockdown.md) |
| コントロールプレーンとデータプレーン | ファイアウォールはデータプレーンだけ。ポータルで「見えるのに開けない」 | [01](azure-storage-private-endpoint-lockdown.md) |
| ネットワークセキュリティ境界(NSP) | `SecuredByPerimeter`、PaaS 同士の境界 | - |

#### 認証・認可

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| アカウントキー(Shared Key) | 全権限、ACL・RBAC が効かない、`allowSharedKeyAccess` で無効化 | [02](azure-storage-data-lake-acl.md) |
| SAS(アカウント / サービス / ユーザー委任) | 有効期限、保存されたアクセスポリシーでの失効、ユーザー委任 SAS と ACL | [02](azure-storage-data-lake-acl.md)(一部) |
| Entra ID + RBAC | データアクション(`Storage Blob Data *`)と管理アクションの違い、スコープ(アカウント / コンテナー) | [02](azure-storage-data-lake-acl.md) |
| ABAC(ロール割り当て条件) | パスやタグで RBAC を絞る | - |
| Data Lake の ACL | アクセス ACL / 既定 ACL、Execute の意味、既存の子に反映されない、評価順(RBAC が先) | [02](azure-storage-data-lake-acl.md) |
| 匿名アクセス(パブリック BLOB) | `allowBlobPublicAccess`、コンテナーのアクセスレベル | - |

#### データ管理・運用

| 機能 | 論点 | シナリオ |
| --- | --- | --- |
| アカウントの種類 / パフォーマンス | Standard GPv2 / Premium(BlockBlob, FileStorage) | - |
| アクセス層 | Hot / Cool / Cold / Archive、リハイドレート、早期削除 | - |
| ライフサイクル管理 | 層の自動移動・削除 | - |
| データ保護 | 論理削除、バージョン管理、ポイントインタイムリストア、不変ストレージ(WORM) | - |
| 冗長性 | LRS / ZRS / GRS / GZRS / RA-*、フェイルオーバー | - |
| 暗号化 | Microsoft 管理キー / CMK、インフラ暗号化 | - |
| 監視 | 診断ログ、メトリクス、Defender for Storage | - |
| 性能・制限 | アカウント / BLOB ごとのスケール目標、パーティション、503 | - |

### 似たサービス・競合サービス

| サービス | 一言でいうと | 比較シナリオ |
| --- | --- | --- |
| [Azure Storage Queue](azure-storage-queue-report-generation-queue.md) | このストレージアカウントの Queue サービス。ネットワーク・認可の仕組みは共通 | - |
| Azure NetApp Files | 高性能な NFS / SMB ファイル共有 | - |
| Amazon S3 | AWS のオブジェクトストレージ。バケットポリシー、VPC エンドポイント(Gateway / Interface) | - |
| Google Cloud Storage | GCP のオブジェクトストレージ。IAM、VPC Service Controls | - |

**Data Lake のアクセス制御(RBAC と ACL)**

調査日: 2026-10-23

前提: 階層型名前空間(HNS)が有効なストレージアカウント。HNS が無効なら ACL はなく、RBAC のルールだけが適用される。

### 認可の種類と ACL が効く範囲

- Data Lake は Azure RBAC、ABAC(ロール割り当て条件)、POSIX ライクな ACL、Shared Key、SAS をサポートする
- **Shared Key・アカウント SAS・サービス SAS** は Entra ID の ID を持たないので、RBAC・ABAC・ACL は **効かない**
    - Shared Key の呼び出し元は実質スーパーユーザー。所有者の変更や ACL の変更を含む全操作ができる
    - **ユーザー委任 SAS** は Entra 資格情報で保護されているので ACL を適用できる(省略可能なパラメーター `suoid` を使うと、そのオブジェクト ID で POSIX ACL チェックを行う)
- 出典: https://learn.microsoft.com/azure/storage/blobs/data-lake-storage-access-control-model

### RBAC と ACL の評価順

1. 主体にロール割り当てがあるか → あれば条件(ABAC)を評価、なければ ACL を評価
2. 条件がなければアクセス許可。条件があり、すべて一致すれば許可、一致しなければ ACL を評価
3. ACL が要求されたアクセスを許可すれば許可、そうでなければ拒否

- RBAC が先に評価され、十分な権限があれば ACL は無視される。そのため **ACL で RBAC の付与を制限(拒否)することはできない**
- RBAC は粗い粒度(アカウント・コンテナー)、ACL は細かい粒度(ディレクトリ・ファイル)を想定
- ロール割り当てはサブスクリプション → リソースグループ → アカウント → コンテナーへ継承される
- 出典: https://learn.microsoft.com/azure/storage/blobs/data-lake-storage-access-control-model#how-permissions-are-evaluated

### ACL の仕組み

- 各ファイル・ディレクトリが ACL を持つ。エントリーの主体はユーザー、グループ、サービスプリンシパル、マネージド ID
- **アクセス ACL**: そのオブジェクトへのアクセスを制御する(ファイル・ディレクトリ両方)
- **既定 ACL**: ディレクトリに付けるテンプレート。その下に **新しく作られる** 子の ACL を決める。ファイルには既定 ACL はない
- 親の既定 ACL を変えても、**既存の子** のアクセス ACL・既定 ACL は変わらない。既存の子を変えるには ACL を再帰的に追加・更新・削除する
- 権限の意味

| 権限 | ファイル | ディレクトリ |
| --- | --- | --- |
| Read (R) | ファイルの内容を読む | 一覧するには Read + Execute が必要 |
| Write (W) | 書き込み・追記 | 子を作るには Write + Execute が必要 |
| Execute (X) | Data Lake では意味なし | 子をたどる(traverse)のに必要 |

- ACL だけで(RBAC なしで)ファイルの読み書きを許可するには、コンテナーのルートからそのファイルまでの **各ディレクトリに Execute** が必要
- 例(`/Oregon/Portland/Data.txt`、ACL のみの場合)

| 操作 | `/` | `Oregon/` | `Portland/` | `Data.txt` |
| --- | --- | --- | --- | --- |
| Data.txt を読む | `--X` | `--X` | `--X` | `R--` |
| Data.txt に追記 | `--X` | `--X` | `--X` | `RW-` |
| Data.txt を削除 | `--X` | `--X` | `-WX` | `---` |
| Data.txt を作成・更新 | `--X` | `--X` | `-WX` | `---` |
| `/Oregon/` を一覧 | `--X` | `R-X` | `---` | `---` |

- ディレクトリとその中身を削除するには、親に Write + Execute、削除するディレクトリとその中の各ディレクトリに Read + Write + Execute が必要
- 出典: https://learn.microsoft.com/azure/storage/blobs/data-lake-storage-access-control

### 所有者・評価順・マスク

- ID の評価順: スーパーユーザー → 所有ユーザー → 名前付きユーザー → 所有グループ・名前付きグループ → その他。最初に当てはまった ID の権限が使われる
- 名前付きグループはまとめて評価し、どれかが要求権限を満たせば許可
- マスクは名前付きユーザー・名前付きグループ・所有グループのエントリーの上限を決める
- 作成者が所有ユーザーになる。Shared Key / アカウント SAS / サービス SAS で作成した場合、所有者と所有グループは `$superuser`
- 新しい項目の所有グループは親ディレクトリからコピーされる
- umask は 007 固定(既定 ACL がない親の下で作るとき、other の権限はすべて外れる)
- 出典: https://learn.microsoft.com/azure/storage/blobs/data-lake-storage-access-control

### 推奨・制限

- ACL のエントリーには **Entra のセキュリティグループ** を使う(個人やサービスプリンシパルを直接入れない)。メンバーの増減だけで済み、ACL をツリー全体に再適用しなくてよい
- 1主体のグループ所属は 200 未満を推奨(JWT の制限)
- 制限

| 仕組み | 範囲 | 上限 |
| --- | --- | --- |
| Azure RBAC | アカウント、コンテナー、サブスクリプション / リソースグループ | サブスクリプションあたり 4,000 ロール割り当て |
| ACL | ディレクトリ、ファイル | 1ファイル・1ディレクトリあたり 32 エントリー(実質 28)。アクセス ACL と既定 ACL はそれぞれ 32 |

- 削除されたユーザーの ACL エントリーは GUID で表示される。手動で消す
- 出典: https://learn.microsoft.com/azure/storage/blobs/data-lake-storage-access-control

**ネットワークセキュリティ(ファイアウォール・Private Endpoint)**

調査日: 2026-10-23

### ストレージファイアウォール(ネットワーク規則)

- ファイアウォール規則は **パブリックエンドポイント** へのアクセスを制御する。既定ではすべてのネットワークからの接続を許可する
- 規則は4種類。規則を設定すると、明示的に許可した送信元だけがパブリックエンドポイント経由でアクセスでき、それ以外は拒否される
    - **仮想ネットワーク規則**: 特定サブネットからの通信を許可。最大 400 個/アカウント。サブネット側でサービスエンドポイントを有効にする必要がある
        - `Microsoft.Storage`: VNet と **同じリージョン** のアカウントに接続
        - `Microsoft.Storage.Global`: 任意のリージョンのアカウントに接続
        - 1サブネットに付けられるのはどちらか一方だけ
    - **IP 規則**: パブリック IP の範囲を許可。最大 400 個/アカウント
    - **リソースインスタンス規則**: VNet や IP で分離できない Azure リソースのインスタンスを許可。ストレージアカウントと同じテナントのリソースに限る。何ができるかはそのインスタンスのロール割り当てで決まる
    - **信頼されたサービスの例外**: ネットワーク境界の外で動く特定の Azure サービスを許可する
- 許可された送信元からの要求も、別途認可(後述の RBAC / SAS / キー)の要件を満たす必要がある
- サービスエンドポイントを有効にしたサブネットからの通信は、送信元がプライベート IP になる。そのため、そのサブネットを IP 規則で許可しても効果はない
- SAS に IP 制限を付けても、ネットワーク規則を超えたアクセスを与えるわけではない
- オンプレからは IP 規則で許可する。ExpressRoute(Microsoft ピアリング)の場合は NAT 後のパブリック IP を許可する
- 出典: https://learn.microsoft.com/azure/storage/common/storage-network-security

#### 制限・注意点

- ファイアウォール規則は **データプレーン** の操作にだけ適用される。コントロールプレーンの操作は対象外
    - コンテナー一覧などはコントロールプレーン経由でも実行できるので、ポータルでは成功することがある。Storage Explorer などから BLOB データにアクセスする操作はファイアウォールの制御を受ける
- REST・SMB を含むすべてのプロトコルに適用される。VM ディスクのトラフィックには影響しない
- 規則に含まれるサブネットを削除すると規則からも消える。同名のサブネットを作り直しても自動では許可されない
- 信頼されたサービスからのアクセスは、他のネットワーク制限より **優先** される。「選択したネットワーク」から「無効」に切り替えても、設定済みのリソースインスタンス規則や例外(信頼されたサービスの許可を含む)は有効なまま残る
- テンプレートで `publicNetworkAccess` を `Disabled` にしても `defaultAction` が `Allow` のまま残ることがある(`publicNetworkAccess` が優先されるが、Defender 等は `defaultAction` を見て警告する)
- IP 規則の制限
    - パブリック IP のみ。RFC 1918 のプライベート範囲(10.x、172.16〜31.x、192.168.x)は指定できない
    - `/31`・`/32` の範囲指定は不可(個別 IP として指定する)。IPv4 のみ
    - **ストレージアカウントと同じリージョンから来る要求には効かない**(同一リージョンの Azure サービスはプライベートな Azure IP で通信するため)。同一リージョンは仮想ネットワーク規則で許可する
    - サービスエンドポイントを有効にしたペアリージョンの VNet のクライアントも、IP 規則では制御できない
- 出典: https://learn.microsoft.com/azure/storage/common/storage-network-security-limitations

#### 信頼されたサービス

- 同じテナントに登録されたリソースとして許可されるもの(例): Azure Backup、Event Grid(BLOB イベント発行、Storage Queue への配信)、Event Hubs Capture、Azure Monitor(リソースログ等の書き込み)、Network Watcher(フローログ)、Site Recovery など
- マネージド ID ベースで許可されるもの(例): API Management、AI Search、Foundry Tools など。インスタンスに適切な権限が必要
- 出典: https://learn.microsoft.com/azure/storage/common/storage-network-security-trusted-azure-services

### Private Endpoint

- VNet 内に、ストレージのサービスごとに別のプライベート IP を持つネットワークインターフェイスを作る。通信は VNet と Microsoft バックボーン上の Private Link を通る
- GPv1 アカウントでは使えない
- Private Endpoint を作っても、パブリックエンドポイントは **自動では閉じない**。閉じるにはファイアウォールを別途設定する
- ストレージファイアウォールはパブリックエンドポイントだけを制御するので、Private Endpoint のある VNet からの通信に許可規則は不要。代わりに **承認(consent)フロー** で接続を許可する(作成者がアカウントの所有者なら自動承認)
- Private Endpoint が構成されていれば、パブリックネットワークアクセスが無効でも、関連する VNet からの通信は許可される
- **サブリソースごとに** 別の Private Endpoint が必要: `blob` / `dfs` / `file` / `queue` / `table` / `web`
    - Data Lake(`dfs`)を作るなら `blob` も作る(dfs 向けの操作が blob にリダイレクトされることがある)。逆に blob だけだと ACL 管理・ディレクトリ作成などが失敗する
    - RA-GRS でセカンダリを読むには、セカンダリ用の Private Endpoint も別に作る(フェイルオーバー用には不要)
- 接続文字列は **パブリックと同じもの** を使う。`privatelink` サブドメインの URL で接続しない
- サービスエンドポイントを使うサブネットにも Private Endpoint を作れる
- アカウント間で BLOB をコピーするときは、クライアントが両方のアカウントにネットワーク的に到達できる必要がある
- 出典: https://learn.microsoft.com/azure/storage/common/storage-private-endpoints

#### DNS

- Private Endpoint を作ると、`<account>.blob.core.windows.net` の CNAME が `<account>.privatelink.blob.core.windows.net` を向くようになる
- VNet の外から引くと、`privatelink` 名がさらにパブリックエンドポイントへ CNAME され、パブリック IP が返る
- Private DNS ゾーン(`privatelink.blob.core.windows.net` 等)がリンクされた VNet から引くと、`privatelink` 名の A レコードでプライベート IP が返る
- カスタム DNS / オンプレ DNS を使う場合、`privatelink` サブドメインを Private DNS ゾーンへ委任(転送)するか、自前の DNS に A レコードを登録する

| サービス | サブリソース | ゾーン名 |
| --- | --- | --- |
| Blob | `blob` | `privatelink.blob.core.windows.net` |
| Data Lake | `dfs` | `privatelink.dfs.core.windows.net` |
| File | `file` | `privatelink.file.core.windows.net` |
| Queue | `queue` | `privatelink.queue.core.windows.net` |
| Table | `table` | `privatelink.table.core.windows.net` |
| 静的 Web サイト | `web` | `privatelink.web.core.windows.net` |

- 既知の制約: VNet N1 に A1 の blob 用 Private Endpoint があり、別アカウント A2 も(別 VNet で)blob 用 Private Endpoint を持つ場合、N1 のクライアントは A2 にも Private Endpoint 経由でアクセスする必要がある(DNS の変更による)
- 出典: https://learn.microsoft.com/azure/storage/common/storage-private-endpoints#dns-changes-for-private-endpoints

## 周りの役割

- 帳票アプリ、夜間バッチ、開発者の端末が、同じ帳票置き場を使う。
- 名前解決、拠点間の経路、ネットワークの許可、認可は、別々の層である。
- 診断ログの送り先は、帳票を読む処理とは別の役割である。

## 問題

1. 通信がストレージに届くまでの関門を「名前解決 → 経路(Private Endpoint / パブリックエンドポイント)→ ネットワーク規則(ファイアウォール)→ 認証・認可」の4層に分けて、A〜F がそれぞれ **どの層で止まった(または通った)か** を表にしてください
2. 手順 2 で規則を1つも追加していないのに、A が成功するのはなぜですか? Private Endpoint 経由の通信とストレージファイアウォールの関係を説明してください
    - あわせて、「Private Endpoint を作れば、パブリックエンドポイントは自動で閉じる」は正しいか答えてください
3. B(Queue だけ失敗)の原因と対処を答えてください。将来 Data Lake(HNS)に移行する場合、同じ観点で気をつけることは何ですか?
4. C と D を直すには、DNS をどう構成しますか? バッチ VNet(カスタム DNS 経由)とオンプレ(社内 DNS)の両方について、名前解決の流れを含めて答えてください
    - ヒント: アプリが接続先として `contosodocs.privatelink.blob.core.windows.net` を直接指定する、という直し方は適切ですか?
5. IP 規則の2つの失敗について答えてください
    - `10.20.0.0/16` の追加がエラーになった理由
    - バッチ VM のパブリック IP を許可しても直らなかった理由
6. E で「コンテナー一覧は見えるのに中身が見えない」のはなぜですか? ファイアウォールが対象にする操作の範囲から説明してください
7. F を直す方法を答えてください。「信頼されたサービスの例外」と「リソースインスタンス規則」の違いも含めてください
8. 最終的に「パブリックネットワークアクセスを **無効**」にしたいです。無効化しても残ってしまうアクセス経路はありますか? また、アカウントキーで接続しているバッチについて、ネットワーク以外の観点で気になる点があれば挙げてください
9. (おまけ)今回、Private Endpoint ではなく「サービスエンドポイント + 仮想ネットワーク規則」で閉じる案もありました。C・D・F のそれぞれで、どちらが楽か・どちらでないと実現できないかを比べてください

## 学習者の答え

### 回答

#### 問題1

- B: 認証・認可で止まる
- C: 経路
- D: 経路
- E: ネットワーク規則
- F: 認証・認可

### レビュー

#### 問題1

E は正解。B・F は層の取り違え、C・D は「原因」と「止まった場所」が混ざっています。A も表に入れておくと、通る経路と比べやすくなります。

| # | 名前解決 | 経路 | ネットワーク規則 | 認証・認可 | 止まった層 |
| --- | --- | --- | --- | --- | --- |
| A | プライベート IP(`10.10.5.4`) | PE | 対象外(PE 経由はファイアウォールを通る) | RBAC OK | 通過(成功) |
| B | **パブリック IP**(queue 用の PE がない) | パブリック | **拒否**(規則なし) | (ここまで届かない) | **ネットワーク規則** |
| C | **パブリック IP**(バッチ VNet がゾーンにリンクされていない) | パブリック | **拒否** | (届かない) | **ネットワーク規則**(根本原因は名前解決) |
| D | **パブリック IP**(社内 DNS がインターネットで解決) | パブリック(VPN を通らない) | **拒否** | (届かない) | **ネットワーク規則**(根本原因は名前解決) |
| E | パブリック IP | 一覧取得は管理プレーン、中身はパブリックのデータプレーン | 中身の取得で **拒否** | (届かない) | **ネットワーク規則** |
| F | ー(Azure 内部から) | パブリック | **拒否**(信頼されたサービスの例外なし) | (届かない) | **ネットワーク規則** |

指摘

- **B・F は認証・認可ではなくネットワーク規則で止まっている**
    - 決め手はエラーコード。ストレージは層ごとに 403 のコードが違う
        - ファイアウォールで拒否: `AuthorizationFailure` / "This request is not authorized to perform this operation."
        - RBAC のロール不足: `AuthorizationPermissionMismatch` / "... **using this permission**."
        - キーや SAS の署名不正: `AuthenticationFailed`
    - B は `AuthorizationFailure` なので、マネージド ID に Queue のロールがあるかどうかを確認する前に、ファイアウォールで弾かれている。名前は "Authorization" でも、ネットワーク規則のエラーである点が紛らわしい
    - F の Azure Monitor は VNet の外(Microsoft のバックボーン)からパブリックエンドポイントに来るので、規則なしのファイアウォールで弾かれる。どう許可するかは問題7で扱う
    - 参考: [Troubleshoot 403 errors in Azure Blob Storage](https://learn.microsoft.com/en-us/troubleshoot/azure/azure-storage/blobs/authentication/storage-troubleshoot-403-errors)
- **C・D は「どこで止まったか」と「なぜそうなったか」を分けて書く**
    - 経路がパブリックになったこと自体はエラーではない。パブリックに来た通信が、**ネットワーク規則で拒否**されている
    - パブリックになった根本原因は **名前解決**(`nslookup` でパブリック IP が返っている)。経路は名前解決の結果で決まるだけ
    - 4層は「上の層で間違えると、下の層で止まる」関係になる。表には「止まった層」と「根本原因の層」の両方を書くと、直す場所(C・D なら DNS)を間違えない
- **E は正解**。一覧が見えて中身が見えないのは、操作によって通るプレーンが違うから(詳しくは問題6)
