# 構成ルールの検査（tools/lint_repo.py。一覧が curriculum.yaml とずれていないかも見る）
lint:
    uv run tools/lint_repo.py

# curriculum.yaml（ルートの learning/curriculum.yaml の生成コピー）と answers/ から reading・practice・answers の README の一覧を生成する
index:
    uv run tools/build_index.py

# Markdown 中の Mermaid を PNG にして文法エラーと形の崩れを検査する（.claude/skills/diagram/SKILL.md）
mermaid *args:
    uv run .claude/skills/diagram/scripts/check_mermaid.py {{args}}
