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
PASSWORD = "knowledge graph integration password"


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
async def graph_api(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[tuple[httpx.AsyncClient, object, str]]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    app = create_app(settings)
    async with app.state.session_factory() as session:
        accounts = AccountService(SqlAlchemyAccountStore(session), PasswordHasher())
        await accounts.create_account(
            CreateAccount("graph-admin@example.com", Role.ADMIN, PASSWORD)
        )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        login = await client.post(
            "/api/v1/auth/login",
            json={"login": "graph-admin@example.com", "password": PASSWORD},
        )
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        yield client, headers, test_database_url
    await app.state.engine.dispose()


async def create_points(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    subject_code: str,
    codes: tuple[str, ...] = ("point.a", "point.b", "point.c", "point.d"),
) -> tuple[dict, dict[str, dict]]:
    subject = (
        await client.post(
            "/api/v1/admin/knowledge/subjects",
            headers=headers,
            json={"code": subject_code, "name": subject_code, "sort_order": 0},
        )
    ).json()
    chapter = (
        await client.post(
            "/api/v1/admin/knowledge/chapters",
            headers=headers,
            json={
                "subject_id": subject["id"],
                "code": "basics",
                "name": "基础",
                "sort_order": 0,
            },
        )
    ).json()
    points: dict[str, dict] = {}
    for index, code in enumerate(codes):
        response = await client.post(
            "/api/v1/admin/knowledge/knowledge-points",
            headers=headers,
            json={
                "subject_id": subject["id"],
                "chapter_id": chapter["id"],
                "code": code,
                "name": code,
                "reference_difficulty": "basic",
                "bloom_levels": ["remember"],
                "sort_order": index,
            },
        )
        assert response.status_code == 201
        points[code] = response.json()
    return subject, points


async def add_relation(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    subject_id: str,
    prerequisite: dict,
    dependent: dict,
    strength: str = "0.80",
):
    return await client.post(
        "/api/v1/admin/knowledge/relations",
        headers=headers,
        json={
            "subject_id": subject_id,
            "prerequisite_id": prerequisite["id"],
            "knowledge_point_id": dependent["id"],
            "strength": strength,
        },
    )


@pytest.mark.asyncio
async def test_relation_lifecycle_validation_and_audit(graph_api) -> None:
    client, headers, _ = graph_api
    subject, points = await create_points(client, headers, "lifecycle")
    a, b = points["point.a"], points["point.b"]

    created = await add_relation(client, headers, subject["id"], a, b, "0.80")
    assert created.status_code == 201
    relation = created.json()
    assert relation["prerequisite_code"] == "point.a"
    assert relation["knowledge_point_code"] == "point.b"
    assert relation["strength"] == "0.80"

    updated = await client.patch(
        f"/api/v1/admin/knowledge/relations/{relation['id']}",
        headers=headers,
        json={"strength": "0.60"},
    )
    assert updated.status_code == 200
    assert updated.json()["strength"] == "0.60"

    duplicate = await add_relation(client, headers, subject["id"], a, b)
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "KNOWLEDGE_RELATION_CONFLICT"
    self_edge = await add_relation(client, headers, subject["id"], a, a)
    assert self_edge.status_code == 409
    assert self_edge.json()["code"] == "KNOWLEDGE_CYCLE_DETECTED"
    assert self_edge.json()["details"] == {"cycle": ["point.a", "point.a"]}

    deleted = await client.delete(
        f"/api/v1/admin/knowledge/relations/{relation['id']}",
        headers=headers,
    )
    assert deleted.status_code == 204
    recreated = await add_relation(client, headers, subject["id"], a, b)
    assert recreated.status_code == 201

    audit = await client.get("/api/v1/admin/knowledge/audit?target_type=relation", headers=headers)
    assert audit.status_code == 200
    assert [item["action"] for item in audit.json()["items"][:4]] == [
        "create",
        "delete",
        "update",
        "create",
    ]


@pytest.mark.asyncio
async def test_cross_course_endpoints_and_cycles_leave_original_edges(
    graph_api,
) -> None:
    client, headers, database_url = graph_api
    first_subject, first_points = await create_points(client, headers, "first")
    _, second_points = await create_points(client, headers, "second")
    a, b, c = (
        first_points["point.a"],
        first_points["point.b"],
        first_points["point.c"],
    )

    connection = await asyncpg.connect(
        database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        before = await connection.fetchval(
            "SELECT count(*) FROM audit_logs WHERE target_type = 'relation'"
        )
        cross = await add_relation(
            client,
            headers,
            first_subject["id"],
            a,
            second_points["point.d"],
        )
        assert cross.status_code == 409
        after = await connection.fetchval(
            "SELECT count(*) FROM audit_logs WHERE target_type = 'relation'"
        )
        assert after == before
    finally:
        await connection.close()

    assert (await add_relation(client, headers, first_subject["id"], a, b)).status_code == 201
    assert (await add_relation(client, headers, first_subject["id"], b, c)).status_code == 201

    reverse = await add_relation(client, headers, first_subject["id"], b, a)
    assert reverse.status_code == 409
    assert reverse.json()["details"]["cycle"] == [
        "point.a",
        "point.b",
        "point.a",
    ]
    three_cycle = await add_relation(client, headers, first_subject["id"], c, a)
    assert three_cycle.status_code == 409
    assert three_cycle.json()["details"]["cycle"] == [
        "point.a",
        "point.b",
        "point.c",
        "point.a",
    ]

    tree = (await client.get("/api/v1/kp/tree", headers=headers)).json()
    pairs = {
        (item["prerequisite_code"], item["knowledge_point_code"]) for item in tree["relations"]
    }
    assert pairs == {("point.a", "point.b"), ("point.b", "point.c")}


@pytest.mark.asyncio
@pytest.mark.parametrize("round_number", range(10))
async def test_parallel_opposing_edges_have_one_winner(
    graph_api,
    round_number: int,
) -> None:
    client, headers, database_url = graph_api
    subject, points = await create_points(
        client,
        headers,
        f"race-{round_number}",
        ("point.a", "point.b"),
    )
    a, b = points["point.a"], points["point.b"]
    responses = await asyncio.gather(
        add_relation(client, headers, subject["id"], a, b),
        add_relation(client, headers, subject["id"], b, a),
    )
    assert sorted(response.status_code for response in responses) == [201, 409]
    loser = next(response for response in responses if response.status_code == 409)
    assert loser.json()["details"]["cycle"] == [
        "point.a",
        "point.b",
        "point.a",
    ]

    connection = await asyncpg.connect(
        database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        assert (
            await connection.fetchval(
                "SELECT count(*) FROM kp_relations WHERE subject_id = $1",
                subject["id"],
            )
            == 1
        )
        assert (
            await connection.fetchval(
                """
                SELECT count(*) FROM audit_logs
                WHERE target_type = 'relation' AND action = 'create'
                  AND after->>'subject_id' = $1
                """,
                subject["id"],
            )
            == 1
        )
    finally:
        await connection.close()
