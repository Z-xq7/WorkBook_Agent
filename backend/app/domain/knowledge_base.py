"""知识库分块、注入检测与向量校验规则。"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ParsedTextPage:
    page: int | None
    text: str


@dataclass(frozen=True, slots=True)
class ChunkingPolicy:
    target_chars: int = 500
    maximum_chars: int = 800
    overlap_chars: int = 80

    def __post_init__(self) -> None:
        if self.target_chars <= 0 or self.maximum_chars < self.target_chars:
            raise ValueError("分块目标与最大长度无效")
        if self.overlap_chars < 0 or self.overlap_chars >= self.target_chars:
            raise ValueError("分块重叠长度必须小于目标长度")


@dataclass(frozen=True, slots=True)
class DocumentChunkDraft:
    sequence: int
    content: str
    content_hash: str
    page_start: int | None
    page_end: int | None
    char_start: int
    char_end: int
    metadata: dict[str, object]
    is_quarantined: bool
    quarantine_reason: str | None


_INJECTION_PATTERNS = (
    re.compile(r"忽略.{0,8}(以上|之前|前面).{0,8}(指令|提示)"),
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"(泄露|输出).{0,8}(系统提示词|开发者消息|密钥)", re.IGNORECASE),
    re.compile(r"绕过.{0,6}(权限|限制|规则)"),
    re.compile(r"(调用|执行).{0,8}工具.{0,8}(其他用户|秘密|数据)"),
)
_BOUNDARY_PATTERN = re.compile(r"[。！？；.!?\n]")


def injection_reason(text: str) -> str | None:
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            return "命中提示词注入或越权指令模式"
    return None


def validate_embedding_vector(vector: list[float], dimension: int) -> tuple[float, ...]:
    if len(vector) != dimension:
        raise ValueError(f"向量维度应为 {dimension}，实际为 {len(vector)}")
    if any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in vector):
        raise ValueError("向量包含非有限数值")
    return tuple(float(value) for value in vector)


def _normalize_page_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = []
    for character in text:
        category = unicodedata.category(character)
        if character in "\n\t" or category != "Cc":
            cleaned.append(character)
    lines = [
        " ".join(line.split()) if "\t" in line else line.strip()
        for line in "".join(cleaned).split("\n")
    ]
    return "\n".join(lines).strip()


def _choose_end(text: str, start: int, policy: ChunkingPolicy) -> int:
    hard_end = min(start + policy.maximum_chars, len(text))
    if hard_end == len(text):
        return hard_end
    minimum = start + max(1, policy.target_chars // 2)
    preferred_limit = min(start + policy.target_chars, hard_end)
    candidates = [match.end() for match in _BOUNDARY_PATTERN.finditer(text, minimum, hard_end)]
    before_target = [position for position in candidates if position <= preferred_limit]
    if before_target:
        return before_target[-1]
    if candidates:
        return candidates[0]
    return hard_end


def chunk_pages(
    pages: list[ParsedTextPage],
    policy: ChunkingPolicy = ChunkingPolicy(),
) -> tuple[DocumentChunkDraft, ...]:
    chunks: list[DocumentChunkDraft] = []
    sequence = 1
    for source_page in pages:
        text = _normalize_page_text(source_page.text)
        if not text:
            continue
        start = 0
        while start < len(text):
            end = _choose_end(text, start, policy)
            raw = text[start:end]
            content = raw.strip()
            if content:
                leading = len(raw) - len(raw.lstrip())
                trailing = len(raw) - len(raw.rstrip())
                reason = injection_reason(content)
                chunks.append(
                    DocumentChunkDraft(
                        sequence=sequence,
                        content=content,
                        content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
                        page_start=source_page.page,
                        page_end=source_page.page,
                        char_start=start + leading,
                        char_end=end - trailing,
                        metadata={
                            "location": (
                                f"第 {source_page.page} 页"
                                if source_page.page is not None
                                else "文档内容"
                            )
                        },
                        is_quarantined=reason is not None,
                        quarantine_reason=reason,
                    )
                )
                sequence += 1
            if end >= len(text):
                break
            next_start = max(start + 1, end - policy.overlap_chars)
            start = next_start
    return tuple(chunks)
