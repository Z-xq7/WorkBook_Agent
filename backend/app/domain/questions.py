"""题目领域枚举、模型输出 Schema、评分卡与纯规则。"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.knowledge import BloomLevel, Difficulty, normalize_knowledge_code

SCORECARD_WEIGHTS = (0.45, 0.30, 0.25)


class QuestionType(StrEnum):
    SINGLE_CHOICE = "single_choice"
    MULTIPLE_CHOICE = "multiple_choice"
    JUDGE = "judge"
    FILL_BLANK = "fill_blank"
    CODE_FILL = "code_fill"
    SHORT_ANSWER = "short_answer"
    CODING = "coding"


ALL_QUESTION_TYPES: tuple[QuestionType, ...] = (
    QuestionType.SINGLE_CHOICE,
    QuestionType.MULTIPLE_CHOICE,
    QuestionType.JUDGE,
    QuestionType.FILL_BLANK,
    QuestionType.CODE_FILL,
    QuestionType.SHORT_ANSWER,
    QuestionType.CODING,
)
REFERENCE_QUESTION_TYPES: frozenset[QuestionType] = frozenset(
    {QuestionType.SHORT_ANSWER, QuestionType.CODING}
)
REFERENCE_QUESTION_TYPE_VALUES: tuple[str, ...] = tuple(
    question_type.value
    for question_type in ALL_QUESTION_TYPES
    if question_type in REFERENCE_QUESTION_TYPES
)
QUESTION_TYPE_LABELS: dict[str, str] = {
    QuestionType.SINGLE_CHOICE.value: "单选题",
    QuestionType.MULTIPLE_CHOICE.value: "多选题",
    QuestionType.JUDGE.value: "判断题",
    QuestionType.FILL_BLANK.value: "填空题",
    QuestionType.CODE_FILL.value: "代码填空题",
    QuestionType.SHORT_ANSWER.value: "简答题",
    QuestionType.CODING.value: "代码编写题",
}
MAX_REFERENCE_ANSWER_LENGTH = 6000


class QuestionStatus(StrEnum):
    GENERATING = "generating"
    AUTO_PASSED = "auto_passed"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    DISCARDED = "discarded"


class QuestionVisibility(StrEnum):
    PRIVATE = "private"
    PUBLIC = "public"


class QuestionSource(StrEnum):
    AI = "ai"
    HUMAN = "human"
    IMPORT = "import"


class InvalidQuestionValue(ValueError):
    code = "QUESTION_VALIDATION_FAILED"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def sanitize_model_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = "".join(
        character
        for character in normalized
        if character in "\n\t" or unicodedata.category(character) != "Cc"
    )
    return cleaned.strip()


def normalize_question_stem(stem: str) -> str:
    normalized = unicodedata.normalize("NFKC", stem).casefold()
    preserved_operators = set("_.<>=!&|+-*/%")
    result: list[str] = []
    for index, character in enumerate(normalized):
        if character.isspace():
            continue
        if character == "!":
            if index + 1 < len(normalized) and normalized[index + 1] == "=":
                result.append(character)
            continue
        if character.isalnum() or character in preserved_operators:
            result.append(character)
    return "".join(result)


def _normalize_option_key(value: str) -> str:
    cleaned = sanitize_model_text(value)
    if not cleaned:
        raise ValueError("选项键不能为空")
    if len(cleaned) == 1 and cleaned.isascii() and cleaned.isalpha():
        return cleaned.upper()
    return cleaned


class ChoiceOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=8)
    text: str = Field(min_length=1, max_length=500)

    @field_validator("key")
    @classmethod
    def clean_key(cls, value: str) -> str:
        return _normalize_option_key(value)

    @field_validator("text")
    @classmethod
    def clean_text(cls, value: str) -> str:
        cleaned = sanitize_model_text(value)
        if not cleaned:
            raise ValueError("选项内容不能为空")
        return cleaned


class QuestionAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correct_keys: list[str] = Field(default_factory=list)
    blank_answers: list[list[str]] = Field(default_factory=list)
    judge_value: bool | None = None
    reference_points: list[str] = Field(default_factory=list)
    reference_answer: str = ""

    @field_validator("correct_keys")
    @classmethod
    def clean_correct_keys(cls, values: list[str]) -> list[str]:
        return [_normalize_option_key(value) for value in values]

    @field_validator("blank_answers")
    @classmethod
    def clean_blank_answers(cls, values: list[list[str]]) -> list[list[str]]:
        return [[sanitize_model_text(item) for item in group] for group in values]

    @field_validator("reference_points")
    @classmethod
    def clean_reference_points(cls, values: list[str]) -> list[str]:
        return [sanitize_model_text(value) for value in values]

    @field_validator("reference_answer")
    @classmethod
    def clean_reference_answer(cls, value: str) -> str:
        cleaned = sanitize_model_text(value)
        if len(cleaned) > MAX_REFERENCE_ANSWER_LENGTH:
            raise ValueError("参考答案文本过长")
        return cleaned


class GeneratedQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: QuestionType
    subject_code: str = Field(min_length=1, max_length=64)
    knowledge_point_codes: list[str] = Field(min_length=1, max_length=20)
    primary_knowledge_point_code: str = Field(min_length=1, max_length=64)
    difficulty: Difficulty
    bloom_level: BloomLevel
    stem: str = Field(min_length=1, max_length=5000)
    options: list[ChoiceOption] = Field(default_factory=list, max_length=5)
    answer: QuestionAnswer
    analysis: str = Field(min_length=1, max_length=5000)
    error_cause_hint: str = Field(default="", max_length=64)
    self_assessed_difficulty: Difficulty

    @field_validator("subject_code", "primary_knowledge_point_code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return normalize_knowledge_code(value)

    @field_validator("knowledge_point_codes")
    @classmethod
    def normalize_codes(cls, values: list[str]) -> list[str]:
        cleaned = [normalize_knowledge_code(value) for value in values]
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("关联考点不能重复")
        return cleaned

    @field_validator("stem", "analysis")
    @classmethod
    def clean_required_text(cls, value: str) -> str:
        cleaned = sanitize_model_text(value)
        if not cleaned:
            raise ValueError("题目文本不能为空")
        return cleaned

    @field_validator("error_cause_hint")
    @classmethod
    def clean_hint(cls, value: str) -> str:
        return sanitize_model_text(value)

    @model_validator(mode="after")
    def validate_question_shape(self) -> Self:
        if self.primary_knowledge_point_code not in self.knowledge_point_codes:
            raise ValueError("主考点必须包含在关联考点集合中")

        option_keys = [option.key for option in self.options]
        if len(set(option_keys)) != len(option_keys):
            raise ValueError("选项键不能重复")
        correct_keys = self.answer.correct_keys
        if len(set(correct_keys)) != len(correct_keys):
            raise ValueError("正确选项键不能重复")
        if any(key not in option_keys for key in correct_keys):
            raise ValueError("正确选项键必须存在于选项中")

        self._require_no_fill_fields()
        match self.type:
            case QuestionType.SINGLE_CHOICE:
                if len(self.options) != 4 or len(correct_keys) != 1:
                    raise ValueError("单选题必须有四个选项且只有一个正确键")
            case QuestionType.MULTIPLE_CHOICE:
                if len(self.options) not in {4, 5} or len(correct_keys) < 2:
                    raise ValueError("多选题必须有四到五个选项且至少两个正确键")
            case QuestionType.JUDGE:
                if [option.key for option in self.options] != ["正确", "错误"]:
                    raise ValueError("判断题必须固定为“正确、错误”两个选项")
                if self.answer.judge_value is None or correct_keys:
                    raise ValueError("判断题必须使用布尔答案")
            case QuestionType.FILL_BLANK | QuestionType.CODE_FILL:
                self._validate_fill_question()
            case QuestionType.SHORT_ANSWER | QuestionType.CODING:
                self._validate_reference_question()
        return self

    def _require_no_fill_fields(self) -> None:
        if self.answer.blank_answers and self.type not in {
            QuestionType.FILL_BLANK,
            QuestionType.CODE_FILL,
        }:
            raise ValueError("当前题型不能包含填空答案")
        if (
            self.answer.reference_points or self.answer.reference_answer
        ) and self.type not in REFERENCE_QUESTION_TYPES:
            raise ValueError("当前题型不能包含简答参考要点")

    def _validate_fill_question(self) -> None:
        blanks = self.answer.blank_answers
        if (
            self.options
            or self.answer.correct_keys
            or self.answer.judge_value is not None
            or self.answer.reference_points
            or self.answer.reference_answer
            or not blanks
            or any(not group or any(not item for item in group) for group in blanks)
        ):
            raise ValueError("填空题必须提供每空的非空等价答案")

    def _validate_reference_question(self) -> None:
        if (
            self.options
            or self.answer.correct_keys
            or self.answer.blank_answers
            or self.answer.judge_value is not None
            or not 3 <= len(self.answer.reference_points) <= 5
            or any(not point for point in self.answer.reference_points)
            or not self.answer.reference_answer
        ):
            raise ValueError("参考评分题必须提供三到五条非空参考要点和完整参考答案")


class SelfCheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer_correct: bool
    answer_unique: bool
    kp_hit: bool
    issue: str = Field(default="", max_length=1000)

    @field_validator("issue")
    @classmethod
    def clean_issue(cls, value: str) -> str:
        return sanitize_model_text(value)

    @property
    def passed(self) -> bool:
        return self.answer_correct and self.answer_unique and self.kp_hit


class ScoreCardScores(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    answer_correctness: float = Field(ge=0, le=5)
    solvability: float = Field(ge=0, le=5)
    kp_hit: float = Field(ge=0, le=5)


class ScoreCardResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    scores: ScoreCardScores
    total: float | None = Field(default=None, ge=0, le=5)
    issue: str = Field(default="", max_length=1000)

    @field_validator("issue")
    @classmethod
    def clean_issue(cls, value: str) -> str:
        return sanitize_model_text(value)


def scorecard_total(result: ScoreCardResult) -> float:
    correctness_weight, solvability_weight, kp_weight = SCORECARD_WEIGHTS
    return (
        result.scores.answer_correctness * correctness_weight
        + result.scores.solvability * solvability_weight
        + result.scores.kp_hit * kp_weight
    )


@dataclass(frozen=True, slots=True)
class AllowedKnowledgePoint:
    code: str
    difficulty: Difficulty
    bloom_levels: tuple[BloomLevel, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "code", normalize_knowledge_code(self.code))
        object.__setattr__(self, "difficulty", Difficulty(self.difficulty))
        levels = tuple(BloomLevel(level) for level in self.bloom_levels)
        if not levels or len(set(levels)) != len(levels):
            raise InvalidQuestionValue("考点允许的认知层次无效")
        object.__setattr__(self, "bloom_levels", levels)


def validate_question_context(
    question: GeneratedQuestion,
    *,
    subject_code: str,
    points: Mapping[str, AllowedKnowledgePoint],
) -> None:
    normalized_subject = normalize_knowledge_code(subject_code)
    if question.subject_code != normalized_subject:
        raise InvalidQuestionValue("题目所属课程与任务不一致")
    normalized_points = {
        normalize_knowledge_code(code): point for code, point in points.items()
    }
    for code in question.knowledge_point_codes:
        if code not in normalized_points:
            raise InvalidQuestionValue("题目包含不存在或未选择的考点")
    primary = normalized_points.get(question.primary_knowledge_point_code)
    if primary is None:
        raise InvalidQuestionValue("题目主考点不存在")
    if question.bloom_level not in primary.bloom_levels:
        raise InvalidQuestionValue("题目认知层次不在主考点允许范围内")
    if question.difficulty is not primary.difficulty:
        raise InvalidQuestionValue("题目难度与目标难度不一致")
