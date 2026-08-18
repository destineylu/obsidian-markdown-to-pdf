#!/usr/bin/env python3
"""Convert Markdown (including common Obsidian syntax) to a polished PDF."""
from __future__ import annotations

import argparse
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

try:
    import markdown
except ImportError:
    print("缺少 Python-Markdown。请先运行: python -m pip install markdown", file=sys.stderr)
    raise SystemExit(2)


def find_vault_root(source: Path) -> Path:
    for parent in (source.parent, *source.parents):
        if (parent / ".obsidian").exists():
            return parent
    return source.parent


def resolve_obsidian_asset(raw: str, source: Path, vault: Path) -> Path | None:
    target = raw.split("|", 1)[0].strip()
    decoded = urllib.parse.unquote(target)
    for candidate in (source.parent / decoded, vault / decoded):
        if candidate.is_file():
            return candidate.resolve()
    name = Path(decoded).name
    if name:
        for candidate in vault.rglob(name):
            if candidate.is_file() and ".git" not in candidate.parts and ".claude" not in candidate.parts:
                return candidate.resolve()
    return None


def preprocess_obsidian(text: str, source: Path, vault: Path) -> str:
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            text = text[end + 5 :]

    def embed(match: re.Match[str]) -> str:
        raw = match.group(1)
        target, _, alias = raw.partition("|")
        asset = resolve_obsidian_asset(target, source, vault)
        label = alias.strip() or Path(target).stem
        if asset:
            return f"![{label}]({asset.as_uri()})"
        return f"> 图片未找到：{target}"

    text = re.sub(r"!\[\[([^\]]+)\]\]", embed, text)

    def wikilink(match: re.Match[str]) -> str:
        raw = match.group(1)
        target, _, alias = raw.partition("|")
        return alias.strip() or Path(target).stem

    text = re.sub(r"(?<!!)\[\[([^\]]+)\]\]", wikilink, text)
    text = re.sub(r"^>\s*\[!([A-Za-z]+)\][+-]?\s*(.*)$", r"> **\1：\2**", text, flags=re.MULTILINE)
    # Preserve Obsidian ==highlight== syntax without changing fenced code.
    highlighted: list[str] = []
    in_fence = False
    fence_marker = ""
    for line in text.splitlines(keepends=True):
        fence = re.match(r"^\s*(```+|~~~+)", line)
        if fence:
            marker = fence.group(1)[0]
            if not in_fence:
                in_fence, fence_marker = True, marker
            elif marker == fence_marker:
                in_fence, fence_marker = False, ""
        if not in_fence and not fence:
            line = re.sub(r"(?<!\\)==(.+?)==", r"<mark>\1</mark>", line)
        highlighted.append(line)
    text = "".join(highlighted)
    # Repair a common Obsidian table shape with an empty header row followed by
    # the real headings in the first body row.
    text = re.sub(
        r"^\|(?:\s*\|)+\s*\n(^\|[-:|\s]+\|?\s*$)\n(^\|.*\|?\s*$)",
        r"\2\n\1",
        text,
        flags=re.MULTILINE,
    )
    # Obsidian renders a table followed immediately by an image, while strict
    # Markdown parsers may absorb that image into the table without a blank line.
    return re.sub(r"(^\|.*\n)(?=!\[)", r"\1\n", text, flags=re.MULTILINE)


def cache_remote_images(text: str, asset_dir: Path) -> tuple[str, list[str]]:
    warnings: list[str] = []
    image_number = 0
    pattern = re.compile(r"!\[([^\]]*)\]\((https?://[^\s)]+)(?:\s+[\"'][^\"']*[\"'])?\)")

    def replace(match: re.Match[str]) -> str:
        nonlocal image_number
        image_number += 1
        alt, url = match.group(1), match.group(2)
        suffix = Path(urllib.parse.urlparse(url).path).suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}:
            suffix = ".img"
        out = asset_dir / f"remote-{image_number}{suffix}"
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=30) as response:
                out.write_bytes(response.read())
            return f"![{alt}]({out.as_uri()})"
        except Exception as exc:
            warnings.append(f"远程图片下载失败：{url}（{exc}）")
            return f"> 图片下载失败：{url}"

    return pattern.sub(replace, text), warnings


def locate_browser(explicit: str | None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    for env_name in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(env_name)
        if base:
            root = Path(base)
            candidates.extend([
                root / "Google/Chrome/Application/chrome.exe",
                root / "Microsoft/Edge/Application/msedge.exe",
            ])
    for command in ("msedge", "chrome", "chromium"):
        found = shutil.which(command)
        if found:
            candidates.append(Path(found))
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise FileNotFoundError("未找到 Microsoft Edge 或 Google Chrome。请使用 --browser 指定浏览器路径。")


def build_html(markdown_text: str, source: Path) -> str:
    body = markdown.markdown(
        markdown_text,
        extensions=["extra", "sane_lists", "toc", "smarty"],
        output_format="html5",
    )
    title_match = re.search(r"<h1[^>]*>(.*?)</h1>", body, flags=re.DOTALL)
    title = re.sub("<[^>]+>", "", title_match.group(1)) if title_match else source.stem
    if not title_match:
        body = f"<h1>{html.escape(source.stem)}</h1>" + body
    base_uri = source.parent.resolve().as_uri() + "/"
    css = """
@page { size: A4; margin: 18mm 17mm 20mm; }
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0 auto; max-width: 178mm; font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif; color: #202124; font-size: 10.5pt; line-height: 1.72; overflow-wrap: anywhere; }
h1 { color: #163a5f; font-size: 22pt; text-align: center; margin: 0 0 10mm; }
h2 { color: #1f5a87; font-size: 15pt; margin: 8mm 0 3mm; border-bottom: 1px solid #d7e2ea; padding-bottom: 1.5mm; }
h3 { color: #315f7d; font-size: 12.5pt; margin: 6mm 0 2mm; }
h4, h5, h6 { color: #3f5f73; margin: 4mm 0 2mm; }
p { margin: 0 0 3.2mm; }
ul, ol { margin: 1.5mm 0 4mm; padding-left: 7mm; }
li { margin: 0.8mm 0; }
blockquote { margin: 4mm 0; padding: 2.5mm 4mm; border-left: 3px solid #4f8fbd; background: #f3f8fb; color: #405664; }
table { width: 100%; border-collapse: collapse; margin: 4mm 0 6mm; font-size: 9.5pt; break-inside: avoid; }
th, td { border: 1px solid #aabcca; padding: 2.2mm 2.5mm; text-align: left; vertical-align: top; }
th { background: #dceaf5; color: #163a5f; }
img { display: block; max-width: 100%; max-height: 225mm; width: auto; height: auto; margin: 4mm auto; break-inside: avoid; }
pre { white-space: pre-wrap; word-break: break-word; background: #f5f7f9; border: 1px solid #dce2e7; border-radius: 4px; padding: 3mm; font-size: 9pt; line-height: 1.5; break-inside: avoid; }
code { font-family: Consolas, "Cascadia Mono", monospace; background: #f3f5f7; padding: 0.2mm 0.8mm; border-radius: 3px; }
pre code { background: transparent; padding: 0; }
a { color: #1769aa; text-decoration: none; }
mark { background: #fff1a8; color: inherit; padding: 0 0.5mm; border-radius: 2px; }
hr { border: 0; border-top: 1px solid #ccd6dd; margin: 7mm 0; }
thead { display: table-header-group; }
tr, figure, blockquote { break-inside: avoid; }
"""
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<base href="{html.escape(base_uri)}"><title>{html.escape(title)}</title><style>{css}</style></head>
<body>{body}</body></html>"""


def convert(source: Path, output: Path, browser_path: str | None) -> list[str]:
    vault = find_vault_root(source)
    text = preprocess_obsidian(source.read_text(encoding="utf-8-sig"), source, vault)
    # Edge may briefly keep profile files open after headless printing on Windows.
    # Cleanup is best-effort so a successfully written PDF is not reported as failed.
    with tempfile.TemporaryDirectory(prefix="md-to-pdf-", ignore_cleanup_errors=True) as temp_name:
        temp = Path(temp_name)
        text, warnings = cache_remote_images(text, temp)
        html_path = temp / "document.html"
        html_path.write_text(build_html(text, source), encoding="utf-8")
        browser = locate_browser(browser_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists():
            output.unlink()
        command = [
            str(browser), "--headless=new", "--disable-gpu", "--allow-file-access-from-files",
            "--run-all-compositor-stages-before-draw", "--no-pdf-header-footer",
            f"--user-data-dir={temp / 'browser-profile'}", f"--print-to-pdf={output}", html_path.as_uri(),
        ]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        # Edge/Chrome can return before the headless child has finished writing.
        # Keep the input alive and wait until a valid PDF is stable across polls.
        deadline = time.monotonic() + 30
        last_size = -1
        stable_polls = 0
        pdf_valid = False
        while time.monotonic() < deadline:
            if output.is_file() and output.stat().st_size > 1024:
                size = output.stat().st_size
                with output.open("rb") as stream:
                    signature_ok = stream.read(5) == b"%PDF-"
                if signature_ok and size == last_size:
                    stable_polls += 1
                else:
                    stable_polls = 0
                last_size = size
                if signature_ok and stable_polls >= 3:
                    pdf_valid = True
                    break
            time.sleep(0.5)
        if not pdf_valid:
            details = (result.stderr or result.stdout).strip()
            raise RuntimeError(f"浏览器生成 PDF 失败。{details}")
        if result.returncode != 0:
            warnings.append(f"浏览器返回代码 {result.returncode}，但 PDF 文件已验证有效。")
    return warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="将 Markdown/Obsidian Markdown 转换为 PDF")
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browser", default=None)
    args = parser.parse_args()
    source = args.input.expanduser().resolve()
    output = args.output.expanduser().resolve()
    if not source.is_file():
        print(f"Markdown 文件不存在：{source}", file=sys.stderr)
        return 2
    try:
        warnings = convert(source, output, args.browser)
    except Exception as exc:
        print(f"转换失败：{exc}", file=sys.stderr)
        return 1
    for warning in warnings:
        print(f"警告：{warning}", file=sys.stderr)
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
