"""练习作答模式切换 HTTP 接口集成测试。"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest

from app.core.config import Settings
from app.core.security import PasswordHasher
from app.infrastructure.db import UserRecord
from app.infrastructure.knowledge_models import SubjectRecord
from app.infrastructure.question_models import ExerciseRecord
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "practice mode password"
JWT_SECRET = "practice-mode-jwt-secret-32-bytes"


def migrate(test_database_url: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = test_database_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@dataclass(frozen=True)
class ModeHarness:
    client: httpx.AsyncClient
    app: object
    ongoing: UUID
    submitted: UUID
    abandoned: UUID
    auth: dict[str, str]
    other_auth: dict[str, str]


async def _sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def mode_api(
    empty_test_database: None,
    test_database_url: str,
    tmp_path: Path,
) -> AsyncIterator[ModeHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={
            "database_url": test_database_url,
            "storage_root": tmp_path / "storage",
            "llm_provider": "deterministic_fake",
            "embedding_provider": "deterministic_fake",
            "model_settings_encryption_key": None,
            "jwt_secret": JWT_SECRET,
        }
    )
    app = create_app(settings)
    student, other, subject = uuid4(), uuid4(), uuid4()
    ongoing, submitted, abandoned = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)
    password_hash = PasswordHasher().hash(PASSWORD)
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=student,
                    login="mode-student@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=other,
                    login="mode-other@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
            ]
        )
        await session.flush()
        session.add(
            SubjectRecord(
                id=subject,
                code="python",
                name="Python 程序设计",
                description=None,
                sort_order=0,
                is_active=True,
            )
        )
        await session.flush()
        for exercise_id, status in (
            (ongoing, "ongoing"),
            (submitted, "submitted"),
            (abandoned, "abandoned"),
        ):
            session.add(
                ExerciseRecord(
                    id=exercise_id,
                    user_id=student,
                    subject_id=subject,
                    source="generation",
                    params_snapshot={},
                    status=status,
                    total_count=0,
                    kp_scope_hash=None,
                    correct_count=0 if status == "submitted" else None,
                    started_at=now,
                    submitted_at=now if status == "submitted" else None,
                    offline_mode=False,
                    created_at=now,
                    updated_at=now,
                )
            )
        await session.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        auth = await _sign_in(client, "mode-student@example.com")
        other_auth = await _sign_in(client, "mode-other@example.com")
        yield ModeHarness(
            client=client,
            app=app,
            ongoing=ongoing,
            submitted=submitted,
            abandoned=abandoned,
            auth=auth,
            other_auth=other_auth,
        )
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_mode_defaults_to_practice_and_switches(mode_api: ModeHarness) -> None:
    harness = mode_api
    detail = await harness.client.get(f"/api/v1/exercises/{harness.ongoing}", headers=harness.auth)
    assert detail.status_code == 200
    assert detail.json()["mode"] == "practice"

    switched = await harness.client.put(
        f"/api/v1/exercises/{harness.ongoing}/mode",
        headers=harness.auth,
        json={"mode": "exam"},
    )
    assert switched.status_code == 200
    assert switched.json() == {
        "exercise_id": str(harness.ongoing),
        "mode": "exam",
    }
    # 幂等：重复切换同值仍成功。
    again = await harness.client.put(
        f"/api/v1/exercises/{harness.ongoing}/mode",
        headers=harness.auth,
        json={"mode": "exam"},
    )
    assert again.status_code == 200
    assert again.json()["mode"] == "exam"

    detail = await harness.client.get(f"/api/v1/exercises/{harness.ongoing}", headers=harness.auth)
    assert detail.json()["mode"] == "exam"

    back = await harness.client.put(
        f"/api/v1/exercises/{harness.ongoing}/mode",
        headers=harness.auth,
        json={"mode": "practice"},
    )
    assert back.status_code == 200
    assert back.json()["mode"] == "practice"


@pytest.mark.asyncio
async def test_mode_validation_and_state_errors(mode_api: ModeHarness) -> None:
    harness = mode_api
    invalid = await harness.client.put(
        f"/api/v1/exercises/{harness.ongoing}/mode",
        headers=harness.auth,
        json={"mode": "unknown"},
    )
    assert invalid.status_code == 422

    extra = await harness.client.put(
        f"/api/v1/exercises/{harness.ongoing}/mode",
        headers=harness.auth,
        json={"mode": "exam", "other": 1},
    )
    assert extra.status_code == 422

    for state_id in (harness.submitted, harness.abandoned):
        blocked = await harness.client.put(
            f"/api/v1/exercises/{state_id}/mode",
            headers=harness.auth,
            json={"mode": "exam"},
        )
        assert blocked.status_code == 409
        assert blocked.json()["code"] == "EXERCISE_STATE_INVALID"

    foreign = await harness.client.put(
        f"/api/v1/exercises/{harness.ongoing}/mode",
        headers=harness.other_auth,
        json={"mode": "exam"},
    )
    assert foreign.status_code == 404
    assert foreign.json()["code"] == "EXERCISE_NOT_FOUND"

    unauth = await harness.client.put(
        f"/api/v1/exercises/{harness.ongoing}/mode",
        json={"mode": "exam"},
    )
    assert unauth.status_code == 401
