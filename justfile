# 構成ルールの検査（tools/lint_repo.py）
lint:
    uv run tools/lint_repo.py

# Markdown 中の Mermaid を PNG にして文法エラーと形の崩れを検査する（.claude/skills/diagram/SKILL.md）
mermaid *args:
    uv run .claude/skills/diagram/scripts/check_mermaid.py {{args}}
