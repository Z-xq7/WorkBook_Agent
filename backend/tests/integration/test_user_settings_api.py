"""用户设置、改密、导出与注销 HTTP 集成测试。"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select

from app.application.user_purge_worker import purge_due_accounts
from app.core.config import Settings
from app.core.security import PasswordHasher
from app.infrastructure.assistant_models import (
    AssistantConversationRecord,
    AssistantMessageRecord,
    ToolCallRecord,
)
from app.infrastructure.attempt_models import AnswerDraftRecord, AnswerRecord
from app.infrastructure.db import (
    RefreshSessionRecord,
    SecurityEventRecord,
    UserRecord,
)
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    IdempotencyRecord,
    TaskStepRecord,
)
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.mastery_models import MasteryHistoryRecord, MasteryRecord
from app.infrastructure.model_settings_models import (
    UserModelAssignmentRecord,
    UserModelRecord,
)
from app.infrastructure.question_feedback_models import QuestionFeedbackRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.tutor_models import QuestionTutorTurnRecord
from app.infrastructure.user_settings_models import UserSettingsRecord
from app.infrastructure.workbook_export_models import WorkbookFileRecord, WorkbookRecord
from app.infrastructure.wrong_review_models import ReviewPlanRecord, WrongQuestionRecord
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "settings integration password"
SECRET = "settings-integration-secret-32-bytes"
ADMIN_LOGIN = "settings-admin@example.com"
STUDENT1_LOGIN = "settings-s1@example.com"
STUDENT2_LOGIN = "settings-s2@example.com"


def migrate(test_database_url: str, *arguments: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = test_database_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        cwd=BACKEND,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


class MutableClock:
    def __init__(self) -> None:
        self.current = datetime(2026, 12, 26, 4, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self.current


@dataclass(frozen=True)
class SettingsHarness:
    client: httpx.AsyncClient
    app: object
    clock: MutableClock
    settings: Settings
    users: dict[str, UUID]
    auth: dict[str, dict[str, str]]
    refresh: dict[str, str]


async def _sign_in(
    client: httpx.AsyncClient, login: str, password: str = PASSWORD
) -> tuple[dict[str, str], str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": password},
    )
    assert response.status_code == 200, response.text
    token = response.cookies.get("refresh_token")
    assert token
    return {"Authorization": f"Bearer {response.json()['access_token']}"}, token


async def _refresh(harness: SettingsHarness, token: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=harness.app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
        cookies={"refresh_token": token},
    ) as fresh:
        return await fresh.post("/api/v1/auth/refresh")


@pytest.fixture
async def settings_api(
    empty_test_database: None,
    test_database_url: str,
    tmp_path: Path,
) -> AsyncIterator[SettingsHarness]:
    migrate(test_database_url, "upgrade", "head")
    settings = Settings.load().model_copy(
        update={
            "database_url": test_database_url,
            "storage_root": tmp_path / "storage",
            "llm_provider": "deterministic_fake",
            "embedding_provider": "deterministic_fake",
            "model_settings_encryption_key": None,
            "jwt_secret": SECRET,
        }
    )
    clock = MutableClock()
    app = create_app(settings, clock=clock)
    users = {
        "admin": uuid4(),
        "s1": uuid4(),
        "s2": uuid4(),
    }
    password_hash = PasswordHasher().hash(PASSWORD)
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=users["admin"],
                    login=ADMIN_LOGIN,
                    password_hash=password_hash,
                    role="admin",
                    status="active",
                ),
                UserRecord(
                    id=users["s1"],
                    login=STUDENT1_LOGIN,
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=users["s2"],
                    login=STUDENT2_LOGIN,
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
            ]
        )
        await session.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        auth: dict[str, dict[str, str]] = {}
        refresh: dict[str, str] = {}
        for key, login in (
            ("admin", ADMIN_LOGIN),
            ("s1", STUDENT1_LOGIN),
            ("s2", STUDENT2_LOGIN),
        ):
            auth[key], refresh[key] = await _sign_in(client, login)
        yield SettingsHarness(
            client=client,
            app=app,
            clock=clock,
            settings=settings,
            users=users,
            auth=auth,
            refresh=refresh,
        )
    await app.state.engine.dispose()


def _profile_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "nickname": "曾同学",
        "gender": "female",
        "age": 20,
        "email": "bound@example.com",
        "student_no": "2023_01",
    }
    payload.update(overrides)
    return payload


def _preferences_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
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
    payload.update(overrides)
    return payload


def _type_counts(**overrides: object) -> dict[str, object]:
    counts: dict[str, object] = {
        "single_choice": 6,
        "multiple_choice": 3,
        "judge": 2,
        "fill_blank": 2,
        "code_fill": 1,
        "short_answer": 1,
        "coding": 0,
    }
    counts.update(overrides)
    return counts


async def _event_types(harness: SettingsHarness, user_id: UUID) -> list[str]:
    async with harness.app.state.session_factory() as session:  # type: ignore[attr-defined]
        return list(
            await session.scalars(
                select(SecurityEventRecord.event_type)
                .where(SecurityEventRecord.user_id == user_id)
                .order_by(SecurityEventRecord.created_at, SecurityEventRecord.id)
            )
        )


async def test_settings_defaults_authentication_and_profile_validation(
    settings_api: SettingsHarness,
) -> None:
    client = settings_api.client
    unauthorized = await client.get("/api/v1/me/settings")
    assert unauthorized.status_code == 401

    response = await client.get("/api/v1/me/settings", headers=settings_api.auth["s1"])
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "account": {"login": STUDENT1_LOGIN, "role": "student"},
        "profile": {
            "nickname": None,
            "display_name": "settings-s1",
            "gender": "unspecified",
            "age": None,
            "email": None,
            "student_no": None,
        },
        "preferences": _preferences_payload(),
        "deletion": None,
    }

    invalid_cases = [
        ({"nickname": "x" * 21}, "nickname"),
        ({"nickname": "曾\n同学"}, "nickname"),
        ({"gender": "unknown"}, "gender"),
        ({"age": 9}, "age"),
        ({"age": 101}, "age"),
        ({"email": "user@"}, "email"),
        ({"email": "用户@example.com"}, "email"),
        ({"student_no": "2023 01"}, "student_no"),
        ({"student_no": "x" * 33}, "student_no"),
    ]
    for overrides, field in invalid_cases:
        result = await client.put(
            "/api/v1/me/profile",
            headers=settings_api.auth["s1"],
            json=_profile_payload(**overrides),
        )
        assert result.status_code == 422, (overrides, result.text)
        payload = result.json()
        assert payload["code"] == "USER_PROFILE_INVALID"
        assert payload["details"]["field"] == field
        assert payload["message"]

    stale = await client.get("/api/v1/me/settings", headers=settings_api.auth["s1"])
    assert stale.json()["profile"]["nickname"] is None
    assert stale.json()["profile"]["email"] is None

    invalid_shapes = [
        _profile_payload(extra_field="x"),
        {
            "nickname": None,
            "gender": "male",
            "age": 18,
            "email": None,
        },
        {
            "nickname": None,
            "gender": "male",
            "age": "18",
            "email": None,
            "student_no": None,
        },
    ]
    for payload in invalid_shapes:
        result = await client.put(
            "/api/v1/me/profile", headers=settings_api.auth["s1"], json=payload
        )
        assert result.status_code == 422
        assert result.json()["code"] == "VALIDATION_ERROR"

    saved = await client.put(
        "/api/v1/me/profile",
        headers=settings_api.auth["s1"],
        json=_profile_payload(
            nickname="  曾同学  ",
            email=" BOUND@Example.COM ",
            student_no=" 2023_01 ",
            age=100,
        ),
    )
    assert saved.status_code == 200, saved.text
    profile = saved.json()["profile"]
    assert profile == {
        "nickname": "曾同学",
        "display_name": "曾同学",
        "gender": "female",
        "age": 100,
        "email": "bound@example.com",
        "student_no": "2023_01",
    }
    fetched = await client.get("/api/v1/me/settings", headers=settings_api.auth["s1"])
    assert fetched.json()["profile"] == profile
    assert "profile_updated" in await _event_types(settings_api, settings_api.users["s1"])

    reset = await client.put(
        "/api/v1/me/profile",
        headers=settings_api.auth["s1"],
        json=_profile_payload(nickname="   ", email="", student_no=" ", age=None),
    )
    assert reset.status_code == 200
    assert reset.json()["profile"]["nickname"] is None
    assert reset.json()["profile"]["display_name"] == "settings-s1"
    assert reset.json()["profile"]["email"] is None
    assert reset.json()["profile"]["student_no"] is None
    assert reset.json()["profile"]["age"] is None


async def test_email_binding_is_normalized_unique_and_clears(
    settings_api: SettingsHarness,
) -> None:
    client = settings_api.client
    first = await client.put(
        "/api/v1/me/profile",
        headers=settings_api.auth["s2"],
        json=_profile_payload(email="Shared@Example.com"),
    )
    assert first.status_code == 200
    assert first.json()["profile"]["email"] == "shared@example.com"

    conflict = await client.put(
        "/api/v1/me/profile",
        headers=settings_api.auth["s1"],
        json=_profile_payload(email="SHARED@example.COM"),
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "EMAIL_ALREADY_IN_USE"

    mine = await client.put(
        "/api/v1/me/profile",
        headers=settings_api.auth["s1"],
        json=_profile_payload(email="s1@example.com"),
    )
    assert mine.status_code == 200
    same_again = await client.put(
        "/api/v1/me/profile",
        headers=settings_api.auth["s1"],
        json=_profile_payload(email="S1@example.com"),
    )
    assert same_again.status_code == 200
    assert same_again.json()["profile"]["email"] == "s1@example.com"

    cleared = await client.put(
        "/api/v1/me/profile",
        headers=settings_api.auth["s2"],
        json=_profile_payload(email=None),
    )
    assert cleared.status_code == 200
    assert cleared.json()["profile"]["email"] is None

    claimed = await client.put(
        "/api/v1/me/profile",
        headers=settings_api.auth["s1"],
        json=_profile_payload(email="shared@example.com"),
    )
    assert claimed.status_code == 200
    assert claimed.json()["profile"]["email"] == "shared@example.com"


async def test_preferences_update_normalization_and_validation(
    settings_api: SettingsHarness,
) -> None:
    client = settings_api.client
    updated = await client.put(
        "/api/v1/me/preferences",
        headers=settings_api.auth["s1"],
        json=_preferences_payload(
            daily_goal=5,
            default_question_count=20,
            default_difficulty="advanced",
            reference_mastery_enabled=False,
            default_question_type_counts=_type_counts(),
            feedback_notice_enabled=False,
            review_due_notice_enabled=False,
            daily_reminder_enabled=True,
            daily_reminder_time="07:05",
        ),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["preferences"] == _preferences_payload(
        daily_goal=5,
        default_question_count=20,
        default_difficulty="advanced",
        reference_mastery_enabled=False,
        default_question_type_counts=_type_counts(),
        feedback_notice_enabled=False,
        review_due_notice_enabled=False,
        daily_reminder_enabled=True,
        daily_reminder_time="07:05",
    )

    invalid_cases = [
        ({"daily_goal": 4}, "daily_goal"),
        ({"daily_goal": 51}, "daily_goal"),
        ({"default_question_count": 4}, "default_question_count"),
        ({"default_question_count": 21}, "default_question_count"),
        ({"default_difficulty": "master"}, "default_difficulty"),
        ({"default_export_formats": ["pdf"]}, "default_export_formats"),
        ({"reference_mastery_enabled": 1}, "reference_mastery_enabled"),
        (
            {"default_question_type_counts": _type_counts(single_choice=8, coding=5)},
            "default_question_type_counts",
        ),
        ({"feedback_notice_enabled": 1}, "feedback_notice_enabled"),
        ({"review_due_notice_enabled": "yes"}, "review_due_notice_enabled"),
        ({"daily_reminder_enabled": "yes"}, "daily_reminder_enabled"),
        ({"daily_reminder_enabled": True, "daily_reminder_time": None}, "daily_reminder_time"),
        ({"daily_reminder_time": "7:05"}, "daily_reminder_time"),
        ({"daily_reminder_time": "24:00"}, "daily_reminder_time"),
    ]
    for overrides, field in invalid_cases:
        result = await client.put(
            "/api/v1/me/preferences",
            headers=settings_api.auth["s1"],
            json=_preferences_payload(**overrides),
        )
        assert result.status_code == 422, (overrides, result.text)
        payload = result.json()
        if payload["code"] == "USER_PREFERENCES_INVALID":
            assert payload["details"]["field"] == field
        else:
            assert payload["code"] == "VALIDATION_ERROR"

    for bad_payload in (
        {key: value for key, value in _preferences_payload().items() if key != "daily_goal"},
        _preferences_payload(extra="x"),
    ):
        result = await client.put(
            "/api/v1/me/preferences",
            headers=settings_api.auth["s1"],
            json=bad_payload,
        )
        assert result.status_code == 422
        assert result.json()["code"] == "VALIDATION_ERROR"

    unchanged = await client.get("/api/v1/me/settings", headers=settings_api.auth["s1"])
    assert unchanged.json()["preferences"]["daily_goal"] == 5
    assert unchanged.json()["preferences"]["daily_reminder_time"] == "07:05"
    assert "preferences_updated" in await _event_types(
        settings_api, settings_api.users["s1"]
    )


async def test_legacy_export_format_preference_is_ignored_and_cleared(
    settings_api: SettingsHarness,
) -> None:
    client = settings_api.client
    saved = await client.put(
        "/api/v1/me/preferences",
        headers=settings_api.auth["s1"],
        json=_preferences_payload(),
    )
    assert saved.status_code == 200, saved.text
    async with settings_api.app.state.session_factory() as session:
        record = await session.scalar(
            select(UserSettingsRecord).where(
                UserSettingsRecord.user_id == settings_api.users["s1"]
            )
        )
        assert record is not None
        record.preferences = {
            **record.preferences,
            "default_export_formats": ["docx", "pdf"],
        }
        await session.commit()
    loaded = await client.get(
        "/api/v1/me/settings", headers=settings_api.auth["s1"]
    )
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["preferences"] == _preferences_payload()
    assert "default_export_formats" not in loaded.json()["preferences"]
    updated = await client.put(
        "/api/v1/me/preferences",
        headers=settings_api.auth["s1"],
        json=_preferences_payload(daily_goal=30),
    )
    assert updated.status_code == 200, updated.text
    async with settings_api.app.state.session_factory() as session:
        record = await session.scalar(
            select(UserSettingsRecord).where(
                UserSettingsRecord.user_id == settings_api.users["s1"]
            )
        )
        assert record is not None
        assert "default_export_formats" not in record.preferences
        assert record.preferences["daily_goal"] == 30


async def test_password_change_validates_revokes_all_sessions_and_allows_relogin(
    settings_api: SettingsHarness,
) -> None:
    client = settings_api.client
    second_auth, second_refresh = await _sign_in(client, STUDENT1_LOGIN)
    new_password = "a brand new student password 2026"

    wrong_current = await client.post(
        "/api/v1/me/password",
        headers=settings_api.auth["s1"],
        json={"current_password": "not the password", "new_password": new_password},
    )
    assert wrong_current.status_code == 400
    assert wrong_current.json()["code"] == "CURRENT_PASSWORD_INVALID"

    short = await client.post(
        "/api/v1/me/password",
        headers=settings_api.auth["s1"],
        json={"current_password": PASSWORD, "new_password": "x" * 11},
    )
    assert short.status_code == 422
    assert short.json()["code"] == "INVALID_PASSWORD"

    unchanged = await client.post(
        "/api/v1/me/password",
        headers=settings_api.auth["s1"],
        json={"current_password": PASSWORD, "new_password": PASSWORD},
    )
    assert unchanged.status_code == 422
    assert unchanged.json()["code"] == "PASSWORD_UNCHANGED"

    still_valid = await client.get("/api/v1/me", headers=settings_api.auth["s1"])
    assert still_valid.status_code == 200

    changed = await client.post(
        "/api/v1/me/password",
        headers=settings_api.auth["s1"],
        json={"current_password": PASSWORD, "new_password": new_password},
    )
    assert changed.status_code == 204
    assert changed.content == b""

    for auth in (settings_api.auth["s1"], second_auth):
        denied = await client.get("/api/v1/me", headers=auth)
        assert denied.status_code == 401
    for token in (settings_api.refresh["s1"], second_refresh):
        refreshed = await _refresh(settings_api, token)
        assert refreshed.status_code == 401

    other_still_works = await client.get("/api/v1/me", headers=settings_api.auth["s2"])
    assert other_still_works.status_code == 200

    old_login = await client.post(
        "/api/v1/auth/login", json={"login": STUDENT1_LOGIN, "password": PASSWORD}
    )
    assert old_login.status_code == 401
    new_auth, _ = await _sign_in(client, STUDENT1_LOGIN, new_password)
    assert (await client.get("/api/v1/me/settings", headers=new_auth)).status_code == 200

    events = await _event_types(settings_api, settings_api.users["s1"])
    assert "password_change_failed" in events
    assert "password_changed" in events


async def test_deletion_request_cancel_idempotency_and_admin_forbidden(
    settings_api: SettingsHarness,
) -> None:
    client = settings_api.client

    admin_denied = await client.post(
        "/api/v1/me/deletion",
        headers=settings_api.auth["admin"],
        json={"password": PASSWORD},
    )
    assert admin_denied.status_code == 403
    assert admin_denied.json()["code"] == "ADMIN_DELETION_FORBIDDEN"

    wrong_password = await client.post(
        "/api/v1/me/deletion",
        headers=settings_api.auth["s1"],
        json={"password": "wrong password value"},
    )
    assert wrong_password.status_code == 400
    assert wrong_password.json()["code"] == "CURRENT_PASSWORD_INVALID"

    requested = await client.post(
        "/api/v1/me/deletion",
        headers=settings_api.auth["s1"],
        json={"password": PASSWORD},
    )
    assert requested.status_code == 200, requested.text
    deletion = requested.json()["deletion"]
    assert deletion is not None
    expected_requested = settings_api.clock.current
    assert datetime.fromisoformat(deletion["requested_at"]) == expected_requested
    assert datetime.fromisoformat(deletion["scheduled_at"]) == expected_requested + timedelta(
        days=30
    )

    revoked = await client.get("/api/v1/me", headers=settings_api.auth["s1"])
    assert revoked.status_code == 401
    revoked_refresh = await _refresh(settings_api, settings_api.refresh["s1"])
    assert revoked_refresh.status_code == 401

    pending_auth, pending_refresh = await _sign_in(client, STUDENT1_LOGIN)
    pending_view = await client.get("/api/v1/me/settings", headers=pending_auth)
    assert pending_view.status_code == 200
    assert pending_view.json()["deletion"] == deletion

    cancelled = await client.post(
        "/api/v1/me/deletion/cancel", headers=pending_auth
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["deletion"] is None
    cancelled_again = await client.post(
        "/api/v1/me/deletion/cancel", headers=pending_auth
    )
    assert cancelled_again.status_code == 200
    assert cancelled_again.json()["deletion"] is None
    cancel_refresh = await _refresh(settings_api, pending_refresh)
    assert cancel_refresh.status_code == 200

    settings_api.clock.current += timedelta(days=2)
    again_auth, _ = await _sign_in(client, STUDENT1_LOGIN)
    second_request = await client.post(
        "/api/v1/me/deletion", headers=again_auth, json={"password": PASSWORD}
    )
    assert second_request.status_code == 200
    second_deletion = second_request.json()["deletion"]
    assert second_deletion["requested_at"] != deletion["requested_at"]

    settings_api.clock.current += timedelta(days=3)
    repeat_auth, _ = await _sign_in(client, STUDENT1_LOGIN)
    repeated = await client.post(
        "/api/v1/me/deletion", headers=repeat_auth, json={"password": PASSWORD}
    )
    assert repeated.status_code == 200
    assert repeated.json()["deletion"] == second_deletion

    events = await _event_types(settings_api, settings_api.users["s1"])
    assert events.count("account_deletion_requested") == 2
    assert events.count("account_deletion_cancelled") == 1
    assert events.count("account_deletion_request_failed") == 1


async def test_export_endpoint_defaults_headers_and_event(
    settings_api: SettingsHarness,
) -> None:
    client = settings_api.client
    unauthorized = await client.get("/api/v1/me/export")
    assert unauthorized.status_code == 401

    response = await client.get("/api/v1/me/export", headers=settings_api.auth["s1"])
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json; charset=utf-8"
    assert response.headers["content-disposition"] == (
        'attachment; filename="workbook-data-20261226.json"'
    )
    assert response.headers["cache-control"] == "no-store"
    payload = response.json()
    assert payload["exported_at"] == "2026-12-26T04:00:00+00:00"
    assert payload["account"] == {
        "login": STUDENT1_LOGIN,
        "role": "student",
        "created_at": payload["account"]["created_at"],
    }
    assert payload["profile"]["display_name"] == "settings-s1"
    assert payload["preferences"] == _preferences_payload()
    assert payload["deletion"] is None
    for key in (
        "exercises",
        "answer_drafts",
        "answer_records",
        "wrong_questions",
        "review_plans",
        "masteries",
        "mastery_history",
        "reference_grades",
        "question_feedbacks",
        "assistant_conversations",
        "tutor_turns",
        "workbook_exports",
        "model_settings",
        "preset_paper_attempts",
    ):
        assert payload[key] == []
    assert payload["model_assignments"] == {"generation": None, "assistant": None}
    text = response.text
    assert "password_hash" not in text
    assert "api_key" not in text
    assert "refresh_token" not in text
    assert "data_exported" in await _event_types(settings_api, settings_api.users["s1"])

    counts = _type_counts(single_choice=5, multiple_choice=3, coding=2)
    updated = await client.put(
        "/api/v1/me/preferences",
        headers=settings_api.auth["s1"],
        json=_preferences_payload(default_question_type_counts=counts),
    )
    assert updated.status_code == 200, updated.text
    exported = await client.get(
        "/api/v1/me/export", headers=settings_api.auth["s1"]
    )
    assert exported.status_code == 200
    assert exported.json()["preferences"]["default_question_type_counts"] == counts
    assert exported.json()["preferences"]["reference_mastery_enabled"] is True
    assert exported.json()["preferences"]["review_due_notice_enabled"] is True


async def test_settings_persist_in_database_rows(
    settings_api: SettingsHarness,
) -> None:
    client = settings_api.client
    await client.put(
        "/api/v1/me/profile",
        headers=settings_api.auth["s1"],
        json=_profile_payload(),
    )
    await client.put(
        "/api/v1/me/preferences",
        headers=settings_api.auth["s1"],
        json=_preferences_payload(feedback_notice_enabled=False),
    )
    async with settings_api.app.state.session_factory() as session:  # type: ignore[attr-defined]
        count = await session.scalar(select(func.count()).select_from(UserSettingsRecord))
        row = await session.scalar(
            select(UserSettingsRecord).where(UserSettingsRecord.user_id == settings_api.users["s1"])
        )
        assert count == 1
        assert row is not None
        assert row.nickname == "曾同学"
        assert row.email == "bound@example.com"
        assert row.preferences["feedback_notice_enabled"] is False


@dataclass(frozen=True)
class SeedIds:
    subject_id: UUID
    kp_id: UUID
    s1_exercise: UUID
    s1_public_question: UUID
    s1_private_question: UUID
    s2_exercise: UUID
    s2_question: UUID
    storage_key: str
    workbook_id: UUID
    task_id: UUID


def _question(
    *,
    question_id: UUID,
    subject_id: UUID,
    owner_id: UUID,
    visibility: str,
    status: str,
    stem: str,
) -> QuestionRecord:
    return QuestionRecord(
        id=question_id,
        subject_id=subject_id,
        type="single_choice",
        stem=stem,
        normalized_stem_hash=uuid4().hex + uuid4().hex,
        options=[
            {"key": "A", "text": "选项 A"},
            {"key": "B", "text": "选项 B"},
        ],
        answer={"correct_keys": ["A"]},
        analysis="解析",
        error_cause_hint="概念",
        difficulty="basic",
        bloom_level="understand",
        self_assessed_difficulty="basic",
        payload={},
        owner_id=owner_id,
        visibility=visibility,
        source="ai",
        source_model="deepseek-flash",
        quality_score=Decimal("4.50"),
        quality_detail={},
        status=status,
        version=1,
        embedding=None,
        embedding_model=None,
        embedding_dimension=None,
        is_deleted=False,
        created_by=owner_id,
    )


async def _seed_full_activity(harness: SettingsHarness) -> SeedIds:
    s1 = harness.users["s1"]
    s2 = harness.users["s2"]
    subject_id = uuid4()
    chapter_id = uuid4()
    kp_id = uuid4()
    q_public = uuid4()
    q_private = uuid4()
    q_other = uuid4()
    s1_exercise = uuid4()
    s1_item = uuid4()
    s1_answer = uuid4()
    s2_exercise = uuid4()
    s2_item = uuid4()
    s2_answer = uuid4()
    wrong_id = uuid4()
    plan_id = uuid4()
    mastery_id = uuid4()
    history_id = uuid4()
    feedback_id = uuid4()
    tutor_turn_id = uuid4()
    conversation_id = uuid4()
    message_id = uuid4()
    tool_call_id = uuid4()
    task_id = uuid4()
    workbook_id = uuid4()
    workbook_file_id = uuid4()
    model_setting_id = uuid4()
    step_id = uuid4()
    idempotency_id = uuid4()
    storage_key = "exports/20261226/s1-question.docx"
    file_path = harness.settings.storage_root / "exports" / "20261226" / "s1-question.docx"
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_bytes(b"docx-payload")
    keep_path = harness.settings.storage_root / "exports" / "keep.txt"
    keep_path.write_bytes(b"keep")
    now = harness.clock.now()

    async with harness.app.state.session_factory() as session:  # type: ignore[attr-defined]
        session.add(
            SubjectRecord(
                id=subject_id,
                code="python-us",
                name="Python 程序设计",
                sort_order=0,
                is_active=True,
            )
        )
        await session.flush()
        session.add(
            ChapterRecord(
                id=chapter_id,
                subject_id=subject_id,
                code="basics",
                name="基础语法",
                sort_order=0,
                is_active=True,
            )
        )
        await session.flush()
        session.add_all(
            [
                KnowledgePointRecord(
                    id=kp_id,
                    subject_id=subject_id,
                    chapter_id=chapter_id,
                    code="vars",
                    name="变量",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand"],
                    sort_order=0,
                    is_active=True,
                ),
                _question(
                    question_id=q_public,
                    subject_id=subject_id,
                    owner_id=s1,
                    visibility="public",
                    status="active",
                    stem="公开题目",
                ),
                _question(
                    question_id=q_private,
                    subject_id=subject_id,
                    owner_id=s1,
                    visibility="private",
                    status="auto_passed",
                    stem="私有题目",
                ),
                _question(
                    question_id=q_other,
                    subject_id=subject_id,
                    owner_id=s2,
                    visibility="private",
                    status="auto_passed",
                    stem="他人题目",
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                QuestionKnowledgePointRecord(
                    question_id=q_public,
                    knowledge_point_id=kp_id,
                    subject_id=subject_id,
                    is_primary=True,
                ),
                QuestionKnowledgePointRecord(
                    question_id=q_private,
                    knowledge_point_id=kp_id,
                    subject_id=subject_id,
                    is_primary=True,
                ),
                ExerciseRecord(
                    id=s1_exercise,
                    user_id=s1,
                    subject_id=subject_id,
                    source="generation",
                    params_snapshot={"count": 1},
                    status="submitted",
                    total_count=1,
                    kp_scope_hash=None,
                    correct_count=0,
                    started_at=now,
                    submitted_at=now,
                    offline_mode=False,
                ),
                ExerciseRecord(
                    id=s2_exercise,
                    user_id=s2,
                    subject_id=subject_id,
                    source="generation",
                    params_snapshot={"count": 1},
                    status="submitted",
                    total_count=1,
                    kp_scope_hash=None,
                    correct_count=0,
                    started_at=now,
                    submitted_at=now,
                    offline_mode=False,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                ExerciseItemRecord(
                    id=s1_item,
                    exercise_id=s1_exercise,
                    question_id=q_public,
                    snapshot={"stem": "公开题目"},
                    seq=1,
                ),
                ExerciseItemRecord(
                    id=s2_item,
                    exercise_id=s2_exercise,
                    question_id=q_other,
                    snapshot={"stem": "他人题目"},
                    seq=1,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                AnswerRecord(
                    id=s1_answer,
                    user_id=s1,
                    question_id=q_public,
                    exercise_item_id=s1_item,
                    answer={"selected_keys": ["B"]},
                    is_correct=False,
                    score=Decimal("0.000"),
                    error_cause="concept",
                    difficulty="basic",
                    bloom_level="understand",
                    attribution={"decision": "self_weak"},
                    is_review=False,
                    duration_ms=1200,
                ),
                AnswerRecord(
                    id=s2_answer,
                    user_id=s2,
                    question_id=q_other,
                    exercise_item_id=s2_item,
                    answer={"selected_keys": ["B"]},
                    is_correct=False,
                    score=Decimal("0.000"),
                    difficulty="basic",
                    bloom_level="understand",
                    is_review=False,
                ),
                AnswerDraftRecord(
                    exercise_item_id=s1_item,
                    exercise_id=s1_exercise,
                    user_id=s1,
                    answer={"selected_keys": ["B"]},
                    marked_for_review=True,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                WrongQuestionRecord(
                    id=wrong_id,
                    user_id=s1,
                    question_id=q_public,
                    last_exercise_item_id=s1_item,
                    last_answer_record_id=s1_answer,
                    wrong_count=1,
                    error_cause="concept",
                    interval_round=0,
                    consecutive_correct=0,
                    status="active",
                    is_favorite=True,
                ),
                MasteryRecord(
                    id=mastery_id,
                    user_id=s1,
                    knowledge_point_id=kp_id,
                    bloom_level="understand",
                    value=Decimal("0.200"),
                    version=1,
                ),
                MasteryHistoryRecord(
                    id=history_id,
                    user_id=s1,
                    knowledge_point_id=kp_id,
                    bloom_level="understand",
                    answer_record_id=s1_answer,
                    before_value=Decimal("0.300"),
                    after_value=Decimal("0.200"),
                    window_rate=Decimal("0.000"),
                    params_snapshot={"initial": "0.3"},
                ),
                QuestionFeedbackRecord(
                    id=feedback_id,
                    question_id=q_public,
                    user_id=s1,
                    exercise_id=s1_exercise,
                    feedback_type="ambiguous_stem",
                    description="题干有歧义",
                    status="pending",
                ),
                QuestionTutorTurnRecord(
                    id=tutor_turn_id,
                    user_id=s1,
                    exercise_id=s1_exercise,
                    question_id=q_public,
                    kind="hint",
                    mode="hint",
                    level=1,
                    assistant_content="先回顾变量定义",
                    model="deepseek-flash",
                ),
                GenerationTaskRecord(
                    id=task_id,
                    user_id=s1,
                    task_type="export",
                    task_group="export",
                    status="succeeded",
                    params={"source": "exercise"},
                ),
                AssistantConversationRecord(
                    id=conversation_id, user_id=s1, title="我的会话", status="active"
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                ReviewPlanRecord(
                    id=plan_id,
                    user_id=s1,
                    wrong_question_id=wrong_id,
                    round=1,
                    due_date=date(2026, 12, 27),
                    status="pending",
                ),
                AssistantMessageRecord(
                    id=message_id,
                    conversation_id=conversation_id,
                    seq=1,
                    role="user",
                    content="请帮我看看学情",
                ),
                ToolCallRecord(
                    id=tool_call_id,
                    conversation_id=conversation_id,
                    message_id=message_id,
                    user_id=s1,
                    seq=1,
                    tool_name="query_learning_state",
                    args={"scope": "all"},
                    status="succeeded",
                    result_summary="查询成功",
                ),
                TaskStepRecord(
                    id=step_id,
                    task_id=task_id,
                    question_index=1,
                    stage="persisting",
                    status="passed",
                    attempt=0,
                    detail={},
                ),
                WorkbookRecord(
                    id=workbook_id,
                    user_id=s1,
                    subject_id=subject_id,
                    subject_name="Python 程序设计",
                    source="exercise",
                    source_id=s1_exercise,
                    title="测试组卷",
                    formats=["docx"],
                    item_count=1,
                    replaced_count=0,
                    snapshot={"items": []},
                    task_id=task_id,
                ),
                UserModelRecord(
                    id=model_setting_id,
                    user_id=s1,
                    name="生成模型",
                    api_base="https://api.example.com/v1",
                    model="custom-model",
                    api_key_ciphertext=b"cipher-secret",
                    last_tested_at=None,
                    created_at=now,
                    updated_at=now,
                ),
                IdempotencyRecord(
                    id=idempotency_id,
                    user_id=s1,
                    operation="test.operation",
                    idempotency_key="k" * 16,
                    request_hash="h" * 64,
                    resource_type="task",
                    resource_id=task_id,
                    response_snapshot={},
                    expires_at=now + timedelta(days=1),
                ),
            ]
        )
        await session.flush()
        session.add(
            UserModelAssignmentRecord(
                user_id=s1,
                generation_model_id=model_setting_id,
                assistant_model_id=None,
                updated_at=now,
            )
        )
        session.add(
            WorkbookFileRecord(
                id=workbook_file_id,
                workbook_id=workbook_id,
                kind="question",
                format="docx",
                storage_key=storage_key,
                size_bytes=12,
            )
        )
        await session.commit()
    return SeedIds(
        subject_id=subject_id,
        kp_id=kp_id,
        s1_exercise=s1_exercise,
        s1_public_question=q_public,
        s1_private_question=q_private,
        s2_exercise=s2_exercise,
        s2_question=q_other,
        storage_key=storage_key,
        workbook_id=workbook_id,
        task_id=task_id,
    )


async def test_export_contains_only_own_data_and_redacts_secrets(
    settings_api: SettingsHarness,
) -> None:
    seed = await _seed_full_activity(settings_api)
    await settings_api.client.put(
        "/api/v1/me/profile",
        headers=settings_api.auth["s1"],
        json=_profile_payload(),
    )
    await settings_api.client.put(
        "/api/v1/me/preferences",
        headers=settings_api.auth["s1"],
        json=_preferences_payload(daily_goal=30),
    )
    response = await settings_api.client.get(
        "/api/v1/me/export", headers=settings_api.auth["s1"]
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["profile"]["nickname"] == "曾同学"
    assert payload["preferences"]["daily_goal"] == 30
    s1 = str(settings_api.users["s1"])
    s2 = str(settings_api.users["s2"])

    assert [item["id"] for item in payload["exercises"]] == [str(seed.s1_exercise)]
    assert payload["exercises"][0]["user_id"] == s1
    assert [item["id"] for item in payload["exercises"][0]["items"]] == [
        payload["exercises"][0]["items"][0]["id"]
    ]
    assert payload["exercises"][0]["items"][0]["snapshot"] == {"stem": "公开题目"}
    assert [item["exercise_id"] for item in payload["answer_drafts"]] == [str(seed.s1_exercise)]
    assert len(payload["answer_records"]) == 1
    assert payload["answer_records"][0]["user_id"] == s1
    assert payload["answer_records"][0]["attribution"] == {"decision": "self_weak"}
    assert len(payload["wrong_questions"]) == 1
    assert len(payload["review_plans"]) == 1
    assert len(payload["masteries"]) == 1
    assert len(payload["mastery_history"]) == 1
    assert len(payload["question_feedbacks"]) == 1
    assert len(payload["tutor_turns"]) == 1
    assert len(payload["assistant_conversations"]) == 1
    conversation = payload["assistant_conversations"][0]
    assert conversation["user_id"] == s1
    assert [message["content"] for message in conversation["messages"]] == ["请帮我看看学情"]
    assert [call["tool_name"] for call in conversation["tool_calls"]] == [
        "query_learning_state"
    ]
    assert len(payload["workbook_exports"]) == 1
    exported_workbook = payload["workbook_exports"][0]
    assert exported_workbook["id"] == str(seed.workbook_id)
    assert len(exported_workbook["files"]) == 1
    assert "storage_key" not in exported_workbook["files"][0]
    assert payload["model_settings"] == [
        {
            "id": payload["model_settings"][0]["id"],
            "name": "生成模型",
            "api_base": "https://api.example.com/v1",
            "model": "custom-model",
            "last_tested_at": None,
            "created_at": payload["model_settings"][0]["created_at"],
            "updated_at": payload["model_settings"][0]["updated_at"],
        }
    ]
    assert payload["model_assignments"] == {
        "generation": payload["model_settings"][0]["id"],
        "assistant": None,
    }
    text = response.text
    for forbidden in (
        "password_hash",
        "api_key_ciphertext",
        "cipher-secret",
        "storage_key",
        "exports/20261226",
        "s2",
        str(seed.s2_exercise),
        str(seed.s2_question),
        s2,
    ):
        assert forbidden not in text


async def test_due_account_purge_removes_learning_data_and_tombstones_user(
    settings_api: SettingsHarness,
) -> None:
    seed = await _seed_full_activity(settings_api)
    file_path = settings_api.settings.storage_root / seed.storage_key
    assert file_path.exists()
    s1 = settings_api.users["s1"]
    s2 = settings_api.users["s2"]

    async with settings_api.app.state.session_factory() as session:  # type: ignore[attr-defined]
        session.add(
            SecurityEventRecord(
                id=uuid4(),
                user_id=None,
                login_name=STUDENT1_LOGIN,
                event_type="login_failed",
                trace_id="purge-anonymize-trace",
                detail={},
            )
        )
        await session.commit()

    before_due = await purge_due_accounts(settings_api.settings, settings_api.clock)
    assert before_due.scanned == 0
    assert before_due.purged == 0

    requested = await settings_api.client.post(
        "/api/v1/me/deletion",
        headers=settings_api.auth["s1"],
        json={"password": PASSWORD},
    )
    assert requested.status_code == 200
    scheduled_at = datetime.fromisoformat(requested.json()["deletion"]["scheduled_at"])

    settings_api.clock.current = scheduled_at - timedelta(seconds=1)
    not_yet = await purge_due_accounts(settings_api.settings, settings_api.clock)
    assert not_yet.scanned == 0
    assert not_yet.purged == 0

    settings_api.clock.current = scheduled_at + timedelta(seconds=1)
    summary = await purge_due_accounts(settings_api.settings, settings_api.clock)
    assert (summary.scanned, summary.purged, summary.failed) == (1, 1, 0)

    async with settings_api.app.state.session_factory() as session:  # type: ignore[attr-defined]
        user = await session.get(UserRecord, s1)
        assert user is not None
        assert user.status == "disabled"
        assert user.login == f"deleted-{s1.hex}"
        assert user.password_hash == "!disabled"
        for model in (
            UserSettingsRecord,
            RefreshSessionRecord,
            UserModelAssignmentRecord,
            UserModelRecord,
            ExerciseRecord,
            AnswerDraftRecord,
            AnswerRecord,
            WrongQuestionRecord,
            ReviewPlanRecord,
            MasteryRecord,
            MasteryHistoryRecord,
            QuestionFeedbackRecord,
            QuestionTutorTurnRecord,
            AssistantConversationRecord,
            ToolCallRecord,
            WorkbookRecord,
            GenerationTaskRecord,
            TaskStepRecord,
            IdempotencyRecord,
        ):
            column = getattr(model, "user_id", None)
            if column is None:
                continue
            count = await session.scalar(
                select(func.count()).select_from(model).where(column == s1)
            )
            assert count == 0, model.__tablename__
        assert await session.get(QuestionRecord, seed.s1_private_question) is None
        public_question = await session.get(QuestionRecord, seed.s1_public_question)
        assert public_question is not None
        assert public_question.owner_id == s1
        other_question = await session.get(QuestionRecord, seed.s2_question)
        assert other_question is not None
        s2_exercise = await session.get(ExerciseRecord, seed.s2_exercise)
        assert s2_exercise is not None
        assert (await session.get(UserRecord, s2)) is not None
        events = list(
            await session.scalars(
                select(SecurityEventRecord).where(SecurityEventRecord.user_id == s1)
            )
        )
        assert any(event.event_type == "account_purged" for event in events)
        assert all(event.login_name is None for event in events)
        lingering_logins = await session.scalar(
            select(func.count())
            .select_from(SecurityEventRecord)
            .where(SecurityEventRecord.login_name == STUDENT1_LOGIN)
        )
        assert lingering_logins == 0

    assert not file_path.exists()
    assert (settings_api.settings.storage_root / "exports" / "keep.txt").exists()

    repeat = await purge_due_accounts(settings_api.settings, settings_api.clock)
    assert (repeat.scanned, repeat.purged, repeat.failed) == (0, 0, 0)

    old_login = await settings_api.client.post(
        "/api/v1/auth/login",
        json={"login": STUDENT1_LOGIN, "password": PASSWORD},
    )
    assert old_login.status_code == 401
    tombstone_login = await settings_api.client.post(
        "/api/v1/auth/login",
        json={"login": f"deleted-{s1.hex}", "password": PASSWORD},
    )
    assert tombstone_login.status_code == 401
