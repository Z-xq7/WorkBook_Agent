from __future__ import annotations

import io

import pymupdf
import pytest
from docx import Document

from app.application.knowledge_base_ports import DocumentParseError, MediaType
from app.infrastructure.document_parsers import parse_document, validate_upload


def make_pdf(pages: list[str]) -> bytes:
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        page.insert_text((72, 72), text)
    content = document.tobytes()
    document.close()
    return content


def make_docx() -> bytes:
    document = Document()
    document.add_paragraph("函数定义与调用")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "参数"
    table.cell(0, 1).text = "说明"
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def test_validates_and_parses_all_supported_formats() -> None:
    pdf = make_pdf(["First page content", "Second page content"])
    validated = validate_upload("course.PDF", "application/pdf", pdf)
    assert validated.media is MediaType.PDF
    pages = parse_document(MediaType.PDF, pdf)
    assert [page.page for page in pages] == [1, 2]
    assert "First page" in pages[0].text
    assert "Second page" in pages[1].text

    docx = make_docx()
    assert validate_upload("讲义.docx", "application/octet-stream", docx).media is MediaType.DOCX
    text = "\n".join(page.text for page in parse_document(MediaType.DOCX, docx))
    assert "函数定义与调用" in text and "参数" in text and "说明" in text

    for name, mime, media in (
        ("notes.md", "text/markdown", MediaType.MARKDOWN),
        ("notes.txt", "text/plain", MediaType.TXT),
    ):
        result = validate_upload(name, mime, "循环结构".encode())
        assert result.media is media
        assert parse_document(media, "循环结构".encode())[0].text == "循环结构"


@pytest.mark.parametrize(
    ("name", "mime", "content", "message"),
    [
        ("fake.pdf", "application/pdf", b"not pdf", "PDF"),
        ("fake.docx", "application/octet-stream", b"PKnotzip", "DOCX"),
        ("fake.txt", "text/plain", b"abc\x00def", "文本"),
        ("fake.txt", "text/plain", b"\xff\xfe", "UTF-8"),
        ("notes.txt", "application/pdf", b"abc", "媒体类型"),
        ("notes.exe", "application/octet-stream", b"abc", "格式"),
    ],
)
def test_rejects_fake_or_binary_files(name, mime, content, message) -> None:
    with pytest.raises(DocumentParseError) as raised:
        validate_upload(name, mime, content)
    assert message in raised.value.message


def test_rejects_empty_and_oversized_files() -> None:
    with pytest.raises(DocumentParseError):
        validate_upload("empty.txt", "text/plain", b"")
    with pytest.raises(DocumentParseError) as raised:
        validate_upload("large.txt", "text/plain", b"a" * (20 * 1024 * 1024 + 1))
    assert "20 MiB" in raised.value.message


def test_empty_pdf_fails_with_chinese_reason() -> None:
    pdf = make_pdf([""])
    with pytest.raises(DocumentParseError) as raised:
        parse_document(MediaType.PDF, pdf)
    assert "文本" in raised.value.message


def test_parse_document_stops_at_page_and_character_limits() -> None:
    pdf = make_pdf(["page one content", "page two content", "page three content"])
    limited_pages = parse_document(MediaType.PDF, pdf, max_pages=2)
    assert [page.page for page in limited_pages] == [1, 2]

    limited_chars = parse_document(MediaType.PDF, pdf, max_chars=8)
    assert len(limited_chars) == 1
    assert len(limited_chars[0].text) == 8

    docx = make_docx()
    full = "\n".join(page.text for page in parse_document(MediaType.DOCX, docx))
    truncated = "\n".join(
        page.text for page in parse_document(MediaType.DOCX, docx, max_chars=4)
    )
    assert len(full) > 4
    assert truncated == full[:4]

    text = "循环结构".encode()
    assert parse_document(MediaType.TXT, text, max_chars=2)[0].text == "循环"
