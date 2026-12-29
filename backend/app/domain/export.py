"""练习册导出的纯规则：快照校验、双卷视图、答案文本与文件名。

本模块不访问数据库、不调用模型，也不依赖渲染框架。
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from enum import StrEnum
from typing import Any
from uuid import UUID

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.preset import OBJECTIVE_QUESTION_TYPES
from app.domain.questions import QUESTION_TYPE_LABELS, QuestionType

AI_NOTICE = "AI 生成，仅供练习参考"
DEFAULT_SUBJECT_NAME = "练习册"
EXPORT_DATE_FORMAT = "%Y-%m-%d"
MAX_SUBJECT_FILENAME_LENGTH = 40
DIFFICULTY_LABELS: dict[str, str] = {
    Difficulty.BASIC.value: "基础",
    Difficulty.INTERMEDIATE.value: "提高",
    Difficulty.ADVANCED.value: "综合",
}
PAPER_SOURCE_LABELS: dict[str, str] = {
    "preset": "预置题",
    "personal_weak": "个人薄弱题",
}
EXPORT_KIND_LABELS: dict[str, str] = {
    "question": "题目卷",
    "answer": "答案卷",
    "wrong": "错题集",
}
EXPORT_DOCUMENT_SUBTITLES: dict[str, str] = {
    "question": "题目卷（请在作答区作答）",
    "answer": "答案卷（含答案与解析）",
    "wrong": "错题集（含答案与解析）",
}
EXPORT_FOOT_NOTES: dict[str, str] = {
    "question": "题目卷与答案卷题号严格对应",
    "answer": "题目卷与答案卷题号严格对应",
    "wrong": "错题集按错题最近答错时间排序",
}
EXPORT_FORMAT_LABELS: dict[str, str] = {
    "docx": "Word",
    "pdf": "PDF",
    "markdown": "Markdown",
}
_EXPORT_ITEM_OPTION_KEYS = frozenset(
    {QuestionType.SINGLE_CHOICE.value, QuestionType.MULTIPLE_CHOICE.value}
)
_BLANK_QUESTION_TYPES = frozenset(
    {QuestionType.FILL_BLANK.value, QuestionType.CODE_FILL.value}
)
_FILENAME_INVALID = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]+')
_ALLOWED_DIFFICULTIES = frozenset(level.value for level in Difficulty)
_ALLOWED_BLOOMS = frozenset(level.value for level in BloomLevel)


class ExportKind(StrEnum):
    QUESTION = "question"
    ANSWER = "answer"
    WRONG = "wrong"


class ExportFormat(StrEnum):
    DOCX = "docx"
    PDF = "pdf"
    MARKDOWN = "markdown"

    @property
    def extension(self) -> str:
        return "md" if self is ExportFormat.MARKDOWN else self.value


class ExportSource(StrEnum):
    PRESET_PAPER = "preset_paper"
    EXERCISE = "exercise"
    WRONG_QUESTIONS = "wrong_questions"


DEFAULT_EXPORT_FORMATS: tuple[ExportFormat, ...] = (ExportFormat.PDF,)


class ExportSnapshotInvalid(ValueError):
    """快照内容不可渲染。"""


def normalize_formats(values: Sequence[str] | None) -> tuple[ExportFormat, ...]:
    if values is None:
        return DEFAULT_EXPORT_FORMATS
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise ValueError("导出格式格式无效")
    if not values:
        raise ValueError("请至少选择一种导出格式")
    selected: set[ExportFormat] = set()
    for raw in values:
        try:
            selected.add(ExportFormat(raw))
        except (TypeError, ValueError):
            raise ValueError("导出格式仅支持 docx、pdf 与 markdown") from None
    return tuple(fmt for fmt in ExportFormat if fmt in selected)


def normalize_source(value: object) -> ExportSource:
    try:
        return ExportSource(str(value))
    except ValueError:
        raise ValueError("导出来源仅支持 preset_paper、exercise 与 wrong_questions") from None


def kinds_for_source(source: str) -> tuple[ExportKind, ...]:
    if source == ExportSource.WRONG_QUESTIONS.value:
        return (ExportKind.WRONG,)
    return (ExportKind.QUESTION, ExportKind.ANSWER)


def expected_file_count(source: str, format_count: int) -> int:
    return len(kinds_for_source(source)) * format_count


def sanitize_export_text(value: object, *, field: str = "文本") -> str:
    if not isinstance(value, str):
        raise ExportSnapshotInvalid(f"{field}必须是文本")
    normalized = value.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = "".join(
        character
        for character in normalized
        if character in "\n\t" or unicodedata.category(character) != "Cc"
    )
    return cleaned.strip()


def _required_text(value: object, field: str) -> str:
    cleaned = sanitize_export_text(value, field=field)
    if not cleaned:
        raise ExportSnapshotInvalid(f"{field}不能为空")
    return cleaned


def _normalize_codes(values: object, primary: object) -> tuple[tuple[str, ...], str]:
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        raise ExportSnapshotInvalid("关联考点必须是列表")
    primary_code = _required_text(primary, "主考点编号")
    codes: list[str] = [primary_code]
    for raw in values:
        if not isinstance(raw, str):
            raise ExportSnapshotInvalid("考点编号必须是文本")
        cleaned = sanitize_export_text(raw, field="考点编号")
        if cleaned and cleaned not in codes:
            codes.append(cleaned)
    return tuple(codes), primary_code


@dataclass(frozen=True, slots=True)
class ExportOption:
    key: str
    text: str

    def to_dict(self) -> dict[str, str]:
        return {"key": self.key, "text": self.text}


@dataclass(frozen=True, slots=True)
class ExportItemSnapshot:
    seq: int
    question_id: UUID
    paper_source: str | None
    type: str
    stem: str
    options: tuple[ExportOption, ...]
    answer: dict[str, object]
    analysis: str
    difficulty: str
    bloom_level: str
    knowledge_point_codes: tuple[str, ...]
    primary_knowledge_point_code: str

    def to_dict(self) -> dict[str, object]:
        return {
            "seq": self.seq,
            "question_id": str(self.question_id),
            "paper_source": self.paper_source,
            "type": self.type,
            "stem": self.stem,
            "options": [option.to_dict() for option in self.options],
            "answer": deepcopy(self.answer),
            "analysis": self.analysis,
            "difficulty": self.difficulty,
            "bloom_level": self.bloom_level,
            "knowledge_point_codes": list(self.knowledge_point_codes),
            "primary_knowledge_point_code": self.primary_knowledge_point_code,
        }


@dataclass(frozen=True, slots=True)
class ExportSnapshot:
    title: str
    subject_name: str
    source: str
    source_id: UUID | None
    replaced_count: int
    difficulty_mix: str
    items: tuple[ExportItemSnapshot, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "title": self.title,
            "subject_name": self.subject_name,
            "source": self.source,
            "source_id": None if self.source_id is None else str(self.source_id),
            "replaced_count": self.replaced_count,
            "difficulty_mix": self.difficulty_mix,
            "items": [item.to_dict() for item in self.items],
        }


@dataclass(frozen=True, slots=True)
class ExportOptionView:
    key: str
    text: str


@dataclass(frozen=True, slots=True)
class ExportViewItem:
    index: int
    type: str
    type_label: str
    difficulty_label: str
    source_label: str | None
    is_code: bool
    stem: str
    options: tuple[ExportOptionView, ...]
    answer_text: str | None
    analysis: str | None
    kp_codes: tuple[str, ...]
    is_reference: bool = False
    is_code_answer: bool = False
    reference_points: tuple[str, ...] = ()
    reference_answer: str | None = None


@dataclass(frozen=True, slots=True)
class ExportMetaView:
    title: str
    subject_name: str
    difficulty_mix: str
    item_count: int
    ai_notice: str
    export_date: str
    kind: ExportKind
    kind_label: str
    document_subtitle: str
    foot_note: str

    @property
    def is_answer(self) -> bool:
        return self.kind is not ExportKind.QUESTION


@dataclass(frozen=True, slots=True)
class ExportView:
    meta: ExportMetaView
    items: tuple[ExportViewItem, ...]


def _validate_options(raw: object, question_type: str) -> tuple[ExportOption, ...]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise ExportSnapshotInvalid("选项必须是列表")
    options: list[ExportOption] = []
    keys: set[str] = set()
    for option in raw:
        if not isinstance(option, Mapping):
            raise ExportSnapshotInvalid("选项结构无效")
        key = _required_text(option.get("key"), "选项键")
        text = _required_text(option.get("text"), "选项内容")
        if key in keys:
            raise ExportSnapshotInvalid("选项键重复")
        keys.add(key)
        options.append(ExportOption(key=key, text=text))
    if question_type in _EXPORT_ITEM_OPTION_KEYS and len(options) < 2:
        raise ExportSnapshotInvalid("选择题至少需要两个选项")
    if question_type == QuestionType.JUDGE.value:
        if options and [option.key for option in options] not in (
            ["正确", "错误"],
            ["T", "F"],
        ):
            raise ExportSnapshotInvalid("判断题选项结构无效")
    elif question_type not in _EXPORT_ITEM_OPTION_KEYS and options:
        raise ExportSnapshotInvalid("该题型不应包含选项")
    return tuple(options)


def _validate_answer(
    raw: object,
    question_type: str,
    options: tuple[ExportOption, ...],
) -> dict[str, object]:
    if not isinstance(raw, Mapping):
        raise ExportSnapshotInvalid("答案结构无效")
    if question_type in _EXPORT_ITEM_OPTION_KEYS:
        keys_raw = raw.get("correct_keys")
        if not isinstance(keys_raw, Sequence) or isinstance(keys_raw, (str, bytes)):
            raise ExportSnapshotInvalid("选择题答案结构无效")
        option_keys = {option.key for option in options}
        keys: list[str] = []
        for raw_key in keys_raw:
            key = _required_text(raw_key, "选项答案")
            if key not in option_keys:
                raise ExportSnapshotInvalid("答案选项不存在")
            if key not in keys:
                keys.append(key)
        if not keys:
            raise ExportSnapshotInvalid("选择题答案不能为空")
        if question_type == QuestionType.SINGLE_CHOICE.value and len(keys) != 1:
            raise ExportSnapshotInvalid("单选题只能有一个正确选项")
        return {"correct_keys": keys}
    if question_type == QuestionType.JUDGE.value:
        judge_value = raw.get("judge_value")
        if not isinstance(judge_value, bool):
            raise ExportSnapshotInvalid("判断题答案必须是布尔值")
        return {"judge_value": judge_value}
    if question_type in {
        QuestionType.SHORT_ANSWER.value,
        QuestionType.CODING.value,
    }:
        points_raw = raw.get("reference_points")
        if not isinstance(points_raw, Sequence) or isinstance(
            points_raw, (str, bytes)
        ):
            raise ExportSnapshotInvalid("参考评分题答案缺少参考要点")
        points: list[str] = []
        for value in points_raw:
            cleaned = _required_text(value, "参考要点")
            if cleaned not in points:
                points.append(cleaned)
        if not 3 <= len(points) <= 5:
            raise ExportSnapshotInvalid("参考评分题必须包含三到五条参考要点")
        reference_answer = _required_text(raw.get("reference_answer"), "参考答案")
        if len(reference_answer) > 6000:
            raise ExportSnapshotInvalid("参考答案文本过长")
        return {
            "reference_points": points,
            "reference_answer": reference_answer,
        }
    blanks_raw = raw.get("blank_answers")
    if not isinstance(blanks_raw, Sequence) or isinstance(blanks_raw, (str, bytes)):
        raise ExportSnapshotInvalid("填空题答案结构无效")
    blanks: list[list[str]] = []
    for group in blanks_raw:
        if not isinstance(group, Sequence) or isinstance(group, (str, bytes)):
            raise ExportSnapshotInvalid("填空题答案结构无效")
        equivalents: list[str] = []
        for item in group:
            cleaned = _required_text(item, "填空答案")
            if cleaned not in equivalents:
                equivalents.append(cleaned)
        if not equivalents:
            raise ExportSnapshotInvalid("填空题每空至少需要一个答案")
        blanks.append(equivalents)
    if not blanks:
        raise ExportSnapshotInvalid("填空题答案不能为空")
    return {"blank_answers": blanks}


def build_item_snapshot(
    *,
    seq: int,
    question_id: UUID,
    paper_source: object,
    question_type: object,
    stem: object,
    options: object,
    answer: object,
    analysis: object,
    difficulty: object,
    bloom_level: object,
    knowledge_point_codes: object,
    primary_knowledge_point_code: object,
) -> ExportItemSnapshot:
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
        raise ExportSnapshotInvalid("题号必须从 1 开始")
    raw_type = str(question_type)
    if raw_type not in OBJECTIVE_QUESTION_TYPES:
        raise ExportSnapshotInvalid("不支持的导出题型")
    normalized_options = _validate_options(options, raw_type)
    normalized_answer = _validate_answer(answer, raw_type, normalized_options)
    raw_difficulty = str(difficulty)
    if raw_difficulty not in _ALLOWED_DIFFICULTIES:
        raise ExportSnapshotInvalid("难度值无效")
    raw_bloom = str(bloom_level)
    if raw_bloom not in _ALLOWED_BLOOMS:
        raise ExportSnapshotInvalid("认知层次无效")
    codes, primary_code = _normalize_codes(
        knowledge_point_codes, primary_knowledge_point_code
    )
    source = str(paper_source) if paper_source is not None else None
    if source not in PAPER_SOURCE_LABELS:
        source = None
    if not isinstance(question_id, UUID):
        raise ExportSnapshotInvalid("题目标识无效")
    return ExportItemSnapshot(
        seq=seq,
        question_id=question_id,
        paper_source=source,
        type=raw_type,
        stem=_required_text(stem, "题干"),
        options=normalized_options,
        answer=normalized_answer,
        analysis=_required_text(analysis, "解析"),
        difficulty=raw_difficulty,
        bloom_level=raw_bloom,
        knowledge_point_codes=codes,
        primary_knowledge_point_code=primary_code,
    )


def parse_export_snapshot(raw: object) -> ExportSnapshot:
    if not isinstance(raw, Mapping):
        raise ExportSnapshotInvalid("导出快照结构无效")
    items_raw = raw.get("items")
    if not isinstance(items_raw, Sequence) or isinstance(items_raw, (str, bytes)):
        raise ExportSnapshotInvalid("导出快照题目列表无效")
    if not items_raw:
        raise ExportSnapshotInvalid("导出快照不能为空")
    try:
        source = ExportSource(str(raw.get("source")))
    except ValueError:
        raise ExportSnapshotInvalid("导出快照来源无效") from None
    raw_source_id = raw.get("source_id")
    if source is ExportSource.WRONG_QUESTIONS:
        if raw_source_id is not None:
            raise ExportSnapshotInvalid("导出快照来源无效")
        source_id: UUID | None = None
    else:
        if raw_source_id is None:
            raise ExportSnapshotInvalid("导出快照来源无效")
        try:
            source_id = UUID(str(raw_source_id))
        except ValueError:
            raise ExportSnapshotInvalid("导出快照来源无效") from None
    replaced_count = raw.get("replaced_count", 0)
    if (
        isinstance(replaced_count, bool)
        or not isinstance(replaced_count, int)
        or replaced_count < 0
    ):
        raise ExportSnapshotInvalid("替换数无效")
    items: list[ExportItemSnapshot] = []
    for item in items_raw:
        if not isinstance(item, Mapping):
            raise ExportSnapshotInvalid("题目快照结构无效")
        try:
            question_id = UUID(str(item.get("question_id")))
        except ValueError:
            raise ExportSnapshotInvalid("题目标识无效") from None
        items.append(
            build_item_snapshot(
                seq=item.get("seq"),  # type: ignore[arg-type]
                question_id=question_id,
                paper_source=item.get("paper_source"),
                question_type=item.get("type"),
                stem=item.get("stem"),
                options=item.get("options"),
                answer=item.get("answer"),
                analysis=item.get("analysis"),
                difficulty=item.get("difficulty"),
                bloom_level=item.get("bloom_level"),
                knowledge_point_codes=item.get("knowledge_point_codes"),
                primary_knowledge_point_code=item.get(
                    "primary_knowledge_point_code"
                ),
            )
        )
    ordered = tuple(sorted(items, key=lambda item: item.seq))
    return ExportSnapshot(
        title=_required_text(raw.get("title"), "标题"),
        subject_name=_required_text(raw.get("subject_name"), "课程名"),
        source=source.value,
        source_id=source_id,
        replaced_count=replaced_count,
        difficulty_mix=_required_text(raw.get("difficulty_mix"), "难度配比"),
        items=ordered,
    )


def format_answer_text(item: ExportItemSnapshot) -> str:
    if item.type in _EXPORT_ITEM_OPTION_KEYS:
        keys = item.answer.get("correct_keys")
        if isinstance(keys, list):
            return "、".join(str(key) for key in keys)
        return ""
    if item.type == QuestionType.JUDGE.value:
        return "正确" if item.answer.get("judge_value") is True else "错误"
    if item.type in _BLANK_QUESTION_TYPES:
        blanks = item.answer.get("blank_answers")
        if not isinstance(blanks, list):
            return ""
        parts: list[str] = []
        for index, group in enumerate(blanks, start=1):
            if isinstance(group, list):
                parts.append(
                    f"第 {index} 空：" + " / ".join(str(value) for value in group)
                )
        return "；".join(parts)
    if item.type in {
        QuestionType.SHORT_ANSWER.value,
        QuestionType.CODING.value,
    }:
        value = item.answer.get("reference_answer")
        return value if isinstance(value, str) else ""
    return ""


def build_export_view(
    snapshot: ExportSnapshot,
    kind: ExportKind,
    export_date: str,
) -> ExportView:
    ordered = sorted(snapshot.items, key=lambda item: item.seq)
    answer = kind is not ExportKind.QUESTION
    items: list[ExportViewItem] = []
    for index, item in enumerate(ordered, start=1):
        type_enum = QuestionType(item.type)
        is_reference = type_enum in {
            QuestionType.SHORT_ANSWER,
            QuestionType.CODING,
        }
        reference_points: tuple[str, ...] = ()
        reference_answer: str | None = None
        if answer and is_reference:
            raw_points = item.answer.get("reference_points")
            if isinstance(raw_points, list):
                reference_points = tuple(str(value) for value in raw_points)
            raw_answer = item.answer.get("reference_answer")
            if isinstance(raw_answer, str):
                reference_answer = raw_answer
        items.append(
            ExportViewItem(
                index=index,
                type=item.type,
                type_label=QUESTION_TYPE_LABELS.get(item.type, item.type),
                difficulty_label=DIFFICULTY_LABELS.get(item.difficulty, item.difficulty),
                source_label=(
                    PAPER_SOURCE_LABELS.get(item.paper_source)
                    if item.paper_source is not None
                    else None
                ),
                is_code=type_enum in {QuestionType.CODE_FILL, QuestionType.CODING},
                stem=item.stem,
                options=tuple(
                    ExportOptionView(key=option.key, text=option.text)
                    for option in item.options
                ),
                answer_text=(
                    format_answer_text(item)
                    if answer and not is_reference
                    else None
                ),
                analysis=item.analysis if answer else None,
                kp_codes=item.knowledge_point_codes if answer else (),
                is_reference=is_reference,
                is_code_answer=type_enum is QuestionType.CODING,
                reference_points=reference_points,
                reference_answer=reference_answer,
            )
        )
    meta = ExportMetaView(
        title=snapshot.title,
        subject_name=snapshot.subject_name,
        difficulty_mix=snapshot.difficulty_mix,
        item_count=len(items),
        ai_notice=AI_NOTICE,
        export_date=export_date,
        kind=kind,
        kind_label=EXPORT_KIND_LABELS[kind.value],
        document_subtitle=EXPORT_DOCUMENT_SUBTITLES[kind.value],
        foot_note=EXPORT_FOOT_NOTES[kind.value],
    )
    return ExportView(meta=meta, items=tuple(items))


def format_ratio_mix(ratio: Mapping[Any, int]) -> str:
    parts: list[str] = []
    for difficulty in Difficulty:
        value = ratio.get(difficulty, ratio.get(difficulty.value, 0))
        parts.append(
            f"{DIFFICULTY_LABELS[difficulty.value]} {int(value)}%"
        )
    return " / ".join(parts)


def format_difficulty_counts(counts: Mapping[Any, int]) -> str:
    parts: list[str] = []
    for difficulty in Difficulty:
        value = int(counts.get(difficulty, counts.get(difficulty.value, 0)))
        parts.append(f"{DIFFICULTY_LABELS[difficulty.value]} {value} 题")
    return " / ".join(parts)


def sanitize_filename_part(value: str, *, max_length: int) -> str:
    cleaned = _FILENAME_INVALID.sub("_", value)
    cleaned = " ".join(cleaned.split()).strip(" ._")
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(" ._")
    return cleaned or DEFAULT_SUBJECT_NAME


def build_export_filename(
    *,
    kind: ExportKind,
    subject_name: str,
    export_date: str,
    workbook_id: UUID,
    fmt: ExportFormat,
) -> str:
    kind_label = EXPORT_KIND_LABELS[kind.value]
    subject = sanitize_filename_part(
        subject_name, max_length=MAX_SUBJECT_FILENAME_LENGTH
    )
    return (
        f"{kind_label}_{subject}_{export_date}_{workbook_id.hex[:8]}.{fmt.extension}"
    )


def export_storage_key(
    *,
    user_id: UUID,
    workbook_id: UUID,
    kind: ExportKind,
    fmt: ExportFormat,
) -> str:
    return f"exports/{user_id}/{workbook_id}/{kind.value}.{fmt.extension}"
