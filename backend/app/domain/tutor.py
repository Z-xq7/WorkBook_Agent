"""题内三级提示与追问的领域规则。"""

from __future__ import annotations

from app.domain.assistant import PROTECTION_MESSAGE

TUTOR_PROMPT_VERSION = "tutor.v1"
MAX_HINT_LEVEL = 3
HINT_LEVEL_NAMES: dict[int, str] = {
    1: "方向引导",
    2: "关键步骤",
    3: "具体线索",
}
MODE_LABELS: dict[str, str] = {
    "hint": "渐进提示",
    "explain": "完整讲解",
}
AI_NOTICE = "内容由 AI 生成，仅用于学习参考。"
HINT_NOTICE = "未提交练习仅提供渐进提示，不展示答案与解析。"
QUESTION_NOT_FOUND_MESSAGE = "题目不属于当前练习。"
NOT_AVAILABLE_MESSAGE = "当前练习状态不支持题内提示与追问。"
BUSY_MESSAGE = "正在生成上一条提示或追问，请稍候重试。"
HINT_LOCKED_MESSAGE = "请先查看上一级提示。"
HINT_EXHAUSTED_MESSAGE = "该题三级提示已全部解锁。"
ASK_LOCKED_MESSAGE = "请先查看提示或完整讲解后再追问。"
FOLLOWUP_LIMIT_MESSAGE = "该题追问已达上限。"
LIMIT_REACHED_MESSAGE = "本次练习的提示与追问次数已用完。"
MODEL_UNAVAILABLE_MESSAGE = "自定义模型不可用，请检查模型设置或恢复平台默认模型。"
MODEL_FAILURE_MESSAGE = "模型服务暂时不可用，请稍后重试。"


class TutorError(Exception):
    code = "TUTOR_ERROR"
    message = "题内提示与追问暂时不可用"

    def __init__(self, message: str | None = None) -> None:
        text = message or self.message
        super().__init__(text)
        self.message = text


class TutorQuestionNotFound(TutorError):
    code = "TUTOR_QUESTION_NOT_FOUND"
    message = QUESTION_NOT_FOUND_MESSAGE


class TutorNotAvailable(TutorError):
    code = "TUTOR_NOT_AVAILABLE"
    message = NOT_AVAILABLE_MESSAGE


class TutorBusy(TutorError):
    code = "TUTOR_BUSY"
    message = BUSY_MESSAGE


class TutorHintLocked(TutorError):
    code = "TUTOR_HINT_LOCKED"
    message = HINT_LOCKED_MESSAGE


class TutorHintLevelExhausted(TutorError):
    code = "TUTOR_HINT_LEVEL_EXHAUSTED"
    message = HINT_EXHAUSTED_MESSAGE


class TutorAskLocked(TutorError):
    code = "TUTOR_ASK_LOCKED"
    message = ASK_LOCKED_MESSAGE


class TutorFollowupLimitReached(TutorError):
    code = "TUTOR_FOLLOWUP_LIMIT_REACHED"

    def __init__(self, limit: int) -> None:
        super().__init__(f"该题追问已达 {limit} 轮上限。")


class TutorLimitReached(TutorError):
    code = "TUTOR_LIMIT_REACHED"

    def __init__(self, limit: int) -> None:
        super().__init__(f"本次练习的提示与追问次数已用完（上限 {limit} 次）。")


class TutorProtectionLimit(TutorError):
    code = "TUTOR_PROTECTION_LIMIT"
    message = PROTECTION_MESSAGE


class TutorModelUnavailable(TutorError):
    code = "TUTOR_MODEL_UNAVAILABLE"
    message = MODEL_UNAVAILABLE_MESSAGE


def resolve_mode(exercise_status: str, *, item_answered: bool = False) -> str:
    """按本次练习状态与该题是否已有作答记录决定模式。

    已提交练习或该题已有作答记录时进入完整讲解；进行中且未作答只给渐进提示。
    """

    if item_answered or exercise_status == "submitted":
        return "explain"
    if exercise_status == "ongoing":
        return "hint"
    raise TutorNotAvailable()


def hint_level_name(level: int) -> str:
    return HINT_LEVEL_NAMES.get(level, "方向引导")


def decide_hint_level(
    *,
    requested_level: int | None,
    unlocked_levels: frozenset[int],
) -> tuple[int, bool]:
    """返回 (目标层级, 是否复用已有层级)。

    省略层级时自动选择“已解锁最高级 + 1”；显式层级只能请求已解锁层级
    或紧邻的下一级，不能跳级。
    """

    max_level = max(unlocked_levels, default=0)
    if requested_level is None:
        next_level = max_level + 1
        if next_level > MAX_HINT_LEVEL:
            raise TutorHintLevelExhausted()
        return next_level, False
    if requested_level in unlocked_levels:
        return requested_level, True
    if requested_level > MAX_HINT_LEVEL:
        raise TutorHintLocked()
    if requested_level > max_level + 1:
        raise TutorHintLocked()
    if requested_level <= max_level and requested_level not in unlocked_levels:
        # 理论上不会出现缺口（提示只能逐级生成），保守按锁定处理。
        raise TutorHintLocked()
    return requested_level, False
