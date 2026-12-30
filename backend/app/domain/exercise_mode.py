"""练习作答模式领域枚举。"""

from __future__ import annotations

from enum import StrEnum


class ExerciseMode(StrEnum):
    PRACTICE = "practice"
    EXAM = "exam"


DEFAULT_EXERCISE_MODE = ExerciseMode.PRACTICE


def parse_exercise_mode(value: str) -> ExerciseMode:
    """把持久化/请求中的模式字符串转换为枚举，非法值抛出 ValueError。"""

    try:
        return ExerciseMode(value)
    except ValueError:
        raise ValueError("作答模式无效") from None
