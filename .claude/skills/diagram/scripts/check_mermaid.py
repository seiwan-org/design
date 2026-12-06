#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///
"""Render every Mermaid block in Markdown files to PNG and flag the ones worth looking at.

Usage:
    uv run .claude/skills/diagram/scripts/check_mermaid.py PATH... [--out DIR] [--all] [--scale N]

PATH は Markdown ファイルかディレクトリ（中の *.md を再帰的に探す）。

- ブロックの中身のハッシュを名前にして DIR に PNG を残す。中身が同じブロックは描き直さない。
- 描く必要のあるブロックは1つの Markdown にまとめ、mermaid-cli を1回だけ起動して描く。
  失敗したときだけ1つずつ描き直し、どのブロックが壊れているかを特定する。
- 縦横比が極端（横長・縦長すぎ）・大きすぎる図に警告を付ける。
- 警告の付いた図（--all ならすべて）を1枚のコンタクトシートにまとめ、そのパスを出す。
  人やエージェントはそのシートだけ見ればよい。

終了コード: 0 = 文法エラーなし（警告はあってもよい）、1 = 文法エラーあり、2 = 実行できない。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

MERMAID_CLI = "@mermaid-js/mermaid-cli@11.4.2"
MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
FENCE = re.compile(r"^```mermaid[ \t]*\n(.*?)^```[ \t]*$", re.S | re.M)

# 警告のしきい値。mermaid-cli は図を幅 約800px に収めて描く（GitHub の本文幅とほぼ同じ）ので、
# 横長の図ほど全体が縮み、文字が小さくなる。縦横比はその縮み具合の目安になる。
MAX_ASPECT = 6.0  # 幅 / 高さ がこれを超えると「横長すぎ」（例: 784x130 未満）
MIN_ASPECT = 1 / 3.5  # これを下回ると「縦長すぎ」
MAX_WIDTH = 2400  # 幅の上限が効かない図（シーケンス図など）でこれを超えると大きすぎ


@dataclass
class Block:
    path: Path
    line: int
    index: int  # ファイル内で何番目か（1 始まり）
    source: str
    digest: str = ""
    status: str = ""  # cached / rendered / error
    error: str = ""
    size: tuple[int, int] = (0, 0)
    warnings: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return f"{self.path}:{self.line} (#{self.index})"


def find_markdown(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(p.rglob("*.md"))
        elif p.suffix == ".md" and p.exists():
            files.append(p)
        else:
            print(f"skip: {p}（Markdown ファイルでもディレクトリでもない）", file=sys.stderr)
    return files


def extract(files: list[Path], scale: float) -> list[Block]:
    blocks: list[Block] = []
    for f in files:
        text = f.read_text(encoding="utf-8")
        for i, m in enumerate(FENCE.finditer(text), 1):
            src = m.group(1)
            line = text.count("\n", 0, m.start()) + 1
            digest = hashlib.sha256(f"{MERMAID_CLI}|{scale}|{src}".encode()).hexdigest()[:16]
            blocks.append(Block(f, line, i, src, digest))
    return blocks


def mmdc_cmd(inp: Path, out: Path, scale: float) -> list[str]:
    exe = ["mmdc"] if shutil.which("mmdc") else ["pnpm", "dlx", MERMAID_CLI]
    return [*exe, "-i", str(inp), "-o", str(out), "-s", str(scale), "-e", "png", "-q"]


def run_mmdc(inp: Path, out: Path, scale: float) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    if "PUPPETEER_EXECUTABLE_PATH" not in env and Path(MAC_CHROME).exists():
        env["PUPPETEER_EXECUTABLE_PATH"] = MAC_CHROME
    return subprocess.run(mmdc_cmd(inp, out, scale), capture_output=True, text=True, env=env)


def render(todo: list[Block], out_dir: Path, scale: float) -> None:
    """todo をまとめて描き、out_dir/{digest}.png に置く。失敗したら1つずつ描き直す。"""
    if not todo:
        return
    with tempfile.TemporaryDirectory() as tmp:
        tmpd = Path(tmp)
        md = tmpd / "all.md"
        md.write_text("".join(f"```mermaid\n{b.source}```\n\n" for b in todo), encoding="utf-8")
        res = run_mmdc(md, tmpd / "out.md", scale)
        if res.returncode == 0:
            # Markdown 入力では out-1.png, out-2.png ... の順で書かれる
            for n, b in enumerate(todo, 1):
                png = tmpd / f"out-{n}.png"
                if png.exists():
                    shutil.move(png, out_dir / f"{b.digest}.png")
                    b.status = "rendered"
                else:
                    b.status, b.error = "error", "PNG が出力されなかった"
            return
        for b in todo:  # どれが壊れているか特定する
            one = tmpd / f"{b.digest}.mmd"
            one.write_text(b.source, encoding="utf-8")
            r = run_mmdc(one, out_dir / f"{b.digest}.png", scale)
            if r.returncode == 0:
                b.status = "rendered"
            else:
                b.status = "error"
                msg = (r.stderr or r.stdout).strip().splitlines()
                hit = next((i for i, ln in enumerate(msg) if "Error" in ln), 0)
                b.error = "\n      ".join(msg[hit : hit + 4]) or "不明なエラー"


def inspect(b: Block, out_dir: Path) -> None:
    with Image.open(out_dir / f"{b.digest}.png") as im:
        w, h = im.size
    b.size = (w, h)
    aspect = w / h
    if aspect > MAX_ASPECT:
        b.warnings.append(f"横長すぎ（{w}x{h}）: 本文幅に縮むと文字が潰れる。向きを TB にする・分割する")
    if aspect < MIN_ASPECT:
        b.warnings.append(f"縦長すぎ（{w}x{h}）: 向きを LR にする・分割する")
    if w > MAX_WIDTH:
        b.warnings.append(f"幅が大きすぎ（{w}px）: ノードを減らすか分割する")


def contact_sheet(blocks: list[Block], out_dir: Path, name: str) -> Path | None:
    if not blocks:
        return None
    font = ImageFont.load_default(size=16)
    max_w, pad, cap = 1000, 16, 26
    tiles = []
    for b in blocks:
        im = Image.open(out_dir / f"{b.digest}.png").convert("RGB")
        if im.width > max_w:
            im = im.resize((max_w, round(im.height * max_w / im.width)))
        tiles.append((b, im))
    width = max(im.width for _, im in tiles) + pad * 2
    height = sum(im.height + cap + pad for _, im in tiles) + pad
    sheet = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(sheet)
    y = pad
    for b, im in tiles:
        draw.text((pad, y), b.label, fill="#b23a3a" if b.warnings else "#333", font=font)
        y += cap
        sheet.paste(im, (pad, y))
        draw.rectangle([pad - 1, y - 1, pad + im.width, y + im.height], outline="#ccc")
        y += im.height + pad
    path = out_dir / name
    sheet.save(path)
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--out", default=os.environ.get("MERMAID_CHECK_DIR") or str(Path(tempfile.gettempdir()) / "mermaid-check"))
    ap.add_argument("--all", action="store_true", help="警告のない図もコンタクトシートに入れる")
    ap.add_argument("--scale", type=float, default=1.5)
    args = ap.parse_args()

    if not shutil.which("mmdc") and not shutil.which("pnpm"):
        print("mmdc も pnpm も見つからない。どちらかを用意する", file=sys.stderr)
        return 2
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    blocks = extract(find_markdown(args.paths), args.scale)
    if not blocks:
        print("Mermaid のブロックは無い")
        return 0
    todo: list[Block] = []
    seen: set[str] = set()
    for b in blocks:
        if (out_dir / f"{b.digest}.png").exists():
            b.status = "cached"
        elif b.digest not in seen:
            seen.add(b.digest)
            todo.append(b)
    render(todo, out_dir, args.scale)
    for b in blocks:  # 同じ中身の2つ目以降は1つ目の結果を使う
        if not b.status:
            b.status = "cached" if (out_dir / f"{b.digest}.png").exists() else "error"

    for b in blocks:
        if b.status != "error":
            inspect(b, out_dir)

    errors = [b for b in blocks if b.status == "error"]
    warned = [b for b in blocks if b.warnings]
    for b in blocks:
        mark = "ERROR" if b.status == "error" else ("WARN " if b.warnings else "ok   ")
        print(f"{mark} {b.label}  [{b.status}] {out_dir / (b.digest + '.png') if b.status != 'error' else ''}")
        if b.error:
            print(f"      {b.error}")
        for w in b.warnings:
            print(f"      {w}")

    sheet = contact_sheet(blocks if args.all else warned, out_dir, "sheet-all.png" if args.all else "sheet-warn.png")
    rendered = sum(b.status == "rendered" for b in blocks)
    print(f"\n{len(blocks)} 図: 新しく描いた {rendered}・前回の結果を使った {len(blocks) - rendered - len(errors)}・"
          f"文法エラー {len(errors)}・警告 {len(warned)}")
    if sheet:
        print(f"確認用シート: {sheet}")
    else:
        print("警告のある図は無い（見た目の確認が要るなら --all でシートを作る）")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
