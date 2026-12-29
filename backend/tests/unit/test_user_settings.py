"""用户设置领域规则单元测试。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.user_settings import (
    PREFERENCE_FIELDS,
    Gender,
    InvalidPreferenceField,
    InvalidProfileField,
    InvalidUserPassword,
    UserPreferences,
    default_display_name,
    deletion_deadline,
    display_name,
    resolve_preferences,
    validate_new_password,
    validate_preferences,
    validate_profile,
)


def test_default_preferences_are_stable() -> None:
    assert UserPreferences().to_dict() == {
        "daily_goal": 15,
        "default_question_count": 15,
        "default_difficulty": "auto",
        "reference_mastery_enabled": True,
        "default_question_type_counts": None,
        "feedback_notice_enabled": True,
        "review_due_notice_enabled": True,
        "daily_reminder_enabled": False,
        "daily_reminder_time": None,
    }


def test_display_name_uses_nickname_or_login_prefix() -> None:
    assert default_display_name("student@example.com") == "student"
    assert default_display_name("@example.com") == "@example.com"
    assert default_display_name("2023013419") == "2023013419"
    assert display_name("曾同学", "student@example.com") == "曾同学"
    assert display_name(None, "student@example.com") == "student"


def test_profile_validation_normalizes_values() -> None:
    profile = validate_profile(
        nickname="  曾同学  ",
        gender="female",
        age=20,
        email="  User@Example.COM ",
        student_no=" 2023_01-abc ",
    )
    assert profile.nickname == "曾同学"
    assert profile.gender is Gender.FEMALE
    assert profile.age == 20
    assert profile.email == "user@example.com"
    assert profile.student_no == "2023_01-abc"


def test_profile_blank_optional_values_become_none() -> None:
    profile = validate_profile(
        nickname="   ",
        gender="unspecified",
        age=None,
        email=" ",
        student_no="\t",
    )
    assert profile.nickname is None
    assert profile.email is None
    assert profile.student_no is None


@pytest.mark.parametrize(
    ("field", "kwargs", "expected_field"),
    [
        ("nickname", {"nickname": "x" * 21}, "nickname"),
        ("nickname_control", {"nickname": "曾\n同学"}, "nickname"),
        ("gender", {"gender": "unknown"}, "gender"),
        ("age_low", {"age": 9}, "age"),
        ("age_high", {"age": 101}, "age"),
        ("email_blank_domain", {"email": "user@"}, "email"),
        ("email_no_dot", {"email": "user@localhost"}, "email"),
        ("email_space", {"email": "user name@example.com"}, "email"),
        ("email_double_dot", {"email": "a..b@example.com"}, "email"),
        ("email_long_label", {"email": "a@" + "b" * 64 + ".com"}, "email"),
        ("email_too_long", {"email": "a@" + "b" * 250 + ".com"}, "email"),
        ("student_no_chars", {"student_no": "2023 01"}, "student_no"),
        ("student_no_long", {"student_no": "x" * 33}, "student_no"),
    ],
)
def test_profile_validation_rejects_invalid_fields(
    field: str,
    kwargs: dict[str, object],
    expected_field: str,
) -> None:
    payload: dict[str, object] = {
        "nickname": None,
        "gender": "male",
        "age": 18,
        "email": None,
        "student_no": None,
    }
    payload.update(kwargs)
    with pytest.raises(InvalidProfileField) as caught:
        validate_profile(**payload)  # type: ignore[arg-type]
    assert caught.value.code == "USER_PROFILE_INVALID"
    assert caught.value.field == expected_field
    assert field


def test_profile_name_and_age_boundaries_pass() -> None:
    profile = validate_profile(
        nickname="字" * 20,
        gender="other",
        age=10,
        email="a.b+c@sub.example.cn",
        student_no="A" * 32,
    )
    assert profile.age == 10
    assert validate_profile(
        nickname=None, gender="male", age=100, email=None, student_no=None
    ).age == 100


def test_new_password_length_bounds() -> None:
    validate_new_password("x" * 12)
    validate_new_password("x" * 256)
    for value in ("x" * 11, "x" * 257):
        with pytest.raises(InvalidUserPassword) as caught:
            validate_new_password(value)
        assert caught.value.code == "INVALID_PASSWORD"


def test_preferences_validate_normalizes_time() -> None:
    type_counts = {
        "single_choice": 6,
        "multiple_choice": 3,
        "judge": 3,
        "fill_blank": 3,
        "code_fill": 3,
        "short_answer": 2,
        "coding": 0,
    }
    preferences = validate_preferences(
        {
            "daily_goal": 5,
            "default_question_count": 20,
            "default_difficulty": "advanced",
            "reference_mastery_enabled": False,
            "default_question_type_counts": type_counts,
            "feedback_notice_enabled": False,
            "review_due_notice_enabled": False,
            "daily_reminder_enabled": True,
            "daily_reminder_time": "07:05",
        }
    )
    assert preferences.daily_goal == 5
    assert preferences.default_question_count == 20
    assert preferences.default_difficulty == "advanced"
    assert preferences.reference_mastery_enabled is False
    assert preferences.default_question_type_counts == type_counts
    assert preferences.feedback_notice_enabled is False
    assert preferences.review_due_notice_enabled is False
    assert preferences.daily_reminder_time == "07:05"


def test_preferences_old_payload_resolves_new_fields_to_defaults() -> None:
    old_payload: dict[str, object] = {
        "daily_goal": 30,
        "default_question_count": 10,
        "default_difficulty": "basic",
        "default_export_formats": ["docx"],
        "feedback_notice_enabled": False,
        "daily_reminder_enabled": False,
        "daily_reminder_time": "08:00",
    }
    resolved = resolve_preferences(old_payload)
    assert "default_export_formats" not in resolved.to_dict()
    assert resolved.reference_mastery_enabled is True
    assert resolved.default_question_type_counts is None
    assert resolved.review_due_notice_enabled is True
    assert resolved.daily_goal == 30
    custom_defaults = resolve_preferences(
        old_payload,
        defaults=UserPreferences(reference_mastery_enabled=False),
    )
    assert custom_defaults.reference_mastery_enabled is False


def test_preferences_type_counts_accept_boundaries() -> None:
    counts = {
        "single_choice": 0,
        "multiple_choice": 0,
        "judge": 0,
        "fill_blank": 0,
        "code_fill": 0,
        "short_answer": 0,
        "coding": 5,
    }
    prefs = validate_preferences(
        _preferences_payload(default_question_type_counts=counts)
    )
    assert prefs.default_question_type_counts == counts
    full = validate_preferences(
        _preferences_payload(
            default_question_type_counts={
                **counts,
                "single_choice": 20,
                "coding": 0,
            }
        )
    )
    assert full.default_question_type_counts is not None
    assert sum(full.default_question_type_counts.values()) == 20


def test_preferences_require_all_fields_and_stored_values_resolve_defaults() -> None:
    with pytest.raises(InvalidPreferenceField) as caught:
        validate_preferences({})
    assert caught.value.field == "daily_goal"
    partial = {
        key: value
        for key, value in UserPreferences().to_dict().items()
        if key != "daily_goal"
    }
    with pytest.raises(InvalidPreferenceField) as missing:
        validate_preferences(partial)
    assert missing.value.field == "daily_goal"
    assert resolve_preferences({}) == UserPreferences()
    assert resolve_preferences({"daily_goal": 30}).daily_goal == 30


def _preferences_payload(**overrides: object) -> dict[str, object]:
    payload = UserPreferences().to_dict()
    payload.update(overrides)
    return payload


@pytest.mark.parametrize(
    ("raw", "expected_field"),
    [
        ({"daily_goal": 4}, "daily_goal"),
        ({"daily_goal": 51}, "daily_goal"),
        ({"daily_goal": True}, "daily_goal"),
        ({"daily_goal": "15"}, "daily_goal"),
        ({"default_question_count": 4}, "default_question_count"),
        ({"default_question_count": 21}, "default_question_count"),
        ({"default_difficulty": "master"}, "default_difficulty"),
        ({"default_export_formats": ["pdf"]}, "default_export_formats"),
        ({"feedback_notice_enabled": 1}, "feedback_notice_enabled"),
        ({"daily_reminder_enabled": "yes"}, "daily_reminder_enabled"),
        ({"daily_reminder_time": "7:05"}, "daily_reminder_time"),
        ({"daily_reminder_time": "24:00"}, "daily_reminder_time"),
        ({"daily_reminder_time": "12:60"}, "daily_reminder_time"),
        ({"daily_reminder_enabled": True}, "daily_reminder_time"),
        ({"reference_mastery_enabled": 1}, "reference_mastery_enabled"),
        ({"review_due_notice_enabled": "yes"}, "review_due_notice_enabled"),
        ({"default_question_type_counts": "15"}, "default_question_type_counts"),
        ({"default_question_type_counts": [15]}, "default_question_type_counts"),
        ({"unknown_field": 1}, "unknown_field"),
    ],
)
def test_preferences_reject_invalid_values(
    raw: dict[str, object], expected_field: str
) -> None:
    with pytest.raises(InvalidPreferenceField) as caught:
        validate_preferences(_preferences_payload(**raw))
    assert caught.value.code == "USER_PREFERENCES_INVALID"
    assert caught.value.field == expected_field


def test_preferences_accept_boundaries_and_disabled_reminder_with_time() -> None:
    assert validate_preferences(_preferences_payload(daily_goal=50)).daily_goal == 50
    prefs = validate_preferences(
        _preferences_payload(
            default_question_count=5,
            daily_reminder_enabled=False,
            daily_reminder_time="23:59",
        )
    )
    assert prefs.default_question_count == 5
    assert prefs.daily_reminder_enabled is False
    assert prefs.daily_reminder_time == "23:59"


def test_preferences_type_counts_reject_invalid_values() -> None:
    base_counts = {
        "single_choice": 5,
        "multiple_choice": 0,
        "judge": 0,
        "fill_blank": 0,
        "code_fill": 0,
        "short_answer": 0,
        "coding": 0,
    }
    invalid_values: list[object] = [
        {key: value for key, value in base_counts.items() if key != "coding"},
        {**base_counts, "essay": 1},
        {**base_counts, "single_choice": -1},
        {**base_counts, "single_choice": 21},
        {**base_counts, "single_choice": True},
        {**base_counts, "single_choice": 2.5},
        {**base_counts, "single_choice": 4},
        {**base_counts, "coding": 16},
    ]
    for value in invalid_values:
        with pytest.raises(InvalidPreferenceField) as caught:
            validate_preferences(
                _preferences_payload(default_question_type_counts=value)
            )
        assert caught.value.code == "USER_PREFERENCES_INVALID"
        assert caught.value.field == "default_question_type_counts"


def test_preferences_fields_exclude_export_formats_and_ignore_legacy_value() -> None:
    assert len(PREFERENCE_FIELDS) == 9
    assert "default_export_formats" not in PREFERENCE_FIELDS
    legacy_payload = {
        **UserPreferences().to_dict(),
        "default_export_formats": ["docx", "pdf"],
    }
    with pytest.raises(InvalidPreferenceField) as caught:
        validate_preferences(legacy_payload)
    assert caught.value.field == "default_export_formats"
    resolved = resolve_preferences(legacy_payload)
    assert resolved == UserPreferences()
    assert "default_export_formats" not in resolved.to_dict()


def test_deletion_deadline_is_thirty_days() -> None:
    now = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
    assert deletion_deadline(now) == now + timedelta(days=30)
