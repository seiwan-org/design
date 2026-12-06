# システム設計の学習

動くまとまりを、解く・読む・組み立てる・部品を掘る、の4つで学ぶ。書式の正本は `core/applied-quiz`。エージェント向けの入口は [AGENTS.md](AGENTS.md)。

| フォルダ | やること |
| --- | --- |
| [quiz/](quiz/) | 解く |
| [walkthroughs/](walkthroughs/) | 完成した設計を読んで質問する |
| [builds/](builds/) | 対話で組み立てる |
| [spotlights/](spotlights/) | 1つの部品を、動く状況の問題で掘る |

用語だけの解説は [docs/](docs/) にある。発表資料は [builds/deliverables/](builds/deliverables/) と [walkthroughs/deliverables/](walkthroughs/deliverables/) にある。

## メモ

- コードレベルのアーキテクチャについても踏み込む。

## 次の題材

1. **ライブオークション**（`live-auction`）。終了30秒前の入札で時計を延長し、同時に入った入札の勝者は1人だけにする。落札後の決済が失敗したら次点に回す。
2. **抽選販売**（`fair-lottery`）。先着順にしない限定商品。締め切り後に当選を決め、あとから結果を差し替えていないと示せるようにする。
3. **使用量の請求締め**（`usage-billing`）。イベントは遅れ、重複し、あとから訂正される。一度発行した請求書の金額は動かさない。
4. **Webhook配送**（`webhook-delivery`）。届ける義務と、相手のサーバーを守る流量制御。
