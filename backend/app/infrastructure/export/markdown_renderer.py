"""Markdown 导出渲染。"""

from __future__ import annotations

import re

from app.domain.export import ExportKind, ExportView, ExportViewItem

_MARKDOWN_ESCAPABLE = frozenset("\\`*_[]#|~")
_LINE_START_LIST = re.compile(r"^(\s*)([-+])(\s)")
_LINE_START_ORDERED = re.compile(r"^(\s*\d+)([.)])(\s)")
_BACKTICK_RUN = re.compile(r"`+")


def _escape_inline(text: str) -> str:
    pieces: list[str] = []
    for character in text:
        if character == "&":
            pieces.append("&amp;")
        elif character == "<":
            pieces.append("&lt;")
        elif character == ">":
            pieces.append("&gt;")
        elif character in _MARKDOWN_ESCAPABLE:
            pieces.append("\\" + character)
        else:
            pieces.append(character)
    return "".join(pieces)


def _escape_line(line: str) -> str:
    escaped = _escape_inline(line)
    escaped = _LINE_START_LIST.sub(r"\1\\\2\3", escaped, count=1)
    return _LINE_START_ORDERED.sub(r"\1\\\2\3", escaped, count=1)


def _escape_paragraph(text: str, *, continuation: str = "") -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [_escape_line(line) for line in normalized.split("\n")]
    if len(lines) == 1:
        return lines[0]
    following = [lines[0], *(f"{continuation}{line}" for line in lines[1:])]
    return "  \n".join(following)


def _fence(content: str) -> str:
    normalized = content.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
    longest = max(
        (len(match.group(0)) for match in _BACKTICK_RUN.finditer(normalized)),
        default=0,
    )
    marker = "`" * max(3, longest + 1)
    return f"{marker}\n{normalized}\n{marker}"


def _meta_line(view: ExportView) -> str:
    meta = view.meta
    return (
        f"> {meta.document_subtitle} · 共 {meta.item_count} 题 · 课程："
        f"{_escape_inline(meta.subject_name)} · 难度配比："
        f"{_escape_inline(meta.difficulty_mix)} · {meta.ai_notice} · "
        f"导出日期：{meta.export_date}"
    )


def _item_lines(item: ExportViewItem, *, show_answer: bool) -> list[str]:
    heading = f"## 第 {item.index} 题 · {item.type_label} · {item.difficulty_label}"
    if item.source_label:
        heading += f" · {item.source_label}"
    lines = [heading, ""]
    if item.is_code:
        lines.append(_fence(item.stem))
    else:
        lines.append(_escape_paragraph(item.stem))
    if item.options:
        lines.append("")
        for option in item.options:
            key = _escape_inline(option.key)
            text = _escape_paragraph(option.text, continuation="  ")
            lines.append(f"- {key}. {text}")
    if not show_answer:
        return lines

    lines.append("")
    if item.is_reference:
        lines.append("**参考要点：**")
        lines.append("")
        for point_index, point in enumerate(item.reference_points, start=1):
            text = _escape_paragraph(point, continuation="   ")
            lines.append(f"{point_index}. {text}")
        lines.append("")
        if item.is_code_answer:
            lines.append("**参考代码：**")
            lines.append("")
            lines.append(_fence(item.reference_answer or ""))
        else:
            text = _escape_paragraph(item.reference_answer or "")
            lines.append(f"**参考答案：** {text}")
    else:
        answer_text = _escape_paragraph(item.answer_text or "")
        lines.append(f"**答案：** {answer_text}")
    lines.append("")
    analysis = _escape_paragraph(item.analysis or "")
    lines.append(f"**解析：** {analysis}")
    lines.append("")
    lines.append(f"**考点：** {_escape_inline(' / '.join(item.kp_codes))}")
    return lines


def render_markdown(view: ExportView) -> bytes:
    meta = view.meta
    lines = [f"# {_escape_inline(meta.title)}", "", _meta_line(view), ""]
    show_answer = meta.kind is not ExportKind.QUESTION
    for item in view.items:
        lines.extend(_item_lines(item, show_answer=show_answer))
        lines.append("")
    lines.extend(["---", "", f"{meta.ai_notice} · {meta.foot_note}", ""])
    return "\n".join(lines).encode("utf-8")


__all__ = ["render_markdown"]
