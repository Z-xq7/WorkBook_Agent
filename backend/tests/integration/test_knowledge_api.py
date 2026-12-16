from __future__ import annotations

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
PASSWORD = "knowledge api integration password"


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
async def knowledge_api(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[tuple[httpx.AsyncClient, object, str]]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    app = create_app(settings)
    async with app.state.session_factory() as session:
        accounts = AccountService(SqlAlchemyAccountStore(session), PasswordHasher())
        await accounts.create_account(CreateAccount("student@example.com", Role.STUDENT, PASSWORD))
        await accounts.create_account(CreateAccount("admin@example.com", Role.ADMIN, PASSWORD))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, app, test_database_url
    await app.state.engine.dispose()


async def sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.mark.asyncio
async def test_admin_crud_tree_visibility_audit_and_role_protection(
    knowledge_api,
) -> None:
    client, _, database_url = knowledge_api
    student = await sign_in(client, "student@example.com")
    admin = await sign_in(client, "admin@example.com")

    assert (await client.get("/api/v1/kp/tree", headers=student)).json() == {
        "subjects": [],
        "relations": [],
    }
    forbidden = await client.post(
        "/api/v1/admin/knowledge/subjects",
        headers=student,
        json={"code": "python", "name": "Python", "sort_order": 0},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "ADMIN_REQUIRED"

    subject_response = await client.post(
        "/api/v1/admin/knowledge/subjects",
        headers=admin,
        json={
            "code": " Python-Basics ",
            "name": "Python 程序设计",
            "description": "课程说明",
            "sort_order": 1,
        },
    )
    assert subject_response.status_code == 201
    subject = subject_response.json()
    assert subject["code"] == "python-basics"

    chapter_response = await client.post(
        "/api/v1/admin/knowledge/chapters",
        headers=admin,
        json={
            "subject_id": subject["id"],
            "code": "loops",
            "name": "循环结构",
            "sort_order": 1,
        },
    )
    assert chapter_response.status_code == 201
    chapter = chapter_response.json()

    point_response = await client.post(
        "/api/v1/admin/knowledge/knowledge-points",
        headers=admin,
        json={
            "subject_id": subject["id"],
            "chapter_id": chapter["id"],
            "code": "loops.break",
            "name": "break 语句",
            "description": "掌握循环退出条件",
            "reference_difficulty": "basic",
            "bloom_levels": ["apply", "remember"],
            "sort_order": 1,
        },
    )
    assert point_response.status_code == 201
    point = point_response.json()
    assert point["bloom_levels"] == ["remember", "apply"]

    tree = (await client.get("/api/v1/kp/tree", headers=student)).json()
    assert tree["subjects"][0]["chapters"][0]["knowledge_points"][0]["code"] == ("loops.break")
    detail = await client.get(f"/api/v1/kp/{point['id']}", headers=student)
    assert detail.status_code == 200
    assert detail.json()["chapter"]["code"] == "loops"
    assert detail.json()["prerequisites"] == []
    assert detail.json()["dependents"] == []

    duplicate = await client.post(
        "/api/v1/admin/knowledge/subjects",
        headers=admin,
        json={"code": "PYTHON-BASICS", "name": "重复课程", "sort_order": 2},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "KNOWLEDGE_CODE_CONFLICT"

    invalid_bloom = await client.patch(
        f"/api/v1/admin/knowledge/knowledge-points/{point['id']}",
        headers=admin,
        json={"bloom_levels": ["create"]},
    )
    assert invalid_bloom.status_code == 422
    assert invalid_bloom.json()["code"] in {
        "VALIDATION_ERROR",
        "KNOWLEDGE_VALIDATION_FAILED",
    }
    forbidden_field = await client.patch(
        f"/api/v1/admin/knowledge/subjects/{subject['id']}",
        headers=admin,
        json={"audit_owner": "attacker"},
    )
    assert forbidden_field.status_code == 422

    disabled_subject = await client.patch(
        f"/api/v1/admin/knowledge/subjects/{subject['id']}",
        headers=admin,
        json={"is_active": False},
    )
    assert disabled_subject.status_code == 200
    assert disabled_subject.json()["is_active"] is False
    inactive_child = await client.post(
        "/api/v1/admin/knowledge/chapters",
        headers=admin,
        json={
            "subject_id": subject["id"],
            "code": "functions",
            "name": "函数",
            "sort_order": 2,
        },
    )
    assert inactive_child.status_code == 409
    assert inactive_child.json()["code"] == "KNOWLEDGE_PARENT_INACTIVE"
    hidden_detail = await client.get(
        f"/api/v1/kp/{point['id']}", headers=student
    )
    assert hidden_detail.status_code == 404
    assert (await client.get("/api/v1/kp/tree", headers=student)).json()["subjects"] == []
    hidden = await client.get("/api/v1/kp/tree?include_inactive=true", headers=student)
    assert hidden.status_code == 403
    full = await client.get("/api/v1/kp/tree?include_inactive=true", headers=admin)
    assert len(full.json()["subjects"]) == 1

    restored = await client.patch(
        f"/api/v1/admin/knowledge/subjects/{subject['id']}",
        headers=admin,
        json={"is_active": True},
    )
    assert restored.status_code == 200
    assert (await client.get("/api/v1/kp/tree", headers=student)).json()["subjects"]

    assert (await client.get("/api/v1/admin/knowledge/audit", headers=student)).status_code == 403
    audit = await client.get("/api/v1/admin/knowledge/audit", headers=admin)
    assert audit.status_code == 200
    assert len(audit.json()["items"]) == 5

    connection = await asyncpg.connect(
        database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        assert await connection.fetchval("SELECT count(*) FROM audit_logs") == 5
    finally:
        await connection.close()
