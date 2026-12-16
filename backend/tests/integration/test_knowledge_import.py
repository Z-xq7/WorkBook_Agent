from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import asyncpg
import httpx
import pytest

from app.application.accounts import AccountService, CreateAccount
from app.core.config import Settings
from app.core.security import PasswordHasher
from app.domain.accounts import Role
from app.infrastructure.db import SqlAlchemyAccountStore
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "knowledge"
PASSWORD = "knowledge import integration password"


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


@pytest.fixture
async def import_api(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[tuple[httpx.AsyncClient, dict[str, str], str]]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    app = create_app(settings)
    async with app.state.session_factory() as session:
        accounts = AccountService(SqlAlchemyAccountStore(session), PasswordHasher())
        await accounts.create_account(
            CreateAccount("import-admin@example.com", Role.ADMIN, PASSWORD)
        )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        login = await client.post(
            "/api/v1/auth/login",
            json={"login": "import-admin@example.com", "password": PASSWORD},
        )
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        yield client, headers, test_database_url
    await app.state.engine.dispose()


async def import_content(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    content: bytes,
    *,
    mode: str,
    content_type: str = "application/json",
):
    return await client.post(
        f"/api/v1/admin/knowledge/import?mode={mode}",
        headers={**headers, "content-type": content_type},
        content=content,
    )


@pytest.mark.asyncio
async def test_preview_is_read_only_and_commit_is_atomic(import_api) -> None:
    client, headers, database_url = import_api
    content = (FIXTURES / "python-course.json").read_bytes()

    preview = await import_content(client, headers, content, mode="preview")
    assert preview.status_code == 200
    assert preview.json()["valid"] is True
    assert preview.json()["counts"] == {
        "chapters": 2,
        "knowledge_points": 4,
        "relations": 3,
    }
    assert preview.json()["issues"] == []

    connection = await asyncpg.connect(
        database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        assert await connection.fetchval("SELECT count(*) FROM subjects") == 0
        assert await connection.fetchval("SELECT count(*) FROM chapters") == 0
        assert await connection.fetchval("SELECT count(*) FROM knowledge_points") == 0
        assert await connection.fetchval("SELECT count(*) FROM kp_relations") == 0
        assert (
            await connection.fetchval(
                "SELECT count(*) FROM audit_logs WHERE action = 'knowledge_import'"
            )
            == 0
        )
    finally:
        await connection.close()

    committed = await import_content(client, headers, content, mode="commit")
    assert committed.status_code == 200
    assert committed.json()["code"] == "python-programming"
    assert committed.json()["subject_id"]

    connection = await asyncpg.connect(
        database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        assert await connection.fetchval("SELECT count(*) FROM subjects") == 1
        assert await connection.fetchval("SELECT count(*) FROM chapters") == 2
        assert await connection.fetchval("SELECT count(*) FROM knowledge_points") == 4
        assert await connection.fetchval("SELECT count(*) FROM kp_relations") == 3
        assert (
            await connection.fetchval(
                "SELECT count(*) FROM audit_logs WHERE action = 'knowledge_import'"
            )
            == 1
        )
    finally:
        await connection.close()

    duplicate = await import_content(client, headers, content, mode="commit")
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "KNOWLEDGE_CODE_CONFLICT"
    preview_duplicate = await import_content(client, headers, content, mode="preview")
    assert preview_duplicate.status_code == 200
    assert preview_duplicate.json()["valid"] is False
    assert preview_duplicate.json()["issues"][0]["code"] == "COURSE_EXISTS"


@pytest.mark.asyncio
async def test_invalid_late_relation_rolls_back_the_entire_course(import_api) -> None:
    client, headers, database_url = import_api
    content = (
        (FIXTURES / "python-course.json")
        .read_bytes()
        .replace(
            b'"knowledge_point_code": "loops.break"',
            b'"knowledge_point_code": "missing.point"',
        )
    )

    preview = await import_content(client, headers, content, mode="preview")
    assert preview.status_code == 200
    assert preview.json()["valid"] is False
    assert preview.json()["issues"][0]["code"] == "UNKNOWN_KNOWLEDGE_POINT"
    assert preview.json()["issues"][0]["path"].startswith("relations[2]")

    committed = await import_content(client, headers, content, mode="commit")
    assert committed.status_code == 422
    assert committed.json()["code"] == "KNOWLEDGE_IMPORT_INVALID"
    assert committed.json()["details"]["issues"] == preview.json()["issues"]

    connection = await asyncpg.connect(
        database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        for table in ("subjects", "chapters", "knowledge_points", "kp_relations"):
            assert await connection.fetchval(f"SELECT count(*) FROM {table}") == 0
        assert (
            await connection.fetchval(
                "SELECT count(*) FROM audit_logs WHERE action = 'knowledge_import'"
            )
            == 0
        )
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_content_type_and_size_are_enforced(import_api) -> None:
    client, headers, _ = import_api
    unsupported = await import_content(
        client,
        headers,
        b"x",
        mode="preview",
        content_type="application/octet-stream",
    )
    assert unsupported.status_code == 415
    assert unsupported.json()["code"] == "UNSUPPORTED_IMPORT_FORMAT"
    oversized = await import_content(
        client,
        headers,
        b"x" * (1024 * 1024 + 1),
        mode="preview",
    )
    assert oversized.status_code == 413
    assert oversized.json()["code"] == "REQUEST_TOO_LARGE"


@pytest.mark.asyncio
async def test_parallel_commits_create_exactly_one_course(import_api) -> None:
    client, headers, _ = import_api
    content = (FIXTURES / "python-course.yaml").read_bytes()
    responses = await asyncio.gather(
        import_content(
            client,
            headers,
            content,
            mode="commit",
            content_type="application/yaml",
        ),
        import_content(
            client,
            headers,
            content,
            mode="commit",
            content_type="application/yaml",
        ),
    )
    assert sorted(response.status_code for response in responses) == [200, 409]
