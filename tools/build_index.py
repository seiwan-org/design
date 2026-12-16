#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Generate the lists in reading/README.md, practice/README.md and answers/README.md.

Usage:
    uv run tools/build_index.py          # rewrite the generated sections
    uv run tools/build_index.py --check  # only report README files that are out of date

`curriculum.yaml` (repository root) is a generated copy of the root `learning/curriculum.yaml`
of engineer-learn (rule: AGENTS.md). Never edit it by hand; fix the SSOT and run `just sync` there.

    repo: design
    domains:
      - slug: data
        title: データの持ち方と読み書き
        units:
          - slug: consistency
            title: 同時実行と整合性
            topics:
              - slug: live-ticket-sales
                title: ライブチケット販売サービス
                summary: ...
                materials: [reading, practice]   # reading/{分野}/{単元}/{slug}/ と practice/{分野}/{単元}/{slug}.md
                scale: system                    # system か code
                focus: Azure Service Bus         # optional（掘る部品）
                variants: [aws]                  # optional（読み物の派生 {軸}.md）
                requires: [concepts/...]         # optional

Generated sections (between `<!-- topics:start -->` and `<!-- topics:end -->`):
    reading/README.md   -> 分野・単元ごとの読み物の表（curriculum.yaml の materials に reading があるトピック）
    practice/README.md  -> 分野・単元ごとのお題の表（materials に practice があるトピック）
    answers/README.md   -> answers/{分野}/{単元}/{slug}/*.md を走査した回答の表
The order is the order written in curriculum.yaml (= the recommended learning order).
The answer label is the answer's frontmatter `summary`; without it, the label already in
answers/README.md for the same link is kept, else the {名前} part of the file name.
tools/lint_repo.py imports this module to check that the READMEs and curriculum.yaml agree.
"""

import argparse
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CURRICULUM_FILE = "curriculum.yaml"
INBOX = "inbox"
START = "<!-- topics:start -->"
END = "<!-- topics:end -->"
NOTE = "<!-- 一覧は curriculum.yaml（生成コピー）と answers/ のフォルダから `just index` で生成する。手で編集しない -->"
DATED = re.compile(r"^(\d{4}-\d{2}-\d{2})-([a-z0-9]+(?:-[a-z0-9]+)*)\.md$")
ROW_LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")


def load_curriculum(root=ROOT):
    """Return the list of domains. Raises ValueError when the file is malformed."""
    data = yaml.safe_load((root / CURRICULUM_FILE).read_text(encoding="utf-8"))
    domains = data.get("domains") if isinstance(data, dict) else None
    if not isinstance(domains, list):
        raise ValueError("`domains:` のリストが無い")
    for d in domains:
        if not isinstance(d, dict) or not d.get("slug") or not isinstance(d.get("units"), list):
            raise ValueError("分野には slug と units が要る")
        for u in d["units"]:
            if not isinstance(u, dict) or not u.get("slug") or not isinstance(u.get("topics"), list):
                raise ValueError(f"{d['slug']} の単元には slug と topics が要る")
            for t in u["topics"]:
                if not isinstance(t, dict) or not t.get("slug") or not t.get("summary"):
                    raise ValueError(f"{d['slug']}/{u['slug']} のトピックには slug と summary が要る")
                if not isinstance(t.get("materials"), list):
                    raise ValueError(f"{d['slug']}/{u['slug']}/{t['slug']} に materials が無い")
    return domains


def iter_topics(domains):
    """Yield (domain, unit, topic) in curriculum order."""
    for d in domains:
        for u in d["units"]:
            for t in u["topics"]:
                yield d, u, t


def rel(d, u, t):
    return f"{d['slug']}/{u['slug']}/{t['slug']}"


def frontmatter(path):
    match = re.match(r"^---\r?\n(.*?)\r?\n---", path.read_text(encoding="utf-8"), re.DOTALL)
    if not match:
        return {}
    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def render_material(domains, material, header, row, level=2):
    """分野（##）・単元（###）ごとの表。material を持つトピックが無い単元・分野は出さない。"""
    blocks = []
    for d in domains:
        units = [(u, [t for t in u["topics"] if material in t["materials"]]) for u in d["units"]]
        units = [(u, ts) for u, ts in units if ts]
        if not units:
            continue
        blocks.append(f"{'#' * level} {d.get('title', d['slug'])}（`{d['slug']}`）")
        for u, ts in units:
            lines = [f"{'#' * (level + 1)} {u.get('title', u['slug'])}（`{d['slug']}/{u['slug']}`）", "", *header]
            lines += [row(d, u, t) for t in ts]
            blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def render_reading(domains):
    return render_material(
        domains, "reading",
        ["| 題材 | 一言 | 規模 | 派生 |", "| --- | --- | --- | --- |"],
        lambda d, u, t: (
            f"| [{cell(t.get('title', t['slug']))}]({rel(d, u, t)}/README.md) | {cell(t['summary'])} "
            f"| {t.get('scale', '—')} | {'・'.join(t.get('variants', [])) or '—'} |"
        ),
    )


def render_practice(domains):
    return render_material(
        domains, "practice",
        ["| お題 | 一言 | 規模 | 掘る部品 |", "| --- | --- | --- | --- |"],
        lambda d, u, t: (
            f"| [{cell(t.get('title', t['slug']))}]({rel(d, u, t)}.md) | {cell(t['summary'])} "
            f"| {t.get('scale', '—')} | {cell(t.get('focus', '—'))} |"
        ),
        level=3,  # practice/README.md は「## お題」の下に置く
    )


def existing_labels(readme_text):
    """Labels of the answer links already in answers/README.md: {link target: label}."""
    labels = {}
    for line in readme_text.splitlines():
        if not line.startswith("|"):
            continue
        for label, target in ROW_LINK.findall(line):
            if not target.startswith("../"):
                labels[target] = label
    return labels


def answer_files(root, d, u, t):
    folder = root / "answers" / rel(d, u, t)
    if not folder.is_dir():
        return []
    return [p for p in sorted(folder.iterdir()) if p.is_file() and DATED.match(p.name)]


def render_answers(domains, root=ROOT, readme_text=""):
    labels = existing_labels(readme_text)
    lines = ["| お題 | 回答 | 書いた人 |", "| --- | --- | --- |"]
    for d, u, t in iter_topics(domains):
        if "practice" not in t["materials"]:
            continue  # お題の無い回答は lint_repo.py がエラーにする
        for path in answer_files(root, d, u, t):
            target = f"{rel(d, u, t)}/{path.name}"
            fm = frontmatter(path)
            label = fm.get("summary") or labels.get(target) or DATED.match(path.name).group(2)
            authors = fm.get("authors") or []
            who = "・".join(str(a) for a in authors) if isinstance(authors, list) else str(authors)
            lines.append(
                f"| [{cell(t.get('title', t['slug']))}](../practice/{rel(d, u, t)}.md) "
                f"| [{cell(label)}]({target}) | {cell(who) or '—'} |"
            )
    if len(lines) == 2:
        return "まだ無い。"
    return "\n".join(lines)


def apply(readme_text, body):
    """Return README text with the marker section regenerated, or None if markers are missing."""
    start, end = readme_text.find(START), readme_text.find(END)
    if start < 0 or end < start:
        return None
    return readme_text[: start + len(START)] + "\n" + body + "\n" + readme_text[end:]


def targets(domains, root=ROOT):
    """Yield (readme path, render function taking the current README text)."""
    yield root / "reading" / "README.md", lambda text: render_reading(domains)
    yield root / "practice" / "README.md", lambda text: render_practice(domains)
    yield root / "answers" / "README.md", lambda text: render_answers(domains, root, text)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="書き換えずに、ずれている README を報告する")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    try:
        domains = load_curriculum()
    except (OSError, ValueError, yaml.YAMLError) as e:
        print(f"error: {CURRICULUM_FILE}: {e}（ルートの engineer-learn で `just sync`）")
        return 1

    failed = False
    for readme, render in targets(domains):
        relpath = readme.relative_to(ROOT).as_posix()
        if not readme.exists():
            print(f"error: {relpath}: 無い")
            failed = True
            continue
        text = readme.read_text(encoding="utf-8")
        new = apply(text, render(text))
        if new is None:
            print(f"error: {relpath}: マーカー {START} / {END} が無い")
            failed = True
        elif new != text:
            if args.check:
                print(f"error: {relpath}: curriculum.yaml・answers/ とずれている（`just index` で再生成する）")
                failed = True
            else:
                readme.write_text(new, encoding="utf-8")
                print(f"updated: {relpath}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
