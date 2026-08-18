from pathlib import Path

import pytest

import md_to_pdf


def test_front_matter_parsing() -> None:
    metadata, body = md_to_pdf.parse_front_matter(
        "---\ntitle: 示例\npdf:\n  toc: true\n---\n# 正文\n"
    )
    assert metadata["title"] == "示例"
    assert metadata["pdf"]["toc"] is True
    assert body == "# 正文\n"


def test_obsidian_syntax_and_fenced_highlight(tmp_path: Path) -> None:
    note = tmp_path / "note.md"
    image = tmp_path / "photo.png"
    note.write_text("", encoding="utf-8")
    image.write_bytes(b"png")
    fence = chr(96) * 3
    text = f"![[photo.png|照片]]\n==重点==\n{fence}\n==code==\n{fence}\n"
    converted, warnings, images = md_to_pdf.preprocess_obsidian(
        text, md_to_pdf.AssetResolver(note)
    )
    assert image.resolve().as_uri() in converted
    assert "<mark>重点</mark>" in converted
    assert "==code==" in converted
    assert warnings == []
    assert images == [image.resolve()]


def test_default_html_sanitizes_script() -> None:
    document = md_to_pdf.render_markdown(
        "# 标题\n<script>alert(1)</script>",
        "文档",
        "",
        False,
        False,
        "zh-CN",
    )
    assert "<script>" not in document
    assert "alert(1)" not in document


def test_toc_and_task_list_render() -> None:
    document = md_to_pdf.render_markdown(
        "# 一级\n## 二级\n- [x] 完成",
        "文档",
        "",
        True,
        False,
        "zh-CN",
    )
    assert 'class="toc"' in document
    assert 'type="checkbox"' in document


def test_empty_toc_is_not_rendered() -> None:
    document = md_to_pdf.render_markdown(
        "没有标题层级", "文档", "", True, False, "zh-CN"
    )
    assert 'class="toc"' not in document


def test_matching_first_heading_is_not_duplicated() -> None:
    document = md_to_pdf.render_markdown(
        "# 同一标题", "同一标题", "", False, False, "zh-CN"
    )
    assert document.count("同一标题") == 2  # HTML title plus one visible h1.
    assert 'class="document-title"' not in document


def test_relative_markdown_image_becomes_file_uri(tmp_path: Path) -> None:
    note = tmp_path / "note.md"
    image = tmp_path / "assets" / "photo.png"
    image.parent.mkdir()
    image.write_bytes(b"png")
    converted, warnings, images = md_to_pdf.resolve_markdown_images(
        "![照片](assets/photo.png)", note, md_to_pdf.AssetResolver(note)
    )
    assert image.resolve().as_uri() in converted
    assert warnings == []
    assert images == [image.resolve()]


def test_recursive_discovery_and_output_mapping(tmp_path: Path) -> None:
    (tmp_path / "a.md").write_text("# A", encoding="utf-8")
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "b.markdown").write_text("# B", encoding="utf-8")
    items = md_to_pdf.discover_inputs([str(tmp_path)], recursive=True)
    outputs = md_to_pdf.choose_outputs(items, None, str(tmp_path / "pdf"))
    assert [item.relative_path.as_posix() for item in items] == [
        "a.md",
        "nested/b.markdown",
    ]
    assert [path.relative_to(tmp_path).as_posix() for path in outputs] == [
        "pdf/a.pdf",
        "pdf/nested/b.pdf",
    ]


@pytest.mark.parametrize("value", ["18", "10%", "1mm 2mm 3mm 4mm 5mm"])
def test_invalid_margin(value: str) -> None:
    with pytest.raises(ValueError):
        md_to_pdf.validate_margin(value)


def test_valid_margin() -> None:
    assert md_to_pdf.validate_margin("18mm 16mm 20mm") == "18mm 16mm 20mm"


def test_atomic_pdf_replaces_old_file_only_after_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "result.pdf"
    output.write_bytes(b"%PDF-old")

    def fake_print(
        browser: Path, html_path: Path, staged: Path, timeout: int
    ) -> None:
        assert staged != output
        staged.write_bytes(b"%PDF-new")

    monkeypatch.setattr(md_to_pdf, "print_pdf", fake_print)
    md_to_pdf.print_pdf_atomic(
        Path("browser"), tmp_path / "source.html", output, 10
    )
    assert output.read_bytes() == b"%PDF-new"
