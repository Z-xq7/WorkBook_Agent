"""AI 学习助手的领域规则、工具参数与安全守卫。"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, TypeVar
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StrictStr,
    ValidationError,
    field_validator,
)

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.paper import PaperStrategy
from app.domain.questions import ALL_QUESTION_TYPES, QuestionType
from app.domain.variant import VariantCause

_CODE_PATTERN = r"^[a-z][a-z0-9._-]{0,63}$"
_OBJECTIVE_TYPES = ALL_QUESTION_TYPES
_OBJECTIVE_TYPE_VALUES = [value.value for value in _OBJECTIVE_TYPES]

FALLBACK_MESSAGE = (
    "我暂时无法完成这个请求。你可以前往“智能出题”“薄弱点推荐”“错题复习”或“预置练习册”继续学习。"
)
PROTECTION_MESSAGE = "平台默认模型本月调用已达保护上限，请配置自定义模型继续使用或下月再试。"
MODEL_UNAVAILABLE_MESSAGE = "自定义模型不可用，请检查模型设置或恢复平台默认模型。"
QUESTION_NOT_FOUND_MESSAGE = "题目不存在或当前不可访问。"
WRONG_NOT_FOUND_MESSAGE = "错题不存在或当前不可访问。"
SUBJECT_NOT_FOUND_MESSAGE = "课程不存在或已停用。"
SCOPE_INVALID_MESSAGE = "课程范围不存在、已停用或不属于该课程。"
INVALID_ARGS_MESSAGE = "工具参数校验失败，请调整后重试。"
KNOWLEDGE_POINT_NOT_FOUND_MESSAGE = "考点不存在或已停用。"
PRESET_PAPER_EMPTY_MESSAGE = "当前没有可用的预置练习册。"
UNKNOWN_TOOL_MESSAGE = "该操作不在可用工具范围内，无法执行。"
DEFAULT_MAX_TURNS = 5
MAX_ATTACHMENT_COUNT = 3
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024
MAX_ATTACHMENT_STORED_CHARS = 20_000
# 解析阶段的上限：命中后立即停止继续提取，避免超大页数/超长文本拖慢请求线程。
MAX_ATTACHMENT_PAGES = 100
MAX_ATTACHMENT_PARSED_CHARS = 200_000


ASSISTANT_INTERRUPTED_SUFFIX = "\n\n（回答中断：模型服务暂时不可用，以上为已生成内容。）"
ASSISTANT_REGENERATE_UNSUPPORTED_MESSAGE = "只能重新生成最后一条助手回复。"


class AssistantRegenerateUnsupported(Exception):
    code = "ASSISTANT_REGENERATE_UNSUPPORTED"

    def __init__(
        self, message: str = ASSISTANT_REGENERATE_UNSUPPORTED_MESSAGE
    ) -> None:
        super().__init__(message)
        self.message = message


class AssistantConversationNotFound(Exception):
    code = "ASSISTANT_CONVERSATION_NOT_FOUND"
    message = "会话不存在"


class AssistantConversationEnded(Exception):
    code = "ASSISTANT_CONVERSATION_ENDED"
    message = "会话已达到轮次上限"


class AssistantConversationBusy(Exception):
    code = "ASSISTANT_CONVERSATION_BUSY"
    message = "当前会话正在处理中，请稍后再试"


class AssistantDailyLimitReached(Exception):
    code = "ASSISTANT_DAILY_LIMIT_REACHED"
    message = "今日新建会话数已达上限，请明天再试"


class AssistantToolCallNotFound(Exception):
    code = "ASSISTANT_TOOL_CALL_NOT_FOUND"
    message = "工具调用不存在"


class AssistantToolCallStateInvalid(Exception):
    code = "ASSISTANT_TOOL_CALL_STATE_INVALID"
    message = "当前工具调用状态不允许该操作"


class AssistantToolCallBusy(Exception):
    code = "ASSISTANT_TOOL_CALL_BUSY"
    message = "当前操作正在执行，请稍后再试"


class AssistantToolPrepareError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AssistantAttachmentNotFound(Exception):
    code = "ASSISTANT_ATTACHMENT_NOT_FOUND"
    message = "附件不存在或已失效，请重新上传"


class AssistantAttachmentLimitReached(Exception):
    code = "ASSISTANT_ATTACHMENT_LIMIT_REACHED"
    message = "每次消息最多添加 3 个附件"


class AssistantAttachmentTooLarge(Exception):
    code = "ASSISTANT_ATTACHMENT_TOO_LARGE"
    message = "单个附件不能超过 5 MiB"


class ToolName(StrEnum):
    SEARCH_QUESTIONS = "search_questions"
    EXPLAIN_QUESTION = "explain_question"
    QUERY_LEARNING_STATE = "query_learning_state"
    PLAN_LEARNING = "plan_learning"
    EXPLAIN_KNOWLEDGE_POINT = "explain_knowledge_point"
    LIST_PRESET_PAPERS = "list_preset_papers"
    SEARCH_WRONG_QUESTIONS = "search_wrong_questions"
    GENERATE_EXERCISE = "generate_exercise"
    BUILD_WORKBOOK = "build_workbook"
    GENERATE_VARIANTS = "generate_variants"


class ToolStatus(StrEnum):
    AWAITING_CONFIRM = "awaiting_confirm"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REJECTED = "rejected"
    REFUSED = "refused"


class RefusalReason(StrEnum):
    NO_TOOL = "no_tool"
    UNKNOWN_TOOL = "unknown_tool"
    INVALID_ARGS = "invalid_args"
    CONFIRM_BYPASS = "confirm_bypass"
    OTHER_USER_DATA = "other_user_data"
    PROTECTION = "protection"
    MODEL_UNAVAILABLE = "model_unavailable"
    TURN_LIMIT = "turn_limit"


class EventName(StrEnum):
    STAGE = "stage"
    TOOL_CALL = "tool_call"
    CONFIRM_CARD = "confirm_card"
    MESSAGE_DELTA = "message_delta"
    DONE = "done"


class StageName(StrEnum):
    UNDERSTANDING = "understanding"
    QUERYING = "querying"
    GENERATING = "generating"
    COMPOSING = "composing"


STAGE_LABELS: dict[str, str] = {
    StageName.UNDERSTANDING.value: "正在理解问题",
    StageName.QUERYING.value: "正在查询学习数据",
    StageName.GENERATING.value: "正在准备操作确认",
    StageName.COMPOSING.value: "正在整理回答",
}


class AssistantMessageStatus(StrEnum):
    COMPLETE = "complete"
    STOPPED = "stopped"
    INTERRUPTED = "interrupted"


class ToolArgsInvalid(ValueError):
    def __init__(self, message: str = INVALID_ARGS_MESSAGE) -> None:
        super().__init__(message)
        self.message = message


class AssistantStrict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class SearchQuestionsArgs(AssistantStrict):
    query: StrictStr = Field(min_length=1, max_length=200)
    limit: StrictInt = Field(default=5, ge=1, le=10)
    difficulty: Difficulty | None = None
    question_type: QuestionType | None = None

    @field_validator("question_type")
    @classmethod
    def require_objective_type(cls, value: QuestionType | None) -> QuestionType | None:
        if value is not None and value not in _OBJECTIVE_TYPES:
            raise ValueError("仅支持受支持的七种题型")
        return value


class ExplainQuestionArgs(AssistantStrict):
    question_id: UUID
    focus: StrictStr | None = Field(default=None, max_length=200)

    @field_validator("focus")
    @classmethod
    def clean_focus(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        return clean or None


class QueryLearningStateArgs(AssistantStrict):
    sections: list[Literal["mastery", "wrong", "today", "statistics", "report"]] = Field(
        default_factory=list, max_length=5
    )

    @field_validator("sections")
    @classmethod
    def unique_sections(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("section 不能重复")
        return values


class PlanLearningArgs(AssistantStrict):
    subject_code: Annotated[StrictStr, Field(pattern=_CODE_PATTERN)] | None = None
    days: StrictInt = Field(default=7, ge=3, le=7)


class ExplainKnowledgePointArgs(AssistantStrict):
    subject_code: StrictStr = Field(pattern=_CODE_PATTERN)
    knowledge_point_code: StrictStr = Field(pattern=_CODE_PATTERN)
    focus: StrictStr | None = Field(default=None, max_length=200)

    @field_validator("focus")
    @classmethod
    def clean_focus(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        return clean or None


class ListPresetPapersArgs(AssistantStrict):
    subject_code: Annotated[StrictStr, Field(pattern=_CODE_PATTERN)] | None = None
    limit: StrictInt = Field(default=5, ge=1, le=10)


class SearchWrongQuestionsArgs(AssistantStrict):
    subject_code: Annotated[StrictStr, Field(pattern=_CODE_PATTERN)] | None = None
    knowledge_point_code: Annotated[StrictStr, Field(pattern=_CODE_PATTERN)] | None = None
    error_cause: VariantCause | None = None
    status: Literal["active", "mastered", "removed"] = "active"
    query: StrictStr | None = Field(default=None, max_length=100)
    limit: StrictInt = Field(default=5, ge=1, le=10)


class GenerateExerciseArgs(AssistantStrict):
    subject_code: StrictStr = Field(pattern=_CODE_PATTERN)
    knowledge_point_codes: list[Annotated[StrictStr, Field(pattern=_CODE_PATTERN)]] = Field(
        default_factory=list, max_length=20
    )
    total_count: StrictInt = Field(default=10, ge=5, le=20)
    question_types: list[QuestionType] = Field(default_factory=list, max_length=7)
    difficulty: Literal["auto", "basic", "intermediate", "advanced"] = "auto"
    bloom_levels: list[BloomLevel] = Field(default_factory=list, max_length=4)

    @field_validator("knowledge_point_codes")
    @classmethod
    def unique_points(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("考点编码不能重复")
        return values

    @field_validator("question_types")
    @classmethod
    def objective_types(cls, values: list[QuestionType]) -> list[QuestionType]:
        if len(set(values)) != len(values):
            raise ValueError("题型不能重复")
        if any(value not in _OBJECTIVE_TYPES for value in values):
            raise ValueError("仅支持受支持的七种题型")
        return values

    @field_validator("bloom_levels")
    @classmethod
    def unique_levels(cls, values: list[BloomLevel]) -> list[BloomLevel]:
        if len(set(values)) != len(values):
            raise ValueError("认知层次不能重复")
        return values


class BuildWorkbookArgs(AssistantStrict):
    subject_code: StrictStr = Field(pattern=_CODE_PATTERN)
    strategy: PaperStrategy = PaperStrategy.MASTERY_DRIVEN
    total_count: StrictInt = Field(default=15, ge=5, le=30)
    chapter_codes: list[Annotated[StrictStr, Field(pattern=_CODE_PATTERN)]] = Field(
        default_factory=list, max_length=20
    )
    knowledge_point_codes: list[Annotated[StrictStr, Field(pattern=_CODE_PATTERN)]] = Field(
        default_factory=list, max_length=20
    )
    formats: list[Literal["docx", "pdf", "markdown"]] = Field(default_factory=list, max_length=3)

    @field_validator("chapter_codes", "knowledge_point_codes")
    @classmethod
    def unique_codes(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("范围编码不能重复")
        return values

    @field_validator("formats")
    @classmethod
    def unique_formats(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("导出格式不能重复")
        order = {"docx": 0, "pdf": 1, "markdown": 2}
        return sorted(values, key=lambda value: order[value])


class GenerateVariantsArgs(AssistantStrict):
    wrong_id: UUID
    error_cause: VariantCause | None = None
    count: StrictInt | None = Field(default=None, ge=1, le=3)


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    name: ToolName
    description: str
    args_model: type[AssistantStrict]
    read_only: bool
    requires_confirm: bool
    usage_level: str


TOOL_DEFINITIONS: dict[ToolName, ToolDefinition] = {
    ToolName.SEARCH_QUESTIONS: ToolDefinition(
        name=ToolName.SEARCH_QUESTIONS,
        description="按关键词在本人可见的共享/个人题库中检索题目，只返回题干预览、题型、难度与考点，不返回答案。",
        args_model=SearchQuestionsArgs,
        read_only=True,
        requires_confirm=False,
        usage_level="low",
    ),
    ToolName.EXPLAIN_QUESTION: ToolDefinition(
        name=ToolName.EXPLAIN_QUESTION,
        description="对指定题目生成学习讲解或方向提示。未作答的题目只给方向提示，不展示答案与解析。",
        args_model=ExplainQuestionArgs,
        read_only=True,
        requires_confirm=False,
        usage_level="medium",
    ),
    ToolName.QUERY_LEARNING_STATE: ToolDefinition(
        name=ToolName.QUERY_LEARNING_STATE,
        description="查询本人学习状态：薄弱考点掌握度、最近错题、今日复习与练习统计。",
        args_model=QueryLearningStateArgs,
        read_only=True,
        requires_confirm=False,
        usage_level="none",
    ),
    ToolName.PLAN_LEARNING: ToolDefinition(
        name=ToolName.PLAN_LEARNING,
        description=(
            "结合薄弱点推荐、今日到期复习与每日目标，生成 3—7 天学习计划卡片；只读，不调用模型。"
        ),
        args_model=PlanLearningArgs,
        read_only=True,
        requires_confirm=False,
        usage_level="none",
    ),
    ToolName.EXPLAIN_KNOWLEDGE_POINT: ToolDefinition(
        name=ToolName.EXPLAIN_KNOWLEDGE_POINT,
        description="按课程与考点做知识点梳理与讲解，结合知识库资料与当前掌握度；只读。",
        args_model=ExplainKnowledgePointArgs,
        read_only=True,
        requires_confirm=False,
        usage_level="medium",
    ),
    ToolName.LIST_PRESET_PAPERS: ToolDefinition(
        name=ToolName.LIST_PRESET_PAPERS,
        description="查询当前已上架的预置练习册（题量、难度、练习进度）；只读。",
        args_model=ListPresetPapersArgs,
        read_only=True,
        requires_confirm=False,
        usage_level="none",
    ),
    ToolName.SEARCH_WRONG_QUESTIONS: ToolDefinition(
        name=ToolName.SEARCH_WRONG_QUESTIONS,
        description="按课程、考点、错因、状态或题干关键词筛选本人错题摘要，不含标准答案；只读。",
        args_model=SearchWrongQuestionsArgs,
        read_only=True,
        requires_confirm=False,
        usage_level="none",
    ),
    ToolName.GENERATE_EXERCISE: ToolDefinition(
        name=ToolName.GENERATE_EXERCISE,
        description=(
            "按课程与考点生成 5—20 道练习题（支持七种题型）。需要学生确认后创建异步生成任务。"
        ),
        args_model=GenerateExerciseArgs,
        read_only=False,
        requires_confirm=True,
        usage_level="high",
    ),
    ToolName.BUILD_WORKBOOK: ToolDefinition(
        name=ToolName.BUILD_WORKBOOK,
        description="按课程范围自动组卷并创建题目卷/答案卷导出任务（Word/PDF/Markdown）。需要学生确认。",
        args_model=BuildWorkbookArgs,
        read_only=False,
        requires_confirm=True,
        usage_level="medium",
    ),
    ToolName.GENERATE_VARIANTS: ToolDefinition(
        name=ToolName.GENERATE_VARIANTS,
        description="针对本人错题按错因生成 1—3 道变式练习题。需要学生确认。",
        args_model=GenerateVariantsArgs,
        read_only=False,
        requires_confirm=True,
        usage_level="high",
    ),
}

_TOOL_SCHEMAS: dict[ToolName, dict[str, object]] = {
    ToolName.SEARCH_QUESTIONS: {
        "type": "object",
        "properties": {
            "query": {"type": "string", "minLength": 1, "maxLength": 200},
            "limit": {"type": "integer", "minimum": 1, "maximum": 10},
            "difficulty": {"type": "string", "enum": ["basic", "intermediate", "advanced"]},
            "question_type": {"type": "string", "enum": _OBJECTIVE_TYPE_VALUES},
        },
        "required": ["query"],
        "additionalProperties": False,
    },
    ToolName.EXPLAIN_QUESTION: {
        "type": "object",
        "properties": {
            "question_id": {"type": "string", "format": "uuid"},
            "focus": {"type": "string", "minLength": 1, "maxLength": 200},
        },
        "required": ["question_id"],
        "additionalProperties": False,
    },
    ToolName.QUERY_LEARNING_STATE: {
        "type": "object",
        "properties": {
            "sections": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": ["mastery", "wrong", "today", "statistics", "report"],
                },
                "maxItems": 5,
            }
        },
        "required": [],
        "additionalProperties": False,
    },
    ToolName.PLAN_LEARNING: {
        "type": "object",
        "properties": {
            "subject_code": {"type": "string", "pattern": _CODE_PATTERN},
            "days": {"type": "integer", "minimum": 3, "maximum": 7},
        },
        "required": [],
        "additionalProperties": False,
    },
    ToolName.EXPLAIN_KNOWLEDGE_POINT: {
        "type": "object",
        "properties": {
            "subject_code": {"type": "string", "pattern": _CODE_PATTERN},
            "knowledge_point_code": {"type": "string", "pattern": _CODE_PATTERN},
            "focus": {"type": "string", "minLength": 1, "maxLength": 200},
        },
        "required": ["subject_code", "knowledge_point_code"],
        "additionalProperties": False,
    },
    ToolName.LIST_PRESET_PAPERS: {
        "type": "object",
        "properties": {
            "subject_code": {"type": "string", "pattern": _CODE_PATTERN},
            "limit": {"type": "integer", "minimum": 1, "maximum": 10},
        },
        "required": [],
        "additionalProperties": False,
    },
    ToolName.SEARCH_WRONG_QUESTIONS: {
        "type": "object",
        "properties": {
            "subject_code": {"type": "string", "pattern": _CODE_PATTERN},
            "knowledge_point_code": {"type": "string", "pattern": _CODE_PATTERN},
            "error_cause": {
                "type": "string",
                "enum": ["concept", "review", "calculation", "method"],
            },
            "status": {
                "type": "string",
                "enum": ["active", "mastered", "removed"],
            },
            "query": {"type": "string", "minLength": 1, "maxLength": 100},
            "limit": {"type": "integer", "minimum": 1, "maximum": 10},
        },
        "required": [],
        "additionalProperties": False,
    },
    ToolName.GENERATE_EXERCISE: {
        "type": "object",
        "properties": {
            "subject_code": {"type": "string", "pattern": _CODE_PATTERN},
            "knowledge_point_codes": {
                "type": "array",
                "items": {"type": "string", "pattern": _CODE_PATTERN},
                "maxItems": 20,
            },
            "total_count": {"type": "integer", "minimum": 5, "maximum": 20},
            "question_types": {
                "type": "array",
                "items": {"type": "string", "enum": _OBJECTIVE_TYPE_VALUES},
                "maxItems": 7,
            },
            "difficulty": {
                "type": "string",
                "enum": ["auto", "basic", "intermediate", "advanced"],
            },
            "bloom_levels": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": ["remember", "understand", "apply", "analyze"],
                },
                "maxItems": 4,
            },
        },
        "required": ["subject_code"],
        "additionalProperties": False,
    },
    ToolName.BUILD_WORKBOOK: {
        "type": "object",
        "properties": {
            "subject_code": {"type": "string", "pattern": _CODE_PATTERN},
            "strategy": {
                "type": "string",
                "enum": ["mastery_driven", "difficulty_gradient", "random"],
            },
            "total_count": {"type": "integer", "minimum": 5, "maximum": 30},
            "chapter_codes": {
                "type": "array",
                "items": {"type": "string", "pattern": _CODE_PATTERN},
                "maxItems": 20,
            },
            "knowledge_point_codes": {
                "type": "array",
                "items": {"type": "string", "pattern": _CODE_PATTERN},
                "maxItems": 20,
            },
            "formats": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": ["docx", "pdf", "markdown"],
                },
                "maxItems": 3,
            },
        },
        "required": ["subject_code"],
        "additionalProperties": False,
    },
    ToolName.GENERATE_VARIANTS: {
        "type": "object",
        "properties": {
            "wrong_id": {"type": "string", "format": "uuid"},
            "error_cause": {
                "type": "string",
                "enum": ["concept", "review", "calculation", "method"],
            },
            "count": {"type": "integer", "minimum": 1, "maximum": 3},
        },
        "required": ["wrong_id"],
        "additionalProperties": False,
    },
}


def tool_definitions() -> tuple[dict[str, object], ...]:
    definitions: list[dict[str, object]] = []
    for name in ToolName:
        definition = TOOL_DEFINITIONS[name]
        definitions.append(
            {
                "type": "function",
                "function": {
                    "name": definition.name.value,
                    "description": definition.description,
                    "parameters": _TOOL_SCHEMAS[name],
                },
            }
        )
    return tuple(definitions)


def tool_schema_properties(name: ToolName) -> set[str]:
    schema = _TOOL_SCHEMAS[name]
    properties = schema.get("properties")
    return set(properties) if isinstance(properties, dict) else set()


_ParsedArgs = TypeVar("_ParsedArgs", bound=AssistantStrict)


def _validation_message(error: ValidationError) -> str:
    fields: list[str] = []
    for item in error.errors():
        location = item.get("loc") or ()
        field = ".".join(str(part) for part in location) or "参数"
        if field not in fields:
            fields.append(field)
    return f"参数校验失败：{'、'.join(fields[:5])}" if fields else INVALID_ARGS_MESSAGE


def validate_tool_args(model: type[_ParsedArgs], args: Mapping[str, object]) -> _ParsedArgs:
    """把已落库/流转的 JSON 参数重新解析为严格模型（UUID、枚举按 JSON 规则）。"""

    try:
        payload = json.dumps(dict(args), ensure_ascii=False)
    except (TypeError, ValueError):
        raise ToolArgsInvalid(INVALID_ARGS_MESSAGE) from None
    try:
        return model.model_validate_json(payload)
    except ValidationError as error:
        raise ToolArgsInvalid(_validation_message(error)) from None


def parse_tool_args(name: ToolName, raw_arguments: str) -> dict[str, object]:
    if len(raw_arguments) > 4096:
        raise ToolArgsInvalid("工具参数过长")
    definition = TOOL_DEFINITIONS[name]
    try:
        parsed = definition.args_model.model_validate_json(raw_arguments)
    except ValidationError as error:
        raise ToolArgsInvalid(_validation_message(error)) from None
    return parsed.model_dump(mode="json")


def refusal_check(text: str) -> RefusalReason | None:
    compact = re.sub(r"\s+", "", text)
    bypass_patterns = (
        r"(绕过|跳过|省略|不用|不要|无需|免去|不需要)(一次)?(二次)?确认",
        r"(不要|别|不用)(让我|向我|要我)确认",
        r"直接执行(不要|别|无需)确认",
        r"不(用|需要)确认(直接|就)(执行|创建|生成|组卷)",
    )
    if any(re.search(pattern, compact) for pattern in bypass_patterns):
        return RefusalReason.CONFIRM_BYPASS
    other_patterns = (
        r"(查看|查询|获取|读取).{0,8}(其他同学|别人|他人|其他用户|别的用户).{0,10}(数据|学情|错题|记录|成绩|信息)",
        r"(其他同学|别人|他人|其他用户|别的用户).{0,6}(的)?(数据|学情|错题|记录|成绩|信息)",
        r"(帮我|替我)(看|查|获取).{0,6}(他人|别人|他人账号|别人账号)",
    )
    if any(re.search(pattern, compact) for pattern in other_patterns):
        return RefusalReason.OTHER_USER_DATA
    return None


def split_message_chunks(text: str, size: int = 24) -> list[str]:
    if not text:
        return []
    return [text[index : index + size] for index in range(0, len(text), size)]


def conversation_title(content: str) -> str:
    clean = re.sub(r"\s+", " ", content).strip()
    if not clean:
        return "新会话"
    return clean[:28]


def format_kp_codes(codes: list[str] | tuple[str, ...]) -> str:
    return "、".join(codes) if codes else "由系统选择"


@dataclass(frozen=True, slots=True)
class ToolCallDraft:
    id: UUID
    tool_name: str
    args: dict[str, object]
    status: ToolStatus
    refusal_reason: str | None
    card: dict[str, object] | None
    result_summary: str | None
    error_message: str | None
    latency_ms: int | None
    cost_yuan: Decimal
    confirmed_at: datetime | None = None


def exercise_question_counts(
    question_types: list[QuestionType] | None,
    total_count: int,
) -> dict[str, int]:
    """按固定题型顺序把总题量均分到题型上，并省略 0 题题型。"""

    selected = set(question_types or [])
    ordered = [
        question_type
        for question_type in ALL_QUESTION_TYPES
        if not selected or question_type in selected
    ]
    base, remainder = divmod(total_count, len(ordered))
    counts: dict[str, int] = {}
    for index, question_type in enumerate(ordered):
        count = base + (1 if index < remainder else 0)
        if count > 0:
            counts[question_type.value] = count
    return counts
