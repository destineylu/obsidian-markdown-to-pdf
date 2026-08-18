#!/usr/bin/env python3
"""Convert Markdown and Obsidian notes to polished PDFs using a local browser."""
from __future__ import annotations

import argparse
import concurrent.futures
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import markdown
    import nh3
    import yaml
    from pygments.formatters import HtmlFormatter
except ImportError as exc:
    print(
        "缺少依赖。请运行: python -m pip install -r requirements.txt",
        file=sys.stderr,
    )
    raise SystemExit(2) from exc


__version__ = "0.2.0"
MARKDOWN_SUFFIXES = {".md", ".markdown"}
PAGE_SIZES = {"A3", "A4", "A5", "Letter", "Legal", "Tabloid"}
SKIP_DIRS = {".git", ".obsidian", ".claude", "__pycache__"}
LENGTH_RE = re.compile(r"^(?:0|\d+(?:\.\d+)?(?:mm|cm|in|pt|pc|px))$", re.I)


@dataclass
class RenderOptions:
    browser_path: str | None = None
    page_size: str | None = None
    margin: str | None = None
    title: str | None = None
    toc: bool | None = None
    css_files: list[Path] = field(default_factory=list)
    unsafe_html: bool = False
    cache_remote_images: bool = True
    strict_images: bool = False
    keep_html: bool = False
    force: bool = False
    timeout: int = 90
    image_timeout: int = 25
    download_workers: int = 6


@dataclass(frozen=True)
class InputItem:
    source: Path
    relative_path: Path


@dataclass
class ConversionResult:
    source: Path
    output: Path
    warnings: list[str]
    html_output: Path | None = None


class AssetResolver:
    """Resolve Obsidian assets by relative path first, then Vault-wide filename."""

    def __init__(self, source: Path) -> None:
        self.source = source
        self.vault_root = find_vault_root(source)
        self._index: dict[str, list[Path]] | None = None

    def _build_index(self) -> dict[str, list[Path]]:
        index: dict[str, list[Path]] = {}
        for root, dirs, files in os.walk(self.vault_root):
            dirs[:] = [name for name in dirs if name not in SKIP_DIRS]
            base = Path(root)
            for filename in files:
                index.setdefault(filename.casefold(), []).append(base / filename)
        return index

    def resolve(self, target: str) -> Path | None:
        clean = urllib.parse.unquote(target.split("|", 1)[0].split("#", 1)[0]).strip()
        if not clean:
            return None
        candidate = Path(clean)
        direct_candidates = [
            candidate if candidate.is_absolute() else self.source.parent / candidate,
            self.vault_root / candidate,
        ]
        for path in direct_candidates:
            if path.exists():
                return path.resolve()
        if self._index is None:
            self._index = self._build_index()
        matches = self._index.get(candidate.name.casefold(), [])
        return matches[0].resolve() if matches else None


def find_vault_root(source: Path) -> Path:
    for parent in (source.parent, *source.parents):
        if (parent / ".obsidian").exists():
            return parent
    return source.parent


def parse_front_matter(text: str) -> tuple[dict[str, Any], str]:
    match = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", text, re.S)
    if not match:
        return {}, text
    try:
        metadata = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise ValueError(f"YAML 前置元数据无效: {exc}") from exc
    if not isinstance(metadata, dict):
        raise ValueError("YAML 前置元数据必须是键值对象")
    return metadata, text[match.end() :]


def normalize_title(metadata: dict[str, Any], source: Path, cli_title: str | None) -> str:
    return str(cli_title or metadata.get("title") or source.stem)


def validate_margin(value: str) -> str:
    parts = value.split()
    if not 1 <= len(parts) <= 4 or not all(LENGTH_RE.fullmatch(part) for part in parts):
        raise ValueError("页边距应为 1 到 4 个 CSS 长度，例如 18mm 或 18mm 16mm 20mm")
    return " ".join(parts)


def pdf_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    value = metadata.get("pdf", {})
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("front matter 中的 pdf 必须是对象")
    return value


def preprocess_obsidian(
    text: str, resolver: AssetResolver
) -> tuple[str, list[str], list[Path]]:
    warnings: list[str] = []
    local_images: list[Path] = []

    def embed(match: re.Match[str]) -> str:
        raw = match.group(1)
        target, _, label = raw.partition("|")
        resolved = resolver.resolve(target)
        if not resolved:
            warnings.append(f"未找到 Obsidian 附件: {target}")
            return f"![{label or Path(target).stem}]({target})"
        local_images.append(resolved)
        uri = resolved.as_uri()
        alt = html.escape(label or resolved.stem, quote=True)
        return f"![{alt}]({uri})"

    text = re.sub(r"!\[\[([^\]]+)\]\]", embed, text)

    def wikilink(match: re.Match[str]) -> str:
        raw = match.group(1)
        target, _, label = raw.partition("|")
        display = label or target.split("#")[-1]
        return f"[{display}]({urllib.parse.quote(target, safe='/#')})"

    text = re.sub(r"(?<!!)\[\[([^\]]+)\]\]", wikilink, text)
    text = re.sub(r"%%.*?%%", "", text, flags=re.S)
    text = re.sub(
        r"(?im)^>\s*\[!([\w-]+)\]([+-])?\s*(.*)$",
        lambda m: f"> **{m.group(3) or m.group(1).title()}**",
        text,
    )
    text = re.sub(
        r"(?i)<!--\s*pagebreak\s*-->",
        '<div class="page-break"></div>',
        text,
    )

    # Preserve highlight markers inside fenced code blocks.
    fence = chr(96) * 3
    chunks = re.split(f"({re.escape(fence)}.*?{re.escape(fence)})", text, flags=re.S)
    for index in range(0, len(chunks), 2):
        chunks[index] = re.sub(r"==(.+?)==", r"<mark>\1</mark>", chunks[index])
    text = "".join(chunks)

    # Repair two common clipping artifacts.
    text = re.sub(r"(?m)^\|\s*\|\s*\n\|\s*-+\s*\|\s*$", "", text)
    text = re.sub(r"(\|\s*\n)(?=!\[)", r"\1\n", text)
    return text, warnings, local_images


def replace_remote_images(
    text: str, cache_dir: Path, timeout: int, workers: int
) -> tuple[str, list[str], list[Path]]:
    pattern = re.compile(r"(!\[[^\]]*\]\()((?:https?://)[^)\s]+)(\))")
    urls = list(dict.fromkeys(match.group(2) for match in pattern.finditer(text)))
    if not urls:
        return text, [], []
    cache_dir.mkdir(parents=True, exist_ok=True)
    downloaded: dict[str, Path] = {}
    warnings: list[str] = []

    def download(item: tuple[int, str]) -> tuple[str, Path | None, str | None]:
        index, url = item
        suffix = Path(urllib.parse.urlparse(url).path).suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,5}", suffix):
            suffix = ".img"
        target = cache_dir / f"remote-{index:04d}{suffix}"
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                target.write_bytes(response.read())
            return url, target, None
        except Exception as exc:
            return url, None, f"远程图片下载失败: {url} ({exc})"

    with concurrent.futures.ThreadPoolExecutor(
        max_workers=max(1, min(workers, 16))
    ) as executor:
        for url, path, warning in executor.map(download, enumerate(urls, 1)):
            if path:
                downloaded[url] = path
            if warning:
                warnings.append(warning)

    text = pattern.sub(
        lambda m: m.group(1)
        + (downloaded[m.group(2)].as_uri() if m.group(2) in downloaded else m.group(2))
        + m.group(3),
        text,
    )
    return text, warnings, list(downloaded.values())


def validate_markdown_images(text: str, source: Path) -> list[str]:
    warnings: list[str] = []
    for raw in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text):
        target = raw.strip().strip("<>").split(maxsplit=1)[0]
        parsed = urllib.parse.urlparse(target)
        if parsed.scheme in {"http", "https", "data"}:
            continue
        if parsed.scheme == "file":
            path = Path(urllib.request.url2pathname(parsed.path))
        else:
            path = source.parent / urllib.parse.unquote(target)
        if not path.exists():
            warnings.append(f"图片不存在: {target}")
    return warnings


def resolve_markdown_images(
    text: str, source: Path, resolver: AssetResolver
) -> tuple[str, list[str], list[Path]]:
    """Turn local Markdown image paths into absolute file URIs for temp HTML."""
    pattern = re.compile(r"(!\[[^\]]*\]\()(<[^>]+>|[^)\s]+)([^)]*\))")
    warnings: list[str] = []
    resolved_images: list[Path] = []

    def replace(match: re.Match[str]) -> str:
        raw = match.group(2)
        target = raw[1:-1] if raw.startswith("<") and raw.endswith(">") else raw
        parsed = urllib.parse.urlparse(target)
        if parsed.scheme in {"http", "https", "data", "file"}:
            return match.group(0)
        clean = urllib.parse.unquote(target)
        candidate = Path(clean)
        path = candidate if candidate.is_absolute() else source.parent / candidate
        if not path.exists():
            path = resolver.resolve(clean) or path
        if not path.exists():
            warnings.append(f"图片不存在: {target}")
            return match.group(0)
        path = path.resolve()
        resolved_images.append(path)
        return match.group(1) + path.as_uri() + match.group(3)

    return pattern.sub(replace, text), warnings, resolved_images


def browser_candidates() -> list[Path]:
    candidates: list[Path] = []
    if os.name == "nt":
        roots = [
            os.environ.get("PROGRAMFILES"),
            os.environ.get("PROGRAMFILES(X86)"),
            os.environ.get("LOCALAPPDATA"),
        ]
        relatives = [
            "Google/Chrome/Application/chrome.exe",
            "Microsoft/Edge/Application/msedge.exe",
            "Chromium/Application/chrome.exe",
        ]
        candidates.extend(Path(root) / rel for root in roots if root for rel in relatives)
    elif sys.platform == "darwin":
        candidates.extend(
            Path(path)
            for path in [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
            ]
        )
    for command in [
        "google-chrome",
        "google-chrome-stable",
        "chrome",
        "microsoft-edge",
        "msedge",
        "chromium",
        "chromium-browser",
    ]:
        found = shutil.which(command)
        if found:
            candidates.append(Path(found))
    return candidates


def locate_browser(explicit: str | None) -> Path:
    if explicit:
        path = Path(explicit).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"浏览器不存在: {path}")
        return path
    for candidate in browser_candidates():
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("未找到 Chrome、Edge 或 Chromium；请使用 --browser 指定可执行文件")


def css_text(custom_files: list[Path], page_size: str, margin: str) -> str:
    custom = []
    for file in custom_files:
        path = file.expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"CSS 文件不存在: {path}")
        custom.append(path.read_text(encoding="utf-8"))
    base = f"""
@page {{ size: {page_size}; margin: {margin}; }}
* {{ box-sizing: border-box; }}
html {{ color: #222; background: #fff; }}
body {{
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei",
    "PingFang SC", "Noto Sans CJK SC", sans-serif;
  font-size: 14px; line-height: 1.72; max-width: 920px; margin: 0 auto;
  overflow-wrap: anywhere;
}}
h1, h2, h3, h4 {{ line-height: 1.35; page-break-after: avoid; color: #111827; }}
h1 {{ font-size: 2em; border-bottom: 2px solid #e5e7eb; padding-bottom: .3em; }}
h2 {{ font-size: 1.55em; border-bottom: 1px solid #e5e7eb; padding-bottom: .2em; }}
h3 {{ font-size: 1.25em; }}
p, li {{ orphans: 3; widows: 3; }}
a {{ color: #0969da; text-decoration: none; }}
img {{ display: block; max-width: 100%; max-height: 245mm; height: auto; margin: 1em auto; }}
table {{ border-collapse: collapse; width: 100%; margin: 1em 0; font-size: .94em; }}
th, td {{ border: 1px solid #d0d7de; padding: .5em .65em; vertical-align: top; }}
th {{ background: #f6f8fa; font-weight: 600; }}
blockquote {{ margin: 1em 0; padding: .2em 1em; color: #57606a; border-left: 4px solid #d0d7de; }}
pre {{ white-space: pre-wrap; background: #f6f8fa; border-radius: 6px; padding: 1em; overflow: hidden; }}
code {{ font-family: "Cascadia Code", Consolas, monospace; font-size: .9em; }}
:not(pre) > code {{ background: #eff1f3; padding: .15em .35em; border-radius: 4px; }}
mark {{ background: #fff3a3; padding: 0 .08em; }}
.task-list-item {{ list-style: none; }}
.task-list-item input {{ margin-left: -1.3em; margin-right: .4em; }}
.toc {{ border: 1px solid #d0d7de; border-radius: 8px; padding: 1em 1.4em; margin: 1.5em 0 2em; }}
.toc ul {{ margin: .25em 0; padding-left: 1.4em; }}
.page-break {{ break-after: page; page-break-after: always; }}
figure, table, pre, blockquote {{ break-inside: avoid; }}
{HtmlFormatter(style="friendly").get_style_defs(".codehilite")}
"""
    return base + "\n".join(custom)


def sanitize_html(body: str) -> str:
    tags = {
        "a", "abbr", "b", "blockquote", "br", "code", "del", "details", "div",
        "em", "figcaption", "figure", "h1", "h2", "h3", "h4", "h5", "h6", "hr",
        "i", "img", "input", "kbd", "li", "mark", "ol", "p", "pre", "s", "span",
        "strong", "sub", "summary", "sup", "table", "tbody", "td", "th", "thead",
        "tr", "ul",
    }
    attributes = {
        "*": {"class", "id", "title"},
        "a": {"href"},
        "img": {"src", "alt", "width", "height"},
        "input": {"type", "checked", "disabled"},
    }
    return nh3.clean(
        body,
        tags=tags,
        attributes=attributes,
        url_schemes={"http", "https", "mailto", "file", "data"},
        strip_comments=True,
    )


def render_markdown(
    text: str, title: str, css: str, show_toc: bool, unsafe_html: bool, lang: str
) -> str:
    renderer = markdown.Markdown(
        extensions=[
            "extra",
            "sane_lists",
            "toc",
            "smarty",
            "pymdownx.highlight",
            "pymdownx.superfences",
            "pymdownx.tasklist",
        ],
        extension_configs={
            "toc": {"permalink": False},
            "pymdownx.highlight": {"css_class": "codehilite"},
            "pymdownx.tasklist": {"custom_checkbox": True},
        },
    )
    body = renderer.convert(text)
    if not unsafe_html:
        body = sanitize_html(body)
    toc = renderer.toc if show_toc and re.search(r"<a\s", renderer.toc) else ""
    first_heading = re.match(r"\s*<h1[^>]*>(.*?)</h1>", body, flags=re.S)
    first_heading_text = (
        html.unescape(re.sub(r"<[^>]+>", "", first_heading.group(1))).strip()
        if first_heading
        else ""
    )
    document_title = (
        ""
        if first_heading_text.casefold() == title.strip().casefold()
        else f'<h1 class="document-title">{html.escape(title)}</h1>'
    )
    return f"""<!doctype html>
<html lang="{html.escape(lang, quote=True)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>{css}</style>
</head>
<body>
<main>
{document_title}
{toc}
{body}
</main>
</body>
</html>
"""


def wait_for_pdf(path: Path, process: subprocess.Popen[Any], timeout: int) -> None:
    deadline = time.monotonic() + timeout
    previous_size = -1
    stable_checks = 0
    while time.monotonic() < deadline:
        if path.exists():
            size = path.stat().st_size
            valid = size > 8 and path.read_bytes()[:5] == b"%PDF-"
            if valid and size == previous_size:
                stable_checks += 1
                if stable_checks >= 2:
                    return
            else:
                stable_checks = 0
            previous_size = size
        if process.poll() is not None and not path.exists():
            break
        time.sleep(0.25)
    stderr = process.stderr.read() if process.stderr else ""
    raise RuntimeError(f"浏览器未生成有效 PDF。{stderr[-1000:]}")


def print_pdf(browser: Path, html_path: Path, output: Path, timeout: int) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(browser),
        "--headless",
        "--disable-gpu",
        "--disable-extensions",
        "--disable-javascript",
        "--allow-file-access-from-files",
        "--no-pdf-header-footer",
        f"--print-to-pdf={output}",
        html_path.as_uri(),
    ]
    process = subprocess.Popen(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        wait_for_pdf(output, process, timeout)
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()


def print_pdf_atomic(
    browser: Path, html_path: Path, output: Path, timeout: int
) -> None:
    """Render to a fresh file and replace the destination only after validation."""
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, staged_name = tempfile.mkstemp(
        prefix=f".{output.stem}.", suffix=".pdf", dir=output.parent
    )
    os.close(descriptor)
    staged = Path(staged_name)
    staged.unlink()
    try:
        print_pdf(browser, html_path, staged, timeout)
        os.replace(staged, output)
    finally:
        if staged.exists():
            staged.unlink()


def setting(
    cli_value: Any, pdf_config: dict[str, Any], key: str, default: Any
) -> Any:
    return cli_value if cli_value is not None else pdf_config.get(key, default)


def front_matter_css(metadata: dict[str, Any], source: Path) -> list[Path]:
    value = pdf_metadata(metadata).get("css", [])
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        raise ValueError("pdf.css 必须是路径或路径列表")
    return [(source.parent / str(item)).resolve() for item in value]


def convert_one(source: Path, output: Path, options: RenderOptions) -> ConversionResult:
    if output.exists() and not options.force:
        raise FileExistsError(f"目标已存在，使用 --force 覆盖: {output}")
    raw = source.read_text(encoding="utf-8-sig")
    metadata, text = parse_front_matter(raw)
    config = pdf_metadata(metadata)
    title = normalize_title(metadata, source, options.title)
    page_size = str(setting(options.page_size, config, "page_size", "A4"))
    if page_size not in PAGE_SIZES:
        raise ValueError(f"不支持的纸张尺寸: {page_size}")
    margin = validate_margin(str(setting(options.margin, config, "margin", "18mm 17mm 20mm")))
    show_toc = bool(setting(options.toc, config, "toc", False))
    lang = str(metadata.get("lang", "zh-CN"))
    css_files = front_matter_css(metadata, source) + options.css_files

    resolver = AssetResolver(source)
    text, warnings, _ = preprocess_obsidian(text, resolver)
    text, local_warnings, _ = resolve_markdown_images(text, source, resolver)
    warnings.extend(local_warnings)

    with tempfile.TemporaryDirectory(prefix="md2pdf-") as temp_name:
        temp_dir = Path(temp_name)
        if options.cache_remote_images:
            text, remote_warnings, _ = replace_remote_images(
                text,
                temp_dir / "images",
                options.image_timeout,
                options.download_workers,
            )
            warnings.extend(remote_warnings)
        if options.strict_images and warnings:
            raise FileNotFoundError("; ".join(warnings))
        document = render_markdown(
            text,
            title,
            css_text(css_files, page_size, margin),
            show_toc,
            options.unsafe_html,
            lang,
        )
        html_path = temp_dir / "document.html"
        html_path.write_text(document, encoding="utf-8")
        browser = locate_browser(options.browser_path)
        print_pdf_atomic(browser, html_path, output, options.timeout)

        kept_html: Path | None = None
        if options.keep_html:
            kept_html = output.with_suffix(".html")
            if kept_html.exists() and not options.force:
                raise FileExistsError(f"HTML 已存在，使用 --force 覆盖: {kept_html}")
            shutil.copy2(html_path, kept_html)
    return ConversionResult(source, output, warnings, kept_html)


def discover_inputs(paths: list[str], recursive: bool) -> list[InputItem]:
    items: list[InputItem] = []
    seen: set[Path] = set()
    for raw in paths:
        path = Path(raw).expanduser().resolve()
        if not path.exists():
            raise FileNotFoundError(f"输入不存在: {path}")
        if path.is_file():
            if path.suffix.lower() not in MARKDOWN_SUFFIXES:
                raise ValueError(f"输入文件必须是 Markdown: {path}")
            if path not in seen:
                items.append(InputItem(path, Path(path.name)))
                seen.add(path)
            continue
        iterator = path.rglob("*") if recursive else path.glob("*")
        files = sorted(
            file for file in iterator
            if file.is_file()
            and file.suffix.lower() in MARKDOWN_SUFFIXES
            and not any(part in SKIP_DIRS for part in file.relative_to(path).parts)
        )
        for file in files:
            resolved = file.resolve()
            if resolved not in seen:
                items.append(InputItem(resolved, resolved.relative_to(path)))
                seen.add(resolved)
    if not items:
        raise FileNotFoundError("没有找到 .md 或 .markdown 文件")
    return items


def choose_outputs(
    items: list[InputItem], output: str | None, output_dir: str | None
) -> list[Path]:
    if output and output_dir:
        raise ValueError("--output 与 --output-dir 不能同时使用")
    if output:
        if len(items) != 1:
            raise ValueError("--output 仅适用于单个输入文件")
        return [Path(output).expanduser().resolve()]
    if output_dir:
        root = Path(output_dir).expanduser().resolve()
        return [(root / item.relative_path).with_suffix(".pdf") for item in items]
    return [item.source.with_suffix(".pdf") for item in items]


def open_output(path: Path) -> None:
    if os.name == "nt":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="将 Markdown/Obsidian 笔记转换为 PDF（支持文件、批量和目录）"
    )
    parser.add_argument("inputs", nargs="+", help="Markdown 文件或目录")
    parser.add_argument("-o", "--output", help="单文件输出 PDF")
    parser.add_argument("--output-dir", help="批量输出目录（保留相对结构）")
    parser.add_argument("-r", "--recursive", action="store_true", help="递归处理目录")
    parser.add_argument("--browser", help="Chrome/Edge/Chromium 可执行文件")
    parser.add_argument("--css", action="append", default=[], help="追加 CSS，可重复")
    parser.add_argument("--page-size", choices=sorted(PAGE_SIZES), help="纸张尺寸")
    parser.add_argument("--margin", help="页边距，例如 18mm 16mm 20mm")
    parser.add_argument("--title", help="覆盖文档标题")
    parser.add_argument(
        "--toc",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="生成/不生成目录",
    )
    parser.add_argument("--keep-html", action="store_true", help="保留中间 HTML")
    parser.add_argument("--strict-images", action="store_true", help="图片失败即中止")
    parser.add_argument(
        "--no-cache-remote-images",
        action="store_true",
        help="不下载远程图片，由浏览器直接加载",
    )
    parser.add_argument("--unsafe-html", action="store_true", help="允许 Markdown 中的原始 HTML")
    parser.add_argument("--force", action="store_true", help="覆盖已有输出")
    parser.add_argument("--open", action="store_true", help="完成后打开 PDF")
    parser.add_argument("--timeout", type=int, default=90, help="单份 PDF 超时秒数")
    parser.add_argument("--image-timeout", type=int, default=25, help="单张远程图片超时秒数")
    parser.add_argument("--download-workers", type=int, default=6, help="图片并发下载数")
    parser.add_argument("--json", action="store_true", help="输出 JSON 结果")
    parser.add_argument("--fail-fast", action="store_true", help="批量时遇错立即停止")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        items = discover_inputs(args.inputs, args.recursive)
        outputs = choose_outputs(items, args.output, args.output_dir)
        options = RenderOptions(
            browser_path=args.browser,
            page_size=args.page_size,
            margin=args.margin,
            title=args.title,
            toc=args.toc,
            css_files=[Path(item) for item in args.css],
            unsafe_html=args.unsafe_html,
            cache_remote_images=not args.no_cache_remote_images,
            strict_images=args.strict_images,
            keep_html=args.keep_html,
            force=args.force,
            timeout=args.timeout,
            image_timeout=args.image_timeout,
            download_workers=args.download_workers,
        )
    except Exception as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2

    report: list[dict[str, Any]] = []
    failures = 0
    for item, output in zip(items, outputs):
        try:
            result = convert_one(item.source, output, options)
            entry = {
                "status": "ok",
                "source": str(result.source),
                "output": str(result.output),
                "html": str(result.html_output) if result.html_output else None,
                "warnings": result.warnings,
            }
            if not args.json:
                print(f"完成: {result.source} -> {result.output}")
                for warning in result.warnings:
                    print(f"警告: {warning}", file=sys.stderr)
            if args.open:
                open_output(result.output)
        except Exception as exc:
            failures += 1
            entry = {
                "status": "error",
                "source": str(item.source),
                "output": str(output),
                "error": str(exc),
            }
            if not args.json:
                print(f"失败: {item.source}: {exc}", file=sys.stderr)
            if args.fail_fast:
                report.append(entry)
                break
        report.append(entry)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
