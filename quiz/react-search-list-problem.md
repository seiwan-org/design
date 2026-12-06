---
type: Quiz
status: answered
---

# 問題:検索付き商品一覧のパフォーマンスと正しさ(React 中級)

## 条件

### 背景

ECサイトの管理画面で、商品一覧(約 5,000 件)に**検索ボックス**・**カテゴリ絞り込み**・**お気に入りトグル**を持つ画面を React で作っている。
実装したところ、次の不具合・不満が出ている。

- 検索ボックスへの入力のたびに、一覧全体が再レンダリングされ**入力がカクつく**
- 素早く入力すると、**古いリクエストの結果が後から返ってきて**画面が古い検索結果に戻ることがある
- お気に入りを1件トグルしただけで、**全行の `ProductRow` が再レンダリング**される
- 一覧から詳細へ遷移して戻ると、検索条件がリセットされてしまう

### 現状のコード(抜粋)

```tsx
function ProductPage() {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");
  const [products, setProducts] = useState<Product[]>([]);
  const [favorites, setFavorites] = useState<number[]>([]);

  useEffect(() => {
    fetch(`/api/products?q=${query}&category=${category}`)
      .then((res) => res.json())
      .then((data) => setProducts(data));
  }, [query, category]);

  const filtered = products.filter((p) => p.name.includes(query));

  const toggleFavorite = (id: number) => {
    setFavorites(
      favorites.includes(id)
        ? favorites.filter((f) => f !== id)
        : [...favorites, id]
    );
  };

  return (
    <>
      <input value={query} onChange={(e) => setQuery(e.target.value)} />
      <CategorySelect value={category} onChange={setCategory} />
      {filtered.map((p) => (
        <ProductRow
          key={p.id}
          product={p}
          isFavorite={favorites.includes(p.id)}
          onToggle={() => toggleFavorite(p.id)}
        />
      ))}
    </>
  );
}

const ProductRow = React.memo(function ProductRow({ product, isFavorite, onToggle }: Props) {
  return (
    <div>
      {product.name}
      <button onClick={onToggle}>{isFavorite ? "★" : "☆"}</button>
    </div>
  );
});
```

## 問い

### 設問

1. このコードに含まれる問題点(競合状態、不要な state、`React.memo` が効かない理由など)を、原因とともにすべて挙げよ
2. 「古いリクエストの結果で上書きされる」問題を、`useEffect` のクリーンアップ(`AbortController` や無視フラグ)で直せ。さらに、ライブラリ(TanStack Query 等)を使うと何が楽になるかも述べよ
3. 入力のカクつきを解消する方法を、`useDeferredValue` / `useTransition` / デバウンスの3つで比較し、どれをどんな場面で選ぶか述べよ
4. `toggleFavorite` で全行が再レンダリングされないよう修正せよ。`useCallback`・関数型の state 更新・`Set` の利用がそれぞれ何に効くかを説明すること
5. 5,000 件を全件描画するのが重い場合の対策(仮想化、ページネーション等)と、その選択基準を述べよ
6. 「検索条件を詳細画面から戻っても保持する」ために、state をどこに持たせるべきか(URL の検索パラメータ、グローバルストア、ローカル state)を、トレードオフとともに述べよ

### ヒント

- `useEffect` 内の非同期処理は、**クリーンアップ関数**で何ができるか
- `query` から導出できる値を、state や effect で持つ必要があるか
- `React.memo` は props の**参照の同一性**で比較する。毎回新しく生成されるものは何か
- `setState(prev => ...)` は、どんな Stale closure を防ぐか
- 「入力の即時反映」と「重い結果の反映」は、優先度を分けられないか
## 学習者の答え

**回答:検索付き商品一覧のパフォーマンスと正しさ(React 中級)**

- 問題: `question\front\react-search-list-problem.md`

※ 設問1のみ。設問2〜6は未回答。

---

**Part A. 私の回答(概要)**

### 設問1

- `filtered` は依存配列がなく、毎レンダリングで再計算される
  - `products` と `query` から機械的に決まるので、メモ化できる
  - そもそも state にせず、必要な箇所で直接計算すれば十分
- `React.memo` が効かないのは、`toggleFavorite` が毎回別の参照として生成されるから
- `favorites` を ID で持っているので、API で新しい配列が返ると、お気に入りが指すアイテムが変わる

#### 採点メモ(45 / 100点)

- ○ `React.memo` は参照比較であること、導出値を state にしない考え方
- △ `filtered` は state ではなく普通の `const`。二重フィルタ(サーバーとクライアントの両方で絞り込み)には触れられていない
- △ 参照が変わる原因は `toggleFavorite` だけではない。`onToggle={() => toggleFavorite(p.id)}` のインライン arrow が行ごとに毎回新規生成されることが直接の原因
- × ID で持つのは正しい設計(ID は再取得しても安定)。問題点ではない
- 抜け: 競合状態、Stale closure、`includes` の O(n)、エンコード/エラー処理、デバウンスなし、state の置き場所、全件描画

---

**Part B. 模範解答(設問1)**

### 問題点と原因

| # | 問題 | 原因 |
|---|---|---|
| 1 | 古いレスポンスで上書きされる(競合状態) | `useEffect` にクリーンアップがない。リクエストの完了順は送信順と一致せず、遅れて返った古い結果が `setProducts` で新しい結果を上書きする |
| 2 | 二重フィルタ | サーバーに `q=${query}` を渡しているのに、クライアントでも `p.name.includes(query)` で絞っている。処理が重複し、一致判定のルール(大文字小文字、部分一致の仕様)が食い違うと結果がずれる |
| 3 | `filtered` を毎回計算 | レンダリングのたびに 5,000 件を走査する。`products` と `query` から決まる導出値なので、不要な計算であり、必要なら `useMemo`。#2 を解消すれば不要 |
| 4 | `React.memo` が効かない | `onToggle={() => toggleFavorite(p.id)}` が行ごとに毎回新しい関数になり、props の参照が変わる。`toggleFavorite` 自体も毎回再生成される |
| 5 | Stale closure | `toggleFavorite` が、レンダー時点の `favorites` を直接参照している。連続クリックや非同期処理で更新が失われる |
| 6 | お気に入り判定が遅い | `favorites.includes(p.id)` は O(n)。全行で呼ぶと O(行数 × お気に入り数) |
| 7 | リクエストの作り方 | `query` を `encodeURIComponent` していない。`res.ok` の確認やエラー処理がない。キー入力のたびにリクエストを送っている(デバウンスなし) |
| 8 | 検索条件が戻るとリセット | `query` / `category` がローカル state なので、アンマウントで消える |
| 9 | 全件描画 | 5,000 行を DOM に出している |

補足:

- `favorites` を **ID の集合で持つのは正しい**。ID は再取得しても変わらないので、一覧が入れ替わってもお気に入りは保たれる。アイテム本体を持つ方が、再取得で古いオブジェクトが残る問題を起こす
- #2 は設計判断が必要。商品が 5,000 件でクライアントに全部あるなら、クライアント絞り込みだけにしてサーバー検索を外す。件数が多い、または権限や集計が絡むなら、サーバー絞り込みだけにしてクライアント側のフィルタを消す
