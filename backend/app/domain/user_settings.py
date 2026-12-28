"""用户资料、学习偏好与账号注销的纯领域规则。"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from app.domain.questions import ALL_QUESTION_TYPES, QUESTION_TYPE_LABELS


class Gender(StrEnum):
    UNSPECIFIED = "unspecified"
    MALE = "male"
    FEMALE = "female"
    OTHER = "other"


class ExportFormat(StrEnum):
    DOCX = "docx"
    PDF = "pdf"


DEFAULT_DAILY_GOAL = 15
DAILY_GOAL_MIN = 5
DAILY_GOAL_MAX = 50
DEFAULT_QUESTION_COUNT = 15
QUESTION_COUNT_MIN = 5
QUESTION_COUNT_MAX = 20
NICKNAME_MAX_LENGTH = 20
AGE_MIN = 10
AGE_MAX = 100
STUDENT_NO_MAX_LENGTH = 32
EMAIL_MAX_LENGTH = 254
PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 256
DELETION_RETENTION_DAYS = 30

_EMAIL_LOCAL = r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+"
_EMAIL_LABEL = r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
_EMAIL_PATTERN = re.compile(
    rf"^{_EMAIL_LOCAL}@(?:{_EMAIL_LABEL}\.)+[a-z]{{2,}}$"
)
_STUDENT_NO_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
_REMINDER_TIME_PATTERN = re.compile(r"^([01][0-9]|2[0-3]):([0-5][0-9])$")


class UserSettingsError(ValueError):
    """用户设置领域错误基类。"""

    code = "USER_SETTINGS_INVALID"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class InvalidProfileField(UserSettingsError):
    code = "USER_PROFILE_INVALID"

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


class InvalidPreferenceField(UserSettingsError):
    code = "USER_PREFERENCES_INVALID"

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


class InvalidUserPassword(UserSettingsError):
    code = "INVALID_PASSWORD"


@dataclass(frozen=True, slots=True)
class UserProfile:
    nickname: str | None
    gender: Gender
    age: int | None
    email: str | None
    student_no: str | None


QUESTION_TYPE_COUNT_MIN = 0
QUESTION_TYPE_VALUES: tuple[str, ...] = tuple(
    item.value for item in ALL_QUESTION_TYPES
)


@dataclass(frozen=True, slots=True)
class UserPreferences:
    daily_goal: int = DEFAULT_DAILY_GOAL
    default_question_count: int = DEFAULT_QUESTION_COUNT
    default_difficulty: str = "auto"
    default_export_formats: tuple[ExportFormat, ...] = (ExportFormat.DOCX, ExportFormat.PDF)
    reference_mastery_enabled: bool = True
    default_question_type_counts: dict[str, int] | None = None
    feedback_notice_enabled: bool = True
    review_due_notice_enabled: bool = True
    daily_reminder_enabled: bool = False
    daily_reminder_time: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "daily_goal": self.daily_goal,
            "default_question_count": self.default_question_count,
            "default_difficulty": self.default_difficulty,
            "default_export_formats": [item.value for item in self.default_export_formats],
            "reference_mastery_enabled": self.reference_mastery_enabled,
            "default_question_type_counts": (
                dict(self.default_question_type_counts)
                if self.default_question_type_counts is not None
                else None
            ),
            "feedback_notice_enabled": self.feedback_notice_enabled,
            "review_due_notice_enabled": self.review_due_notice_enabled,
            "daily_reminder_enabled": self.daily_reminder_enabled,
            "daily_reminder_time": self.daily_reminder_time,
        }


PREFERENCE_FIELDS = tuple(UserPreferences().to_dict())
DIFFICULTY_VALUES = ("auto", "basic", "intermediate", "advanced")


def default_display_name(login: str) -> str:
    prefix = login.split("@", 1)[0]
    return prefix or login


def display_name(nickname: str | None, login: str) -> str:
    return nickname if nickname else default_display_name(login)


def deletion_deadline(now: datetime) -> datetime:
    return now + timedelta(days=DELETION_RETENTION_DAYS)


def _has_control_character(value: str) -> bool:
    return any(unicodedata.category(character) == "Cc" for character in value)


def _clean_nickname(raw: str | None) -> str | None:
    if raw is None:
        return None
    trimmed = raw.strip()
    if not trimmed:
        return None
    if len(trimmed) > NICKNAME_MAX_LENGTH:
        raise InvalidProfileField("nickname", f"昵称最多 {NICKNAME_MAX_LENGTH} 个字符")
    if _has_control_character(trimmed):
        raise InvalidProfileField("nickname", "昵称不能包含控制字符")
    return trimmed


def _clean_student_no(raw: str | None) -> str | None:
    if raw is None:
        return None
    trimmed = raw.strip()
    if not trimmed:
        return None
    if len(trimmed) > STUDENT_NO_MAX_LENGTH:
        raise InvalidProfileField(
            "student_no", f"学号最多 {STUDENT_NO_MAX_LENGTH} 个字符"
        )
    if not _STUDENT_NO_PATTERN.fullmatch(trimmed):
        raise InvalidProfileField("student_no", "学号只能包含字母、数字、下划线和连字符")
    return trimmed


def _clean_email(raw: str | None) -> str | None:
    if raw is None:
        return None
    trimmed = raw.strip().lower()
    if not trimmed:
        return None
    if len(trimmed) > EMAIL_MAX_LENGTH:
        raise InvalidProfileField("email", f"邮箱长度不能超过 {EMAIL_MAX_LENGTH} 个字符")
    if _has_control_character(trimmed) or not _EMAIL_PATTERN.fullmatch(trimmed):
        raise InvalidProfileField("email", "邮箱格式不正确")
    local, _, domain = trimmed.partition("@")
    if local.startswith(".") or local.endswith(".") or ".." in local:
        raise InvalidProfileField("email", "邮箱格式不正确")
    if any(len(label) > 63 for label in domain.split(".")):
        raise InvalidProfileField("email", "邮箱格式不正确")
    return trimmed


def validate_profile(
    *,
    nickname: str | None,
    gender: str,
    age: int | None,
    email: str | None,
    student_no: str | None,
) -> UserProfile:
    cleaned_nickname = _clean_nickname(nickname)
    try:
        parsed_gender = Gender(gender)
    except ValueError as error:
        raise InvalidProfileField("gender", "性别取值无效") from error
    if age is not None and (
        isinstance(age, bool) or not isinstance(age, int) or not AGE_MIN <= age <= AGE_MAX
    ):
        raise InvalidProfileField("age", f"年龄必须在 {AGE_MIN} 到 {AGE_MAX} 岁之间")
    cleaned_email = _clean_email(email)
    cleaned_student_no = _clean_student_no(student_no)
    return UserProfile(
        nickname=cleaned_nickname,
        gender=parsed_gender,
        age=age,
        email=cleaned_email,
        student_no=cleaned_student_no,
    )


def validate_new_password(password: str) -> None:
    if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
        raise InvalidUserPassword(
            f"密码长度必须在 {PASSWORD_MIN_LENGTH} 到 {PASSWORD_MAX_LENGTH} 个字符之间"
        )


def _preference_int(raw: Mapping[str, object], field: str, low: int, high: int) -> int:
    value = raw.get(field)
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidPreferenceField(field, "必须为整数")
    if not low <= value <= high:
        raise InvalidPreferenceField(field, f"必须在 {low} 到 {high} 之间")
    return value


def _preference_bool(raw: Mapping[str, object], field: str) -> bool:
    value = raw.get(field)
    if not isinstance(value, bool):
        raise InvalidPreferenceField(field, "必须为是或否")
    return value


def _preference_formats(raw: Mapping[str, object]) -> tuple[ExportFormat, ...]:
    value = raw.get("default_export_formats")
    if not isinstance(value, (list, tuple)):
        raise InvalidPreferenceField("default_export_formats", "必须为导出格式列表")
    selected: set[ExportFormat] = set()
    for item in value:
        if not isinstance(item, str):
            raise InvalidPreferenceField("default_export_formats", "导出格式取值无效")
        try:
            selected.add(ExportFormat(item))
        except ValueError as error:
            raise InvalidPreferenceField(
                "default_export_formats", "导出格式仅支持 Word 与 PDF"
            ) from error
    if len(selected) != len(value):
        raise InvalidPreferenceField("default_export_formats", "导出格式不能重复")
    if not selected:
        raise InvalidPreferenceField("default_export_formats", "至少选择一种导出格式")
    return tuple(item for item in ExportFormat if item in selected)


def _preference_type_counts(raw: Mapping[str, object]) -> dict[str, int] | None:
    value = raw.get("default_question_type_counts")
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise InvalidPreferenceField(
            "default_question_type_counts", "必须为题型题量设置或空"
        )
    unknown = sorted(set(value) - set(QUESTION_TYPE_VALUES))
    if unknown:
        raise InvalidPreferenceField(
            "default_question_type_counts", f"不支持的题型：{unknown[0]}"
        )
    if any(item not in value for item in QUESTION_TYPE_VALUES):
        raise InvalidPreferenceField(
            "default_question_type_counts", "缺少题型题量设置"
        )
    counts: dict[str, int] = {}
    for type_value in QUESTION_TYPE_VALUES:
        count = value[type_value]
        if (
            isinstance(count, bool)
            or not isinstance(count, int)
            or not QUESTION_TYPE_COUNT_MIN <= count <= QUESTION_COUNT_MAX
        ):
            raise InvalidPreferenceField(
                "default_question_type_counts",
                f"{QUESTION_TYPE_LABELS[type_value]}数量必须为"
                f" {QUESTION_TYPE_COUNT_MIN} 到 {QUESTION_COUNT_MAX} 的整数",
            )
        counts[type_value] = count
    total = sum(counts.values())
    if not QUESTION_COUNT_MIN <= total <= QUESTION_COUNT_MAX:
        raise InvalidPreferenceField(
            "default_question_type_counts",
            f"题型题量合计必须在 {QUESTION_COUNT_MIN} 到 {QUESTION_COUNT_MAX} 之间",
        )
    return counts


def validate_preferences(raw: Mapping[str, object]) -> UserPreferences:
    unknown = sorted(set(raw) - set(PREFERENCE_FIELDS))
    if unknown:
        raise InvalidPreferenceField(unknown[0], "不支持的偏好项")
    missing = [field for field in PREFERENCE_FIELDS if field not in raw]
    if missing:
        raise InvalidPreferenceField(missing[0], "缺少必填偏好项")
    daily_goal = _preference_int(raw, "daily_goal", DAILY_GOAL_MIN, DAILY_GOAL_MAX)
    count = _preference_int(
        raw, "default_question_count", QUESTION_COUNT_MIN, QUESTION_COUNT_MAX
    )
    difficulty = raw.get("default_difficulty")
    if not isinstance(difficulty, str) or difficulty not in DIFFICULTY_VALUES:
        raise InvalidPreferenceField("default_difficulty", "默认难度取值无效")
    formats = _preference_formats(raw)
    reference_mastery = _preference_bool(raw, "reference_mastery_enabled")
    type_counts = _preference_type_counts(raw)
    feedback_notice = _preference_bool(raw, "feedback_notice_enabled")
    review_due_notice = _preference_bool(raw, "review_due_notice_enabled")
    reminder_enabled = _preference_bool(raw, "daily_reminder_enabled")
    reminder_time = raw.get("daily_reminder_time")
    if reminder_time is not None and (
        not isinstance(reminder_time, str)
        or not _REMINDER_TIME_PATTERN.fullmatch(reminder_time)
    ):
        raise InvalidPreferenceField("daily_reminder_time", "提醒时间格式应为 HH:MM")
    if reminder_enabled and reminder_time is None:
        raise InvalidPreferenceField(
            "daily_reminder_time", "开启每日提醒时必须设置提醒时间"
        )
    return UserPreferences(
        daily_goal=daily_goal,
        default_question_count=count,
        default_difficulty=difficulty,
        default_export_formats=formats,
        reference_mastery_enabled=reference_mastery,
        default_question_type_counts=type_counts,
        feedback_notice_enabled=feedback_notice,
        review_due_notice_enabled=review_due_notice,
        daily_reminder_enabled=reminder_enabled,
        daily_reminder_time=reminder_time if isinstance(reminder_time, str) else None,
    )


def resolve_preferences(
    raw: Mapping[str, object],
    *,
    defaults: UserPreferences | None = None,
) -> UserPreferences:
    """读取已落库的偏好：缺失项回落默认值后再做严格校验。"""

    base = defaults or UserPreferences()
    merged: dict[str, object] = {**base.to_dict(), **raw}
    return validate_preferences(merged)
