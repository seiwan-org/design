#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Lint the layout rules of this repository (reading/, practice/ and answers/).

Usage:
    uv run tools/lint_repo.py [--strict]

The rules are copied from AGENTS.md, reading/AGENTS.md, practice/AGENTS.md and answers/AGENTS.md.
Those files are the source of truth: when a rule changes there, change this script too.

Checks:
    - root / reading / practice / answers have AGENTS.md and CLAUDE.md; CLAUDE.md is only `@./AGENTS.md`
    - the first line of the root AGENTS.md links README.md
    - no AGENTS.md / CLAUDE.md below reading/, practice/ or answers/
    - top folders are only reading / practice / answers / workspace / temp / tools (+ dot folders)
    - workspace/ is not tracked by git (`git ls-files workspace` is empty)
    - curriculum.yaml (generated copy of the root learning/curriculum.yaml of engineer-learn) is readable;
      reading/ and practice/ follow it as {分野}/{単元}/{slug}: a topic with `reading` in `materials` has
      reading/{分野}/{単元}/{slug}/, one with `practice` has practice/{分野}/{単元}/{slug}.md, and nothing else
      is placed there (unregistered folders and files are errors; put them in inbox/)
    - reading/ and practice/ hold only README.md / AGENTS.md / CLAUDE.md, inbox/ and the 分野 folders;
      分野 folders hold only 単元 folders
    - reading/{分野}/{単元}/{slug}/ and reading/inbox/{slug}/: kebab-case name; holds README.md,
      NN-{name}.md (at least one), {axis}.md, QA.md, decisions/NN-{name}.md, img/ and deliverables/ only;
      README.md frontmatter authors / created / updated
    - practice/{分野}/{単元}/{slug}.md and practice/inbox/{slug}.md: kebab-case name; frontmatter
      authors / created / updated (focus optional; warns when it differs from curriculum.yaml);
      no learner answer section; never links into answers/
    - warn: reading/inbox/{slug}/ and practice/inbox/{slug}.md (not yet registered in the root SSOT);
      an inbox slug must not clash with a registered one (a reading/inbox/ slug may equal a registered
      practice-only topic: that is a promotion waiting for registration)
    - answers/{分野}/{単元}/{slug}/{YYYY-MM-DD}-{name}.md: practice/{分野}/{単元}/{slug}.md exists;
      frontmatter authors / created / updated (summary optional); the folder may also hold img/
    - the generated lists in reading/README.md, practice/README.md and answers/README.md are up to date
      (tools/build_index.py)
    - img/ (in reading and answers topic folders): only {kebab}.{webp,jpg,jpeg,png} images,
      and batch specs *.yaml; no imagegen sidecar *.json and no *.preview.* (both gitignored);
      warns when an image is not linked from any Markdown file in the topic folder
    - relative Markdown links resolve (root *.md, reading/, practice/, answers/) and never point into workspace/ or deliverables/

`workspace/`, `temp/` and `.claude/` are not checked.
Problems are printed as `path:line: message`.
Exit code 1 if any error. `--strict` also fails on warnings.
"""

import argparse
import datetime as dt
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

import yaml

import build_index

ROOT = Path(__file__).resolve().parent.parent
CLAUDE_BODY = "@./AGENTS.md"
RULE_FILES = ("AGENTS.md", "CLAUDE.md")
INDEX_FILES = ("README.md",) + RULE_FILES
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
NUMBERED = re.compile(r"^\d{2}-[a-z0-9]+(-[a-z0-9]+)*\.md$")
IMAGE_EXTS = (".webp", ".jpg", ".jpeg", ".png")
DATED = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9]+(-[a-z0-9]+)*\.md$")
UNREGISTERED = "curriculum.yaml に無い。新しいものは {top}/inbox/ に置き、ルートの learning/curriculum.yaml に登録してから移す"
TOP_DIRS = {"reading", "practice", "answers", "workspace", "temp", "tools"}
AUTHOR_KEYS = ("authors", "created", "updated")
ANSWER_HEADINGS = re.compile(r"^#{1,6} *(学習者の答え|回答欄|AI フィードバック)", re.M)
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
INLINE_CODE_RE = re.compile(r"`[^`]*`")
FENCE_RE = re.compile(r"^\s*(```|~~~)")


class Linter:
    def __init__(self, root):
        self.root = root
        self.errors, self.warnings = [], []
        self.inbox = {"reading": {}, "practice": {}}  # slug -> path

    def _fmt(self, path, line, msg):
        rel = path.relative_to(self.root).as_posix() if path != self.root else "."
        return f"{rel}:{line}: {msg}" if line else f"{rel}: {msg}"

    def err(self, path, line, msg):
        self.errors.append(self._fmt(path, line, msg))

    def warn(self, path, line, msg):
        self.warnings.append(self._fmt(path, line, msg))

    # --- helpers -----------------------------------------------------------

    def frontmatter(self, path):
        """Return the frontmatter dict, or None after reporting an error."""
        text = path.read_text(encoding="utf-8")
        match = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.DOTALL)
        if not match:
            self.err(path, 1, "frontmatter が無い")
            return None
        try:
            data = yaml.safe_load(match.group(1))
        except yaml.YAMLError as e:
            self.err(path, 1, f"frontmatter が YAML として読めない: {e}")
            return None
        if not isinstance(data, dict):
            self.err(path, 1, "frontmatter が key: value の形になっていない")
            return None
        return data

    def check_keys(self, path, data, keys):
        for key in keys:
            if key not in data:
                self.err(path, 1, f"frontmatter に {key} が無い")
        if "authors" in data and not (isinstance(data["authors"], list) and data["authors"]):
            self.err(path, 1, "frontmatter の authors は1人以上の配列にする")
        for key in ("created", "updated"):
            if key in data and not isinstance(data[key], dt.date):
                self.err(path, 1, f"frontmatter の {key} は YYYY-MM-DD にする")

    @staticmethod
    def children(folder):
        return [p for p in sorted(folder.iterdir()) if not p.name.startswith(".")]

    # --- checks ------------------------------------------------------------

    def check_rule_files(self):
        if not (self.root / "README.md").exists():
            self.err(self.root, 0, "必須ファイル README.md が無い")
        for folder in (self.root, self.root / "reading", self.root / "practice", self.root / "answers"):
            for name in RULE_FILES:
                if not (folder / name).exists():
                    self.err(folder, 0, f"必須ファイル {name} が無い")
            claude = folder / "CLAUDE.md"
            if claude.exists() and claude.read_text(encoding="utf-8").strip() != CLAUDE_BODY:
                self.err(claude, 1, f"CLAUDE.md の中身は `{CLAUDE_BODY}` の1行だけにする")
        agents = self.root / "AGENTS.md"
        if agents.exists():
            lines = [l for l in agents.read_text(encoding="utf-8").splitlines() if l.strip()]
            if not lines or "](README.md)" not in lines[0]:
                self.err(agents, 1, "AGENTS.md の冒頭の行で README.md を指す（共通ベースライン 1）")
        for name in RULE_FILES:
            for top in ("reading", "practice", "answers"):
                for path in sorted((self.root / top).glob(f"*/**/{name}")):
                    self.err(path, 0, f"{name} はルート・reading/・practice/・answers/ にだけ置く")

    def check_top(self):
        for path in self.children(self.root):
            if path.is_dir() and path.name not in TOP_DIRS:
                self.err(path, 0, f"トップフォルダは {' / '.join(sorted(TOP_DIRS))} だけ（共通ベースライン 2）")

    def check_workspace_untracked(self):
        try:
            out = subprocess.run(
                ["git", "ls-files", "workspace"],
                cwd=self.root, capture_output=True, text=True, check=True,
            ).stdout
        except (OSError, subprocess.CalledProcessError) as e:
            self.warn(self.root, 0, f"git ls-files を実行できなかった: {e}")
            return
        for line in out.splitlines()[:5]:
            self.err(self.root / line, 0, "workspace/ は Git 外の作業場。追跡しない（git rm --cached）")

    def load_curriculum(self):
        try:
            return build_index.load_curriculum(self.root)
        except (OSError, ValueError, yaml.YAMLError) as e:
            self.err(self.root / build_index.CURRICULUM_FILE, 0,
                     f"生成コピーが読めない（ルートの engineer-learn で `just sync`）: {e}")
            return None

    def check_tree(self, top, domains, check_topic):
        """{top}/{分野}/{単元}/{slug} を curriculum.yaml と突き合わせる。top は reading か practice。"""
        folder = self.root / top
        expected = {}  # 分野 slug -> {単元 slug -> {topic slug: topic}}
        for d, u, t in build_index.iter_topics(domains):
            if top in t["materials"]:
                expected.setdefault(d["slug"], {}).setdefault(u["slug"], {})[t["slug"]] = t
        unregistered = UNREGISTERED.format(top=top)
        for path in self.children(folder):
            if path.is_file():
                if path.name not in INDEX_FILES:
                    self.err(path, 0, f"{top}/ 直下のファイルは README.md・AGENTS.md・CLAUDE.md だけ")
                continue
            if path.name == build_index.INBOX:
                self.check_inbox(top, path, check_topic)
            elif path.name not in expected:
                self.err(path, 0, unregistered)
            else:
                units = expected[path.name]
                for unit in self.children(path):
                    if unit.is_file() or unit.name not in units:
                        self.err(unit, 0, unregistered if unit.is_dir() else "分野のフォルダには単元のフォルダだけを置く")
                        continue
                    topics = units[unit.name]
                    for item in self.children(unit):
                        slug = item.stem if top == "practice" and item.is_file() else item.name
                        if slug not in topics or (top == "practice") != (item.is_file() and item.suffix == ".md"):
                            self.err(item, 0, unregistered)
                            continue
                        check_topic(item, topics[slug])
        for d_slug, units in expected.items():
            for u_slug, topics in units.items():
                for slug in topics:
                    path = folder / d_slug / u_slug / (f"{slug}.md" if top == "practice" else slug)
                    if not path.exists():
                        self.err(self.root / build_index.CURRICULUM_FILE, 0,
                                 f"{path.relative_to(self.root).as_posix()} が無い（curriculum.yaml の materials に {top} がある）")

    def check_inbox(self, top, inbox, check_topic):
        for path in self.children(inbox):
            if path.is_file() and path.name == "README.md":
                continue
            if top == "practice" and not (path.is_file() and path.suffix == ".md"):
                self.err(path, 0, "practice/inbox/ には README.md と {slug}.md のお題だけを置く")
                continue
            if top == "reading" and path.is_file():
                self.err(path, 0, "reading/inbox/ には README.md と題材フォルダだけを置く")
                continue
            self.inbox[top][path.stem if path.is_file() else path.name] = path
            self.warn(path, 0, "正本に未登録。ルートの learning/curriculum.yaml に登録して移す")
            check_topic(path, None)

    def check_reading_topic(self, topic, entry):
        if not KEBAB.match(topic.name):
            self.err(topic, 0, "題材フォルダ名は英小文字のケバブケースにする")
        bodies = 0
        for path in self.children(topic):
            if path.is_dir():
                if path.name == "deliverables":
                    continue
                if path.name == "img":
                    self.check_img(path)
                    continue
                if path.name == "decisions":
                    for note in self.children(path):
                        if not (note.is_file() and NUMBERED.match(note.name)):
                            self.err(note, 0, "decisions/ に置けるのは NN-{名前}.md だけ")
                    continue
                self.err(path, 0, "題材フォルダに置けるフォルダは decisions/・img/・deliverables/ だけ")
                continue
            if path.name in ("README.md", "QA.md"):
                continue
            if NUMBERED.match(path.name):
                bodies += 1
                continue
            if path.suffix == ".md" and KEBAB.match(path.stem):
                continue  # 派生（{軸}.md）
            self.err(path, 0, "題材フォルダに置けるのは README.md・NN-{名前}.md・{軸}.md・QA.md だけ")
        if bodies == 0:
            self.err(topic, 0, "本文 NN-{名前}.md（例: 01-design.md）が無い")
        readme = topic / "README.md"
        if not readme.exists():
            self.err(topic, 0, "必須ファイル README.md が無い")
        elif (data := self.frontmatter(readme)) is not None:
            self.check_keys(readme, data, AUTHOR_KEYS)

    def check_practice_topic(self, path, entry):
        if not KEBAB.match(path.stem):
            self.err(path, 0, "お題のファイル名は英小文字のケバブケースにする")
        if (data := self.frontmatter(path)) is not None:
            self.check_keys(path, data, AUTHOR_KEYS)
            if "focus" in data and not (isinstance(data["focus"], str) and data["focus"].strip()):
                self.err(path, 1, "frontmatter の focus は掘る部品の名前（文字列）にする")
            elif entry is not None and data.get("focus") != entry.get("focus"):
                self.warn(path, 1, f"frontmatter の focus（{data.get('focus')}）が curriculum.yaml（{entry.get('focus')}）と違う")
        if m := ANSWER_HEADINGS.search(path.read_text(encoding="utf-8")):
            self.err(path, 0, f"お題に回答欄を置かない（workspace/ に書く）: {m.group(0).strip()}")

    def check_answers(self, domains):
        answers = self.root / "answers"
        practice = {f"{d['slug']}/{u['slug']}/{t['slug']}" for d, u, t in build_index.iter_topics(domains)
                    if "practice" in t["materials"]}
        for path in self.children(answers):
            if path.is_file():
                if path.name not in INDEX_FILES:
                    self.err(path, 0, "answers/ 直下のファイルは README.md・AGENTS.md・CLAUDE.md だけ")
                continue
            for topic in sorted(p for p in path.glob("*/*") if not p.name.startswith(".")):
                rel = topic.relative_to(answers).as_posix()
                if topic.is_file() or rel not in practice:
                    self.err(topic, 0, f"answers/{{分野}}/{{単元}}/{{slug}}/ はお題 practice/{{分野}}/{{単元}}/{{slug}}.md と同じ位置にする（practice/{rel}.md が正本に無い）")
                    continue
                for item in self.children(topic):
                    if item.is_dir() and item.name == "img":
                        self.check_img(item)
                        continue
                    if not (item.is_file() and DATED.match(item.name)):
                        self.err(item, 0, "answers/{分野}/{単元}/{slug}/ に置けるのは YYYY-MM-DD-{名前}.md と img/ だけ")
                        continue
                    if (data := self.frontmatter(item)) is not None:
                        self.check_keys(item, data, AUTHOR_KEYS)
                        if "summary" in data and not (isinstance(data["summary"], str) and data["summary"].strip()):
                            self.err(item, 1, "frontmatter の summary は回答の一言（文字列）にする")
            for extra in sorted(p for p in path.glob("*") if p.is_file() and not p.name.startswith(".")):
                self.err(extra, 0, "分野のフォルダには単元のフォルダだけを置く")

    def check_generated(self, domains):
        for readme, render in build_index.targets(domains, self.root):
            if not readme.exists():
                self.err(readme, 0, "必須ファイル README.md が無い")
                continue
            text = readme.read_text(encoding="utf-8")
            new = build_index.apply(text, render(text))
            if new is None:
                self.err(readme, 0, f"マーカー {build_index.START} / {build_index.END} が無い")
            elif new != text:
                self.err(readme, 0, "一覧が curriculum.yaml・answers/ とずれている（`just index` で再生成する）")

    def check_img(self, img):
        """img/ には挿絵と batch の仕様だけ。参照されない画像は警告する。"""
        topic = img.parent
        linked = set()
        for md in topic.rglob("*.md"):
            for line in md.read_text(encoding="utf-8").splitlines():
                for target in LINK_RE.findall(INLINE_CODE_RE.sub("", line)):
                    linked.add((md.parent / unquote(target.split("#", 1)[0])).resolve())
        for path in self.children(img):
            if path.is_dir():
                self.err(path, 0, "img/ の中にフォルダを置かない")
                continue
            if ".preview." in path.name:
                self.err(path, 0, "縮小版 *.preview.* は確認用なのでコミットしない（.gitignore）")
                continue
            if path.suffix.lower() in IMAGE_EXTS:
                if not KEBAB.match(path.stem):
                    self.err(path, 0, "画像のファイル名は英小文字のケバブケースにする")
                if path.resolve() not in linked:
                    self.warn(path, 0, "どの Markdown からも参照されていない画像")
                continue
            if path.suffix == ".json":
                self.err(path, 0, "サイドカー .json は手元の絶対パスなどを含むのでコミットしない（.gitignore）")
                continue
            if path.suffix in (".yaml", ".yml"):
                continue  # imagegen batch の仕様
            self.err(path, 0, "img/ に置けるのは画像（.webp・.jpg・.png）と batch の仕様 .yaml だけ")

    def check_slugs(self, domains):
        """inbox の slug は登録済みのトピックと重ねない（workspace/{slug}/ が平らなため）。"""
        registered = {t["slug"]: t for _, _, t in build_index.iter_topics(domains)}
        for slug, path in sorted(self.inbox["practice"].items()):
            if slug in registered:
                self.err(path, 0, f"slug {slug} は正本に登録済み。slug は design 全体で一意にする")
        for slug, path in sorted(self.inbox["reading"].items()):
            t = registered.get(slug)
            if t is not None and "reading" in t["materials"]:
                self.err(path, 0, f"slug {slug} の読み物は正本に登録済み。slug は design 全体で一意にする")
            if t is None and slug in self.inbox["practice"]:
                continue  # 未登録のお題からの昇格

    def check_links(self):
        workspace = (self.root / "workspace").resolve()
        answers = (self.root / "answers").resolve()
        practice = (self.root / "practice").resolve()
        files = sorted(self.root.glob("*.md"))
        for top in ("reading", "practice", "answers"):
            files += sorted((self.root / top).rglob("*.md"))
        for path in files:
            in_fence = False
            for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if FENCE_RE.match(line):
                    in_fence = not in_fence
                    continue
                if in_fence:
                    continue
                for target in LINK_RE.findall(INLINE_CODE_RE.sub("", line)):
                    if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("#"):
                        continue
                    resolved = (path.parent / unquote(target.split("#", 1)[0])).resolve()
                    if resolved == workspace or workspace in resolved.parents:
                        self.err(path, no, f"workspace/ は Git 外なのでリンクしない: {target}")
                    elif "deliverables" in resolved.parts and "deliverables" not in path.resolve().parts:
                        self.err(path, no, f"deliverables/ は Git 外なのでリンクしない: {target}")
                    elif practice in path.resolve().parents and (resolved == answers or answers in resolved.parents):
                        self.err(path, no, f"practice/ から answers/ へリンクしない（ネタバレになる）: {target}")
                    elif not resolved.exists():
                        self.err(path, no, f"リンク切れ: {target}")

    def run(self):
        self.check_rule_files()
        self.check_top()
        self.check_workspace_untracked()
        domains = self.load_curriculum()
        if domains is not None:
            if (self.root / "reading").is_dir():
                self.check_tree("reading", domains, self.check_reading_topic)
            if (self.root / "practice").is_dir():
                self.check_tree("practice", domains, self.check_practice_topic)
            if (self.root / "answers").is_dir():
                self.check_answers(domains)
            self.check_slugs(domains)
            self.check_generated(domains)
        self.check_links()

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--strict", action="store_true", help="警告でも失敗扱いにする")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    linter = Linter(ROOT)
    linter.run()
    for line in linter.warnings:
        print(f"warn : {line}")
    for line in linter.errors:
        print(f"error: {line}")
    print(f"lint_repo: {len(linter.errors)} error(s), {len(linter.warnings)} warning(s)")
    return 1 if linter.errors or (args.strict and linter.warnings) else 0


if __name__ == "__main__":
    sys.exit(main())
