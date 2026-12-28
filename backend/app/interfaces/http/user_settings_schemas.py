"""用户设置 HTTP 请求模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class UserSettingsStrict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ProfileUpdateRequest(UserSettingsStrict):
    nickname: str | None
    gender: str
    age: int | None
    email: str | None
    student_no: str | None


class PreferencesUpdateRequest(UserSettingsStrict):
    daily_goal: int
    default_question_count: int
    default_difficulty: str
    default_export_formats: list[str]
    reference_mastery_enabled: bool
    default_question_type_counts: dict[str, int] | None
    feedback_notice_enabled: bool
    review_due_notice_enabled: bool
    daily_reminder_enabled: bool
    daily_reminder_time: str | None


class PasswordChangeRequest(UserSettingsStrict):
    current_password: str
    new_password: str


class AccountDeletionRequest(UserSettingsStrict):
    password: str
