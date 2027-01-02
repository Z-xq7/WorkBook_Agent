"""课程资料格式校验与文本解析。"""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import PurePath

import pymupdf
from docx import Document

from app.application.knowledge_base_ports import (
    MAX_DOCUMENT_BYTES,
    DocumentInvalid,
    DocumentParseError,
    DocumentTooLarge,
    DocumentTypeUnsupported,
    MediaType,
    ValidatedUpload,
)
from app.domain.knowledge_base import ParsedTextPage


def _validate_docx(content: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = set(archive.namelist())
    except (zipfile.BadZipFile, OSError) as error:
        raise DocumentTypeUnsupported("DOCX 文件已损坏或格式无效") from error
    if "word/document.xml" not in names or "[Content_Types].xml" not in names:
        raise DocumentTypeUnsupported("文件不是有效的 DOCX 文档")


def validate_upload(filename: str, media_type: str, content: bytes) -> ValidatedUpload:
    if not content:
        raise DocumentInvalid("文件为空")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise DocumentTooLarge("文件不能超过 20 MiB")
    extension = PurePath(filename).suffix.lower()
    if extension == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise DocumentTypeUnsupported("文件不是有效的 PDF")
        media = MediaType.PDF
    elif extension == ".docx":
        _validate_docx(content)
        media = MediaType.DOCX
    elif extension in {".md", ".markdown", ".txt"}:
        if b"\x00" in content:
                raise DocumentTypeUnsupported("文本文件包含二进制内容")
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
                raise DocumentTypeUnsupported("文本文件必须使用 UTF-8 编码") from error
        media = MediaType.MARKDOWN if extension in {".md", ".markdown"} else MediaType.TXT
    else:
        raise DocumentTypeUnsupported("仅支持 PDF、DOCX、Markdown 和 TXT 格式")
    declared_media_type = media_type.split(";", 1)[0].strip().lower()
    allowed_media_types = {media.value}
    if media is MediaType.MARKDOWN:
        allowed_media_types.add("text/plain")
    if (
        declared_media_type
        and declared_media_type != "application/octet-stream"
        and declared_media_type not in allowed_media_types
    ):
        raise DocumentTypeUnsupported("文件媒体类型与扩展名不一致")
    return ValidatedUpload(
        media=media,
        extension=extension,
        sha256=hashlib.sha256(content).hexdigest(),
        file_size=len(content),
    )


def parse_document(
    media: MediaType,
    content: bytes,
    *,
    max_pages: int | None = None,
    max_chars: int | None = None,
) -> tuple[ParsedTextPage, ...]:
    """解析文档文本；传入 max_pages/max_chars 时提前停止提取以约束耗时。"""

    try:
        if media is MediaType.PDF:
            pdf_document = pymupdf.open(  # type: ignore[no-untyped-call]
                stream=content, filetype="pdf"
            )
            try:
                if pdf_document.needs_pass:
                    raise DocumentParseError("PDF 已加密，无法读取文本")
                page_count = pdf_document.page_count
                if max_pages is not None:
                    page_count = min(page_count, max_pages)
                pages: list[ParsedTextPage] = []
                collected = 0
                for index in range(page_count):
                    text = pdf_document.load_page(index).get_text(  # type: ignore[no-untyped-call]
                        "text"
                    )
                    if max_chars is not None:
                        remaining = max_chars - collected
                        if remaining <= 0:
                            break
                        text = text[:remaining]
                    pages.append(ParsedTextPage(index + 1, text))
                    collected += len(text)
            finally:
                pdf_document.close()  # type: ignore[no-untyped-call]
            if not any(page.text.strip() for page in pages):
                raise DocumentParseError("PDF 中没有可提取文本")
            return tuple(pages)
        if media is MediaType.DOCX:
            docx_document = Document(io.BytesIO(content))
            parts = [paragraph.text for paragraph in docx_document.paragraphs]
            for table in docx_document.tables:
                for row in table.rows:
                    parts.append("\t".join(cell.text for cell in row.cells))
            text = "\n".join(part for part in parts if part.strip())
            if not text.strip():
                raise DocumentParseError("DOCX 中没有可提取文本")
            if max_chars is not None:
                text = text[:max_chars]
            return (ParsedTextPage(None, text),)
        text = content.decode("utf-8-sig")
        if not text.strip():
            raise DocumentParseError("文本文件内容为空")
        if max_chars is not None:
            text = text[:max_chars]
        return (ParsedTextPage(None, text),)
    except DocumentParseError:
        raise
    except Exception as error:
        raise DocumentParseError("文件解析失败，请检查文件是否损坏") from error


class DocumentTextParser:
    def validate(self, filename: str, media_type: str, content: bytes) -> ValidatedUpload:
        return validate_upload(filename, media_type, content)

    def parse(self, media: MediaType, content: bytes) -> tuple[ParsedTextPage, ...]:
        return parse_document(media, content)
