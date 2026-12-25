"""题目反馈与累计阈值停用的领域规则。"""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from uuid import UUID

MAX_DESCRIPTION_LENGTH = 500
MAX_RESOLUTION_NOTE_LENGTH = 500
MAX_KNOWLEDGE_POINTS = 5
FEEDBACKABLE_STATUSES = frozenset({"auto_passed", "active", "suspended"})
SUSPENDABLE_STATUSES = frozenset({"auto_passed", "active"})


class FeedbackType(StrEnum):
    WRONG_ANSWER = "wrong_answer"
    AMBIGUOUS_STEM = "ambiguous_stem"
    OUT_OF_SCOPE = "out_of_scope"
    DUPLICATE = "duplicate"
    DIFFICULTY_MISMATCH = "difficulty_mismatch"
    WRONG_KNOWLEDGE_POINT = "wrong_knowledge_point"
    OTHER = "other"


FEEDBACK_TYPE_LABELS: dict[str, str] = {
    FeedbackType.WRONG_ANSWER.value: "答案错误",
    FeedbackType.AMBIGUOUS_STEM.value: "题干歧义",
    FeedbackType.OUT_OF_SCOPE.value: "超出课程范围",
    FeedbackType.DUPLICATE.value: "与已做题重复",
    FeedbackType.DIFFICULTY_MISMATCH.value: "难度不符",
    FeedbackType.WRONG_KNOWLEDGE_POINT.value: "知识点标记有误",
    FeedbackType.OTHER.value: "其他",
}


class FeedbackStatus(StrEnum):
    PENDING = "pending"
    ADOPTED = "adopted"
    REJECTED = "rejected"


FEEDBACK_STATUS_LABELS: dict[str, str] = {
    FeedbackStatus.PENDING.value: "待处理",
    FeedbackStatus.ADOPTED.value: "已采纳",
    FeedbackStatus.REJECTED.value: "不采纳",
}


class FeedbackResolution(StrEnum):
    QUESTION_EDIT = "question_edit"
    KNOWLEDGE_EDIT = "knowledge_edit"
    QUESTION_DISCARDED = "question_discarded"


class FeedbackAdminAction(StrEnum):
    ADOPT_EDIT = "adopt_edit"
    ADOPT_KNOWLEDGE = "adopt_knowledge"
    REJECT = "reject"


FEEDBACK_RESOLUTION_LABELS: dict[str, str] = {
    FeedbackResolution.QUESTION_EDIT.value: "已修改题目",
    FeedbackResolution.KNOWLEDGE_EDIT.value: "已调整考点",
    FeedbackResolution.QUESTION_DISCARDED.value: "已废弃题目",
}


class FeedbackError(Exception):
    code = "FEEDBACK_ERROR"
    message = "题目反馈操作失败"

    def __init__(self, message: str | None = None) -> None:
        text = message or self.message
        super().__init__(text)
        self.message = text


class FeedbackQuestionNotFound(FeedbackError):
    code = "FEEDBACK_QUESTION_NOT_FOUND"
    message = "题目不属于该练习或不存在。"


class FeedbackNotAvailable(FeedbackError):
    code = "FEEDBACK_NOT_AVAILABLE"
    message = "该题当前状态不支持提交反馈。"


class FeedbackNotFound(FeedbackError):
    code = "FEEDBACK_NOT_FOUND"
    message = "反馈不存在。"


class FeedbackAlreadyResolved(FeedbackError):
    code = "FEEDBACK_ALREADY_RESOLVED"
    message = "该反馈已处理，不能重复处理。"


class FeedbackNotResolved(FeedbackError):
    code = "FEEDBACK_NOT_RESOLVED"
    message = "反馈尚未处理，不能标记为已读。"


class FeedbackKnowledgeInvalid(FeedbackError):
    code = "FEEDBACK_KNOWLEDGE_INVALID"
    message = "考点选择无效。"


def feedback_type_label(value: str) -> str:
    return FEEDBACK_TYPE_LABELS.get(value, value)


def feedback_status_label(value: str) -> str:
    return FEEDBACK_STATUS_LABELS.get(value, value)


def feedback_resolution_label(value: str | None) -> str | None:
    if value is None:
        return None
    return FEEDBACK_RESOLUTION_LABELS.get(value, value)


def normalize_description(value: str | None) -> str | None:
    """去除首尾空白；空白视为未填写。"""

    if value is None:
        return None
    clean = value.strip()
    return clean or None


def validate_description(
    feedback_type: str, description: str | None
) -> str | None:
    clean = normalize_description(description)
    if feedback_type == FeedbackType.OTHER.value and clean is None:
        raise ValueError("选择“其他”时必须填写补充说明")
    if clean is not None and len(clean) > MAX_DESCRIPTION_LENGTH:
        raise ValueError("补充说明不能超过 500 字")
    return clean


def normalize_resolution_note(value: str | None) -> str | None:
    if value is None:
        return None
    clean = value.strip()
    if not clean:
        return None
    if len(clean) > MAX_RESOLUTION_NOTE_LENGTH:
        raise ValueError("处理说明不能超过 500 字")
    return clean


def can_accept_feedback(question_status: str) -> bool:
    return question_status in FEEDBACKABLE_STATUSES


def should_auto_suspend(
    *, question_status: str, feedback_count: int, threshold: int
) -> bool:
    return (
        question_status in SUSPENDABLE_STATUSES
        and threshold > 0
        and feedback_count >= threshold
    )


def validate_knowledge_selection(
    *,
    primary_id: UUID,
    knowledge_point_ids: Sequence[UUID],
) -> tuple[UUID, tuple[UUID, ...]]:
    """校验考点选择的形状规则；存在性/启用/课程/Bloom 由存储层校验。"""

    unique_ids = tuple(dict.fromkeys(knowledge_point_ids))
    if not unique_ids:
        raise FeedbackKnowledgeInvalid("请至少选择一个考点")
    if len(unique_ids) > MAX_KNOWLEDGE_POINTS:
        raise FeedbackKnowledgeInvalid(
            f"关联考点不能超过 {MAX_KNOWLEDGE_POINTS} 个"
        )
    if len(unique_ids) != len(knowledge_point_ids):
        raise FeedbackKnowledgeInvalid("关联考点不能重复")
    if primary_id not in unique_ids:
        raise FeedbackKnowledgeInvalid("主考点必须包含在关联考点中")
    return primary_id, unique_ids
