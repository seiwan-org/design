# inbox（未登録の読み物）

階層の正本（ルートの engineer-learn の `learning/curriculum.yaml`）にまだ登録していない、新しい読み物の仮置き場。`inbox/{slug}/` に、ほかの題材と同じ形（[reading/AGENTS.md](../AGENTS.md)）で書く。

- design だけを開いていても読み物を書き始められる（お題からの昇格を含む）ようにするための場所。`just lint` は未登録の警告を出す。一覧（[reading/README.md](../README.md)）には載らない。
- お題から昇格した読み物は、お題と同じ slug にする。お題が正本に登録済みなら、登録はその行の `materials` に `reading` を足すだけ。
- 登録はルート（engineer-learn）で行う: 正本を直して `just sync` → このフォルダから `reading/{分野}/{単元}/{slug}/` へ `git mv` → design で `just index`。
