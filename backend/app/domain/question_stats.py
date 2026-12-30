"""题库质量统计的领域标签、顺序与纯规则。"""

from __future__ import annotations

from collections.abc import Mapping

from app.domain.knowledge import Difficulty
from app.domain.question_feedback import FeedbackType
from app.domain.questions import QuestionSource, QuestionStatus, QuestionType

FEEDBACK_TOP_LIMIT = 10
STEM_PREVIEW_LENGTH = 80

TREND_WINDOW_DAYS: tuple[int, ...] = (7, 30)
DEFAULT_TREND_WINDOW_DAYS = 7

# 审核动作审计记录里的 action 值（与 review_store 写入的 question.{action} 一致）。
REVIEW_PASS_ACTIONS: tuple[str, ...] = (
    "question.publish",
    "question.edit_publish",
    "question.restore",
    "question.edit_restore",
)
REVIEW_REJECT_ACTIONS: tuple[str, ...] = (
    "question.reject",
    "question.discard",
    "question.suspend",
)

GENERATE_GATE_ORDER: tuple[str, ...] = (
    "schema",
    "dedup",
    "selfcheck",
    "scorecard",
    "llm",
    "timeout",
)
GENERATE_GATE_LABELS: dict[str, str] = {
    "schema": "格式校验",
    "dedup": "查重",
    "selfcheck": "答案自检",
    "scorecard": "评分卡",
    "llm": "模型调用",
    "timeout": "生成超时",
}
GENERATE_GATE_UNKNOWN_LABEL = "其他"

# 只有有效题库中的题目参与难度、来源、考点与反馈 Top 统计。
POOL_STATUSES: tuple[QuestionStatus, ...] = (
    QuestionStatus.AUTO_PASSED,
    QuestionStatus.ACTIVE,
    QuestionStatus.SUSPENDED,
)

STATUS_ORDER: tuple[QuestionStatus, ...] = (
    QuestionStatus.GENERATING,
    QuestionStatus.AUTO_PASSED,
    QuestionStatus.ACTIVE,
    QuestionStatus.SUSPENDED,
    QuestionStatus.DISCARDED,
)

DIFFICULTY_ORDER: tuple[Difficulty, ...] = (
    Difficulty.BASIC,
    Difficulty.INTERMEDIATE,
    Difficulty.ADVANCED,
)

SOURCE_ORDER: tuple[QuestionSource, ...] = (
    QuestionSource.AI,
    QuestionSource.HUMAN,
    QuestionSource.IMPORT,
)

QUESTION_STATUS_LABELS: dict[str, str] = {
    QuestionStatus.GENERATING.value: "生成中",
    QuestionStatus.AUTO_PASSED.value: "待公共化",
    QuestionStatus.ACTIVE.value: "公共可用",
    QuestionStatus.SUSPENDED.value: "已停用",
    QuestionStatus.DISCARDED.value: "已废弃",
}

DIFFICULTY_LABELS: dict[str, str] = {
    Difficulty.BASIC.value: "基础",
    Difficulty.INTERMEDIATE.value: "提高",
    Difficulty.ADVANCED.value: "进阶",
}

SOURCE_LABELS: dict[str, str] = {
    QuestionSource.AI.value: "AI 生成",
    QuestionSource.HUMAN.value: "人工录入",
    QuestionSource.IMPORT.value: "导入",
}

QUESTION_TYPE_LABELS: dict[str, str] = {
    QuestionType.SINGLE_CHOICE.value: "单选题",
    QuestionType.MULTIPLE_CHOICE.value: "多选题",
    QuestionType.JUDGE.value: "判断题",
    QuestionType.FILL_BLANK.value: "填空题",
    QuestionType.CODE_FILL.value: "代码填空题",
    QuestionType.SHORT_ANSWER.value: "简答题",
    QuestionType.CODING.value: "代码编写题",
}

_FEEDBACK_TYPE_ORDER: dict[str, int] = {
    value.value: index for index, value in enumerate(FeedbackType)
}


def question_type_label(value: str) -> str:
    return QUESTION_TYPE_LABELS.get(value, value)


def generate_gate_label(gate: str) -> str:
    """生成拦截关卡的中文标签；未知关卡保留原值，空值归为其他。"""

    cleaned = gate.strip()
    if not cleaned:
        return GENERATE_GATE_UNKNOWN_LABEL
    return GENERATE_GATE_LABELS.get(cleaned, cleaned)


def preview_stem(stem: str) -> str:
    """去除首尾空白后按固定长度截断题干，生成列表摘要。"""

    cleaned = stem.strip()
    if len(cleaned) <= STEM_PREVIEW_LENGTH:
        return cleaned
    return cleaned[:STEM_PREVIEW_LENGTH] + "…"


def pick_top_feedback_type(counts: Mapping[str, int]) -> str | None:
    """按计数降序、反馈类型声明顺序升序选出主要反馈类型。"""

    positive = [
        (feedback_type, count)
        for feedback_type, count in counts.items()
        if count > 0
    ]
    if not positive:
        return None
    return min(
        positive,
        key=lambda item: (
            -item[1],
            _FEEDBACK_TYPE_ORDER.get(item[0], len(_FEEDBACK_TYPE_ORDER)),
        ),
    )[0]
