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
    - no AGENTS.md / CLAUDE.md below reading/, practice/ or answers/ (not even in the {scale}/ folders)
    - top folders are only reading / practice / answers / workspace / temp / tools (+ dot folders)
    - workspace/ is not tracked by git (`git ls-files workspace` is empty)
    - reading/, practice/ and answers/ hold only README.md / AGENTS.md / CLAUDE.md and the {scale}/ folders
      ({scale} is one of SCALES; a missing {scale}/ folder is fine)
    - reading/{scale}/{slug}/: kebab-case name; holds README.md, NN-{name}.md (at least one), {axis}.md,
      QA.md, decisions/NN-{name}.md, img/ and deliverables/ only;
      README.md frontmatter authors / created / updated; listed in reading/README.md as {scale}/{slug}/README.md
    - practice/{scale}/{slug}.md: kebab-case name; frontmatter authors / created / updated (focus optional);
      no learner answer section; listed in practice/README.md as {scale}/{slug}.md; never links into answers/
    - answers/{scale}/{slug}/{YYYY-MM-DD}-{name}.md: {scale}/{slug} matches practice/{scale}/{slug}.md;
      frontmatter authors / created / updated; listed in answers/README.md as {scale}/{slug}/{file};
      the folder may also hold img/
    - img/ (reading/{scale}/{slug}/img/, answers/{scale}/{slug}/img/): only {kebab}.{webp,jpg,jpeg,png} images,
      and batch specs *.yaml; no imagegen sidecar *.json and no *.preview.* (both gitignored);
      warns when an image is not linked from any Markdown file in the topic folder
    - a slug is unique across scales (practice and reading each);
      reading/{scale}/{slug}/ with the same slug as a practice topic is in the same scale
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

ROOT = Path(__file__).resolve().parent.parent
CLAUDE_BODY = "@./AGENTS.md"
RULE_FILES = ("AGENTS.md", "CLAUDE.md")
INDEX_FILES = ("README.md",) + RULE_FILES
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
NUMBERED = re.compile(r"^\d{2}-[a-z0-9]+(-[a-z0-9]+)*\.md$")
IMAGE_EXTS = (".webp", ".jpg", ".jpeg", ".png")
DATED = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9]+(-[a-z0-9]+)*\.md$")
SCALES = ("system", "code")  # 規模。足すときはここだけ直す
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
        self.slugs = {"reading": {}, "practice": {}}  # slug -> [scale, ...]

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

    def scale_dirs(self, top):
        """Check the direct children of top and return [(scale, folder)] for the {scale}/ folders."""
        folder = self.root / top
        allowed = "・".join(f"{s}/" for s in SCALES)
        found = []
        for path in self.children(folder):
            if path.is_file() and path.name in INDEX_FILES:
                continue
            if path.is_dir() and path.name in SCALES:
                found.append((path.name, path))
                continue
            self.err(path, 0, f"{top}/ 直下には README.md・AGENTS.md・CLAUDE.md と {allowed} だけを置く")
        return found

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

    def index_text(self, folder):
        index = folder / "README.md"
        if not index.exists():
            self.err(folder, 0, "必須ファイル README.md が無い")
            return index, ""
        return index, index.read_text(encoding="utf-8")

    def check_reading(self):
        reading = self.root / "reading"
        index, index_text = self.index_text(reading)
        for scale, folder in self.scale_dirs("reading"):
            for topic in self.children(folder):
                if topic.is_file():
                    self.err(topic, 0, f"reading/{scale}/ には題材フォルダだけを置く")
                    continue
                self.slugs["reading"].setdefault(topic.name, []).append(scale)
                self.check_reading_topic(scale, topic, index, index_text)

    def check_reading_topic(self, scale, topic, index, index_text):
        if not KEBAB.match(topic.name):
            self.err(topic, 0, "題材フォルダ名は英小文字のケバブケースにする")
        if f"]({scale}/{topic.name}/README.md)" not in index_text:
            self.err(index, 0, f"{scale}/{topic.name} が一覧に無い")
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

    def check_practice(self):
        practice = self.root / "practice"
        index, index_text = self.index_text(practice)
        for scale, folder in self.scale_dirs("practice"):
            for path in self.children(folder):
                if path.name in RULE_FILES:
                    continue  # check_rule_files が報告する
                if not (path.is_file() and path.suffix == ".md"):
                    self.err(path, 0, f"practice/{scale}/ には {{slug}}.md のお題だけを置く")
                    continue
                self.slugs["practice"].setdefault(path.stem, []).append(scale)
                if not KEBAB.match(path.stem):
                    self.err(path, 0, "お題のファイル名は英小文字のケバブケースにする")
                if f"]({scale}/{path.name})" not in index_text:
                    self.err(index, 0, f"{scale}/{path.name} が一覧に無い")
                if (data := self.frontmatter(path)) is not None:
                    self.check_keys(path, data, AUTHOR_KEYS)
                    if "focus" in data and not (isinstance(data["focus"], str) and data["focus"].strip()):
                        self.err(path, 1, "frontmatter の focus は掘る部品の名前（文字列）にする")
                if m := ANSWER_HEADINGS.search(path.read_text(encoding="utf-8")):
                    self.err(path, 0, f"お題に回答欄を置かない（workspace/ に書く）: {m.group(0).strip()}")

    def check_answers(self):
        answers = self.root / "answers"
        index, index_text = self.index_text(answers)
        for scale, folder in self.scale_dirs("answers"):
            for topic in self.children(folder):
                if topic.is_file():
                    self.err(topic, 0, f"answers/{scale}/ にはお題ごとのフォルダだけを置く")
                    continue
                if not (self.root / "practice" / scale / f"{topic.name}.md").exists():
                    self.err(topic, 0, f"規模・フォルダ名は practice/{{scale}}/{{slug}}.md と同じにする（practice/{scale}/{topic.name}.md が無い）")
                for path in self.children(topic):
                    if path.is_dir() and path.name == "img":
                        self.check_img(path)
                        continue
                    if not (path.is_file() and DATED.match(path.name)):
                        self.err(path, 0, "answers/{scale}/{slug}/ に置けるのは YYYY-MM-DD-{名前}.md と img/ だけ")
                        continue
                    if f"]({scale}/{topic.name}/{path.name})" not in index_text:
                        self.err(index, 0, f"{scale}/{topic.name}/{path.name} が一覧に無い")
                    if (data := self.frontmatter(path)) is not None:
                        self.check_keys(path, data, AUTHOR_KEYS)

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

    def check_slugs(self):
        """slug は規模をまたいで一意（workspace/{slug}/ が平らなため）。読み物とお題で規模を揃える。"""
        for top, slugs in self.slugs.items():
            for slug, scales in sorted(slugs.items()):
                if len(scales) > 1:
                    self.err(self.root / top, 0, f"slug {slug} が {' と '.join(scales)} の両方にある。slug は規模をまたいで一意にする")
        for slug, scales in sorted(self.slugs["reading"].items()):
            topics = self.slugs["practice"].get(slug)
            if topics and set(scales) != set(topics):
                self.err(self.root / "reading" / scales[0] / slug, 0,
                         f"同じ slug のお題 practice/{topics[0]}/{slug}.md と規模を揃える")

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
        if (self.root / "reading").is_dir():
            self.check_reading()
        if (self.root / "practice").is_dir():
            self.check_practice()
        if (self.root / "answers").is_dir():
            self.check_answers()
        self.check_slugs()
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
