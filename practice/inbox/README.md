# inbox（未登録のお題）

階層の正本（ルートの engineer-learn の `learning/curriculum.yaml`）にまだ登録していない、新しいお題の仮置き場。`inbox/{slug}.md` に、ほかのお題と同じ形（[practice/AGENTS.md](../AGENTS.md)）で書く。

- design だけを開いていてもお題を書き始められるようにするための場所。`just lint` は未登録の警告を出す。一覧（[practice/README.md](../README.md)）には載らない。
- slug は design 全体で一意にする（`workspace/{slug}/` と同じ名前になる）。
- 登録はルート（engineer-learn）で行う: 正本の分野・単元にトピックを足して（`materials: [practice]`・`scale`・`summary` など）`just sync` → このフォルダから `practice/{分野}/{単元}/{slug}.md` へ `git mv` → design で `just index`。
