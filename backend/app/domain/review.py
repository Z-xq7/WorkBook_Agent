"""题目公共化审核、停用与复核的纯状态规则。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import (
    ChoiceOption,
    GeneratedQuestion,
    QuestionAnswer,
    QuestionStatus,
    QuestionType,
    QuestionVisibility,
)


class ReviewAction(StrEnum):
    PUBLISH = "publish"
    EDIT_PUBLISH = "edit_publish"
    REJECT = "reject"
    SUSPEND = "suspend"
    RESTORE = "restore"
    EDIT_RESTORE = "edit_restore"
    DISCARD = "discard"


class ReviewConflict(Exception):
    code = "REVIEW_CONFLICT"

    def __init__(self, current_version: int) -> None:
        super().__init__("题目已被其他管理员处理")
        self.current_version = current_version


class QuestionStateInvalid(Exception):
    code = "QUESTION_STATE_INVALID"


class ReviewPatchInvalid(Exception):
    code = "REVIEW_PATCH_INVALID"


class QuestionValidationFailed(Exception):
    code = "QUESTION_VALIDATION_FAILED"


class ReviewPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stem: str
    options: list[ChoiceOption]
    answer: QuestionAnswer
    analysis: str
    error_cause_hint: str = ""
    difficulty: Difficulty
    bloom_level: BloomLevel
    self_assessed_difficulty: Difficulty


@dataclass(frozen=True, slots=True)
class ReviewContent:
    stem: str
    options: tuple[ChoiceOption, ...]
    answer: QuestionAnswer
    analysis: str
    error_cause_hint: str
    difficulty: Difficulty
    bloom_level: BloomLevel
    self_assessed_difficulty: Difficulty


@dataclass(frozen=True, slots=True)
class ReviewQuestionState:
    id: UUID
    type: QuestionType
    subject_code: str
    knowledge_point_codes: tuple[str, ...]
    primary_knowledge_point_code: str
    allowed_bloom_levels: tuple[BloomLevel, ...]
    content: ReviewContent
    status: QuestionStatus
    visibility: QuestionVisibility
    version: int
    previous_status: str | None
    previous_visibility: str | None
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class ReviewMutation:
    status: QuestionStatus
    visibility: QuestionVisibility
    version: int
    previous_status: str | None
    previous_visibility: str | None
    question: GeneratedQuestion | None
    content_changed: bool


_EDIT_ACTIONS = {ReviewAction.EDIT_PUBLISH, ReviewAction.EDIT_RESTORE}
_PENDING_ACTIONS = {
    ReviewAction.PUBLISH,
    ReviewAction.EDIT_PUBLISH,
    ReviewAction.REJECT,
}
_SAVED_ORIGINS = {
    ("auto_passed", "private"): (
        QuestionStatus.AUTO_PASSED,
        QuestionVisibility.PRIVATE,
    ),
    ("active", "public"): (
        QuestionStatus.ACTIVE,
        QuestionVisibility.PUBLIC,
    ),
}


def apply_review_action(
    state: ReviewQuestionState,
    *,
    action: ReviewAction,
    expected_version: int,
    patch: ReviewPatch | None,
) -> ReviewMutation:
    """校验版本与动作适用性，返回完整的新状态，不修改输入对象。"""

    if state.version != expected_version:
        raise ReviewConflict(current_version=state.version)
    if action in _EDIT_ACTIONS and patch is None:
        raise ReviewPatchInvalid("编辑动作必须提供完整题目补丁")
    if action not in _EDIT_ACTIONS and patch is not None:
        raise ReviewPatchInvalid("当前动作不接受题目补丁")

    generated = _edited_question(state, patch) if patch is not None else None
    version = state.version + 1
    if action in _PENDING_ACTIONS:
        _require_pending(state)
        if action is ReviewAction.REJECT:
            return _mutation(
                state,
                QuestionStatus.DISCARDED,
                QuestionVisibility.PRIVATE,
                version,
                None,
                None,
                generated,
            )
        return _mutation(
            state,
            QuestionStatus.ACTIVE,
            QuestionVisibility.PUBLIC,
            version,
            None,
            None,
            generated,
        )

    if action is ReviewAction.SUSPEND:
        if (state.status, state.visibility) not in {
            (QuestionStatus.AUTO_PASSED, QuestionVisibility.PRIVATE),
            (QuestionStatus.ACTIVE, QuestionVisibility.PUBLIC),
        }:
            raise QuestionStateInvalid("当前题目不能停用")
        return _mutation(
            state,
            QuestionStatus.SUSPENDED,
            QuestionVisibility.PRIVATE,
            version,
            state.status.value,
            state.visibility.value,
            None,
        )

    if state.status is not QuestionStatus.SUSPENDED:
        raise QuestionStateInvalid("只有已停用题目可以复核")
    origin = _saved_origin(state)
    if action is ReviewAction.DISCARD:
        return _mutation(
            state,
            QuestionStatus.DISCARDED,
            QuestionVisibility.PRIVATE,
            version,
            None,
            None,
            None,
        )
    return _mutation(
        state,
        origin[0],
        origin[1],
        version,
        None,
        None,
        generated,
    )


def _require_pending(state: ReviewQuestionState) -> None:
    if (state.status, state.visibility) != (
        QuestionStatus.AUTO_PASSED,
        QuestionVisibility.PRIVATE,
    ):
        raise QuestionStateInvalid("只有待公共化私有题可以执行初审")


def _saved_origin(
    state: ReviewQuestionState,
) -> tuple[QuestionStatus, QuestionVisibility]:
    if state.previous_status is None or state.previous_visibility is None:
        raise QuestionStateInvalid("题目缺少合法的停用前状态")
    key = (state.previous_status, state.previous_visibility)
    origin = _SAVED_ORIGINS.get(key)
    if origin is None:
        raise QuestionStateInvalid("题目缺少合法的停用前状态")
    return origin


def build_edited_question(
    state: ReviewQuestionState, patch: ReviewPatch
) -> GeneratedQuestion:
    """按主考点允许层次与题目 Schema 校验完整补丁，供审核与反馈改题共用。"""

    return _edited_question(state, patch)


def _edited_question(
    state: ReviewQuestionState,
    patch: ReviewPatch,
) -> GeneratedQuestion:
    try:
        question = GeneratedQuestion(
            type=state.type,
            subject_code=state.subject_code,
            knowledge_point_codes=list(state.knowledge_point_codes),
            primary_knowledge_point_code=state.primary_knowledge_point_code,
            stem=patch.stem,
            options=patch.options,
            answer=patch.answer,
            analysis=patch.analysis,
            error_cause_hint=patch.error_cause_hint,
            difficulty=patch.difficulty,
            bloom_level=patch.bloom_level,
            self_assessed_difficulty=patch.self_assessed_difficulty,
        )
    except (ValidationError, ValueError) as error:
        raise QuestionValidationFailed("题目内容未通过领域校验") from error
    if question.bloom_level not in state.allowed_bloom_levels:
        raise QuestionValidationFailed("题目认知层次不属于主考点允许范围")
    return question


def _mutation(
    state: ReviewQuestionState,
    status: QuestionStatus,
    visibility: QuestionVisibility,
    version: int,
    previous_status: str | None,
    previous_visibility: str | None,
    question: GeneratedQuestion | None,
) -> ReviewMutation:
    return ReviewMutation(
        status=status,
        visibility=visibility,
        version=version,
        previous_status=previous_status,
        previous_visibility=previous_visibility,
        question=question,
        content_changed=question is not None,
    )
