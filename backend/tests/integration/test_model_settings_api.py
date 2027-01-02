"""用户自定义模型配置与用途分配 HTTP 接口的集成测试。"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.security import PasswordHasher
from app.infrastructure.db import UserRecord
from app.infrastructure.generation_models import ModelUsageRecord
from app.infrastructure.model_crypto import decrypt_api_key
from app.infrastructure.model_settings_models import (
    UserModelAssignmentRecord,
    UserModelRecord,
)
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "model settings integration password"
ENCRYPTION_KEY = "model-settings-integration-encryption-key-32bytes"
TEST_LIMIT = 3
BASE = "/api/v1/me/models"
ASSIGNMENTS = "/api/v1/me/model-assignments"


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
class ModelSettingsHarness:
    client: httpx.AsyncClient
    app: object
    settings: Settings
    student: UUID
    other: UUID
    student_auth: dict[str, str]
    other_auth: dict[str, str]

    @property
    def sessions(self):
        return self.app.state.session_factory


async def _sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def model_settings_api(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[ModelSettingsHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={
            "database_url": test_database_url,
            "llm_provider": "deterministic_fake",
            "embedding_provider": "deterministic_fake",
            "model_settings_encryption_key": None,
            "jwt_secret": ENCRYPTION_KEY,
            "model_test_rate_limit_per_minute": TEST_LIMIT,
        }
    )
    app = create_app(settings)
    student = uuid4()
    other = uuid4()
    password_hash = PasswordHasher().hash(PASSWORD)
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=student,
                    login="settings-student@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=other,
                    login="settings-other@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
            ]
        )
        await session.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        student_auth = await _sign_in(client, "settings-student@example.com")
        other_auth = await _sign_in(client, "settings-other@example.com")
        yield ModelSettingsHarness(
            client=client,
            app=app,
            settings=settings,
            student=student,
            other=other,
            student_auth=student_auth,
            other_auth=other_auth,
        )
    await app.state.engine.dispose()


EXPECTED_CONFIG_KEYS = {
    "id",
    "name",
    "api_base",
    "model",
    "api_key_configured",
    "last_tested_at",
    "updated_at",
}
EXPECTED_ASSIGNMENT_KEYS = {
    "scope",
    "model_id",
    "model_name",
    "effective",
    "effective_model",
}


async def _create_model(
    harness: ModelSettingsHarness,
    *,
    name: str,
    api_base: str = "https://api.example.com/v1",
    model: str = "my-model",
    api_key: str = "sk-model-secret",
    headers: dict[str, str] | None = None,
) -> dict[str, object]:
    response = await harness.client.post(
        BASE,
        headers=headers or harness.student_auth,
        json={
            "name": name,
            "api_base": api_base,
            "model": model,
            "api_key": api_key,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.asyncio
async def test_defaults_auth_and_config_create_validation(
    model_settings_api: ModelSettingsHarness,
) -> None:
    harness = model_settings_api
    headers = harness.student_auth

    unauthorized = await harness.client.get(BASE)
    assert unauthorized.status_code == 401
    unauthorized_put = await harness.client.put(
        f"{ASSIGNMENTS}/generation", json={"model_id": None}
    )
    assert unauthorized_put.status_code == 401

    response = await harness.client.get(BASE, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["models"] == []
    assert body["limit"] == 10
    assert body["defaults"] == {
        "generation": "deepseek-flash",
        "assistant": "deepseek-flash",
    }
    assert set(body["assignments"]) == {"generation", "assistant"}
    for scope, view in body["assignments"].items():
        assert set(view) == EXPECTED_ASSIGNMENT_KEYS
        assert view == {
            "scope": scope,
            "model_id": None,
            "model_name": None,
            "effective": "official",
            "effective_model": "deepseek-flash",
        }
    assert '"api_key"' not in response.text
    for forbidden in ("api_key_ciphertext", "ciphertext", "sk-", "价格", "费用", "付费"):
        assert forbidden not in response.text

    valid = "https://api.example.com/v1"
    invalid_payloads: list[dict[str, object]] = [
        {"name": "m", "api_base": "http://api.example.com", "model": "m", "api_key": "k"},
        {"name": "m", "api_base": "https://localhost/v1", "model": "m", "api_key": "k"},
        {"name": "m", "api_base": "https://10.0.0.1/v1", "model": "m", "api_key": "k"},
        {"name": "m", "api_base": f"{valid}?x=1", "model": "m", "api_key": "k"},
        {"name": "m", "api_base": valid, "model": "bad model", "api_key": "k"},
        {"name": "m", "api_base": valid, "model": "m", "api_key": "bad\nkey"},
        {"name": "m", "api_base": valid, "model": "m", "api_key": "k", "extra": 1},
        {"name": "", "api_base": valid, "model": "m", "api_key": "k"},
        {"name": "a" * 41, "api_base": valid, "model": "m", "api_key": "k"},
        {"name": "bad\nname", "api_base": valid, "model": "m", "api_key": "k"},
        {"name": "m", "api_base": valid, "model": "m"},
        {"name": "m", "api_base": valid, "model": "m", "api_key": 12},
    ]
    for payload in invalid_payloads:
        bad = await harness.client.post(BASE, headers=headers, json=payload)
        assert bad.status_code == 422, (payload, bad.text)

    # 非法请求不落库
    async with harness.sessions() as session:
        rows = list(
            await session.scalars(
                select(UserModelRecord).where(
                    UserModelRecord.user_id == harness.student
                )
            )
        )
    assert rows == []

    secret = "sk-super-secret-value-123456"
    created = await harness.client.post(
        BASE,
        headers=headers,
        json={
            "name": "  主力模型  ",
            "api_base": "  https://API.Example.com/v1/  ",
            "model": " my-model ",
            "api_key": f"  {secret}  ",
        },
    )
    assert created.status_code == 201, created.text
    saved = created.json()
    assert set(saved) == EXPECTED_CONFIG_KEYS
    assert saved["name"] == "主力模型"
    assert saved["api_base"] == "https://api.example.com/v1"
    assert saved["model"] == "my-model"
    assert saved["api_key_configured"] is True
    assert saved["last_tested_at"] is None
    assert saved["updated_at"] is not None
    assert secret not in created.text

    # 落库为密文，可解密回原值；接口与 GET 均不泄露密钥
    async with harness.sessions() as session:
        row = await session.scalar(
            select(UserModelRecord).where(
                UserModelRecord.id == UUID(str(saved["id"]))
            )
        )
    assert row is not None
    assert secret.encode() not in row.api_key_ciphertext
    assert decrypt_api_key(harness.settings, row.api_key_ciphertext) == secret
    fetched = await harness.client.get(BASE, headers=headers)
    assert secret not in fetched.text
    assert fetched.json()["models"][0]["api_key_configured"] is True
    assert fetched.json()["models"][0]["name"] == "主力模型"

    # 名称不区分大小写唯一
    duplicate = await harness.client.post(
        BASE,
        headers=headers,
        json={
            "name": " MAIN ",
            "api_base": valid,
            "model": "other",
            "api_key": "sk-other",
        },
    )
    assert duplicate.status_code == 201
    dup_name = await harness.client.post(
        BASE,
        headers=headers,
        json={
            "name": "主力模型",
            "api_base": valid,
            "model": "third",
            "api_key": "sk-third",
        },
    )
    assert dup_name.status_code == 422
    assert dup_name.json()["code"] == "MODEL_SETTINGS_INVALID"
    assert "名称已存在" in dup_name.json()["message"]


@pytest.mark.asyncio
async def test_model_update_assignment_and_limit(
    model_settings_api: ModelSettingsHarness,
) -> None:
    harness = model_settings_api
    headers = harness.student_auth
    first = await _create_model(
        harness,
        name="模型 A",
        api_base="https://api.example.com/v1",
        model="model-a",
        api_key="  sk-secret-a  ",
    )
    first_id = str(first["id"])
    second = await _create_model(
        harness,
        name="模型 B",
        api_base="https://api.example.com/v2",
        model="model-b",
        api_key="sk-secret-b",
    )
    second_id = str(second["id"])

    # 未知配置与非法更新
    unknown_id = str(uuid4())
    missing = await harness.client.put(
        f"{BASE}/{unknown_id}", headers=headers, json={"name": "x"}
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "MODEL_CONFIG_NOT_FOUND"
    malformed_id = await harness.client.put(
        f"{BASE}/not-a-uuid", headers=headers, json={"name": "x"}
    )
    assert malformed_id.status_code == 422

    rejected = await harness.client.put(
        f"{BASE}/{first_id}",
        headers=headers,
        json={
            "name": "改名",
            "api_base": "http://api.example.com/v1",
            "model": "changed-model",
            "api_key": "new-key",
        },
    )
    assert rejected.status_code == 422
    unchanged = await harness.client.get(BASE, headers=headers)
    unchanged_first = unchanged.json()["models"][0]
    assert unchanged_first["name"] == "模型 A"
    assert unchanged_first["api_base"] == "https://api.example.com/v1"
    assert unchanged_first["model"] == "model-a"

    # 重名更新被拒绝（与另一条配置重名）
    rename_clash = await harness.client.put(
        f"{BASE}/{first_id}", headers=headers, json={"name": "模型 B"}
    )
    assert rename_clash.status_code == 422
    assert "名称已存在" in rename_clash.json()["message"]
    # 保持自身名称不算重名
    same_name = await harness.client.put(
        f"{BASE}/{first_id}", headers=headers, json={"name": "模型 A"}
    )
    assert same_name.status_code == 200

    # 不传 key：保留旧密钥；修改 base/model 会重置已测试状态
    async with harness.sessions() as session:
        row = await session.scalar(
            select(UserModelRecord).where(UserModelRecord.id == UUID(first_id))
        )
    assert row is not None
    original_cipher = bytes(row.api_key_ciphertext)

    changed = await harness.client.put(
        f"{BASE}/{first_id}",
        headers=headers,
        json={
            "name": "模型 A2",
            "api_base": "https://api.example.com/v3",
            "model": "model-a2",
        },
    )
    assert changed.status_code == 200, changed.text
    changed_body = changed.json()
    assert changed_body["name"] == "模型 A2"
    assert changed_body["api_base"] == "https://api.example.com/v3"
    assert changed_body["model"] == "model-a2"
    assert changed_body["api_key_configured"] is True
    assert changed_body["last_tested_at"] is None
    async with harness.sessions() as session:
        row = await session.scalar(
            select(UserModelRecord).where(UserModelRecord.id == UUID(first_id))
        )
    assert row is not None
    assert bytes(row.api_key_ciphertext) == original_cipher
    assert decrypt_api_key(harness.settings, row.api_key_ciphertext) == "sk-secret-a"

    # 传入新 key 会重新加密
    rekeyed = await harness.client.put(
        f"{BASE}/{first_id}", headers=headers, json={"api_key": "  sk-new-key  "}
    )
    assert rekeyed.status_code == 200
    async with harness.sessions() as session:
        row = await session.scalar(
            select(UserModelRecord).where(UserModelRecord.id == UUID(first_id))
        )
    assert row is not None
    assert decrypt_api_key(harness.settings, row.api_key_ciphertext) == "sk-new-key"

    # 用途分配：各自独立，可指向不同配置，也可恢复平台默认
    assign_gen = await harness.client.put(
        f"{ASSIGNMENTS}/generation",
        headers=headers,
        json={"model_id": first_id},
    )
    assert assign_gen.status_code == 200, assign_gen.text
    assert assign_gen.json() == {
        "scope": "generation",
        "model_id": first_id,
        "model_name": "模型 A2",
        "effective": "custom",
        "effective_model": "model-a2",
    }
    assign_assistant = await harness.client.put(
        f"{ASSIGNMENTS}/assistant",
        headers=headers,
        json={"model_id": second_id},
    )
    assert assign_assistant.status_code == 200, assign_assistant.text
    assert assign_assistant.json()["effective"] == "custom"
    assert assign_assistant.json()["model_name"] == "模型 B"
    assert assign_assistant.json()["effective_model"] == "model-b"

    state = (await harness.client.get(BASE, headers=headers)).json()
    assert state["assignments"]["generation"]["model_id"] == first_id
    assert state["assignments"]["assistant"]["model_id"] == second_id
    assert state["assignments"]["generation"]["effective_model"] == "model-a2"

    bad_assign = await harness.client.put(
        f"{ASSIGNMENTS}/other", headers=headers, json={"model_id": None}
    )
    assert bad_assign.status_code == 422
    unknown_assign = await harness.client.put(
        f"{ASSIGNMENTS}/generation",
        headers=headers,
        json={"model_id": unknown_id},
    )
    assert unknown_assign.status_code == 404
    assert unknown_assign.json()["code"] == "MODEL_CONFIG_NOT_FOUND"
    extra_assign = await harness.client.put(
        f"{ASSIGNMENTS}/generation",
        headers=headers,
        json={"model_id": None, "extra": 1},
    )
    assert extra_assign.status_code == 422
    missing_field = await harness.client.put(
        f"{ASSIGNMENTS}/generation", headers=headers, json={}
    )
    assert missing_field.status_code == 422

    reset = await harness.client.put(
        f"{ASSIGNMENTS}/generation", headers=headers, json={"model_id": None}
    )
    assert reset.status_code == 200
    assert reset.json()["effective"] == "official"
    assert reset.json()["model_id"] is None
    assert reset.json()["effective_model"] == "deepseek-flash"
    # 只改 generation，assistant 仍保留
    state = (await harness.client.get(BASE, headers=headers)).json()
    assert state["assignments"]["assistant"]["model_id"] == second_id

    # 删除被分配的配置：自动回到平台默认；再删返回 404
    deleted = await harness.client.delete(f"{BASE}/{second_id}", headers=headers)
    assert deleted.status_code == 204
    state = (await harness.client.get(BASE, headers=headers)).json()
    assert [item["id"] for item in state["models"]] == [first_id]
    assert state["assignments"]["assistant"] == {
        "scope": "assistant",
        "model_id": None,
        "model_name": None,
        "effective": "official",
        "effective_model": "deepseek-flash",
    }
    deleted_again = await harness.client.delete(
        f"{BASE}/{second_id}", headers=headers
    )
    assert deleted_again.status_code == 404
    async with harness.sessions() as session:
        assignment_row = await session.get(
            UserModelAssignmentRecord, harness.student
        )
    assert assignment_row is not None
    assert assignment_row.generation_model_id is None
    assert assignment_row.assistant_model_id is None

    # 最多 10 个配置
    for index in range(2, 11):
        await _create_model(
            harness,
            name=f"模型 {index}",
            model=f"model-{index}",
            api_key=f"sk-extra-{index}",
        )
    state = (await harness.client.get(BASE, headers=headers)).json()
    assert len(state["models"]) == 10
    over = await harness.client.post(
        BASE,
        headers=headers,
        json={
            "name": "第 11 个",
            "api_base": "https://api.example.com/v1",
            "model": "model-11",
            "api_key": "sk-extra-11",
        },
    )
    assert over.status_code == 422
    assert over.json()["code"] == "MODEL_SETTINGS_INVALID"
    assert "10" in over.json()["message"]


@pytest.mark.asyncio
async def test_test_connection_rate_limit_reset_and_delete(
    model_settings_api: ModelSettingsHarness,
) -> None:
    harness = model_settings_api
    headers = harness.student_auth

    missing = await harness.client.post(
        f"{BASE}/{uuid4()}/test", headers=headers
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "MODEL_CONFIG_NOT_FOUND"

    created = await _create_model(
        harness,
        name="助手模型",
        model="assistant-model",
        api_key="sk-assistant-test-key",
    )
    model_id = str(created["id"])
    model_url = f"{BASE}/{model_id}"

    first = await harness.client.post(f"{model_url}/test", headers=headers)
    assert first.status_code == 200, first.text
    payload = first.json()
    assert payload == {
        "ok": True,
        "message": "测试环境已完成配置校验",
        "model": "assistant-model",
        "latency_ms": 0,
    }
    after_test = (await harness.client.get(BASE, headers=headers)).json()
    assert after_test["models"][0]["last_tested_at"] is not None

    # 修改模型名重置已测试标记，但保留密钥
    renamed = await harness.client.put(
        model_url, headers=headers, json={"model": "assistant-model-2"}
    )
    assert renamed.status_code == 200
    renamed_body = renamed.json()
    assert renamed_body["api_key_configured"] is True
    assert renamed_body["last_tested_at"] is None
    assert renamed_body["model"] == "assistant-model-2"

    second = await harness.client.post(f"{model_url}/test", headers=headers)
    assert second.status_code == 200
    assert second.json()["model"] == "assistant-model-2"
    third = await harness.client.post(f"{model_url}/test", headers=headers)
    assert third.status_code == 200
    limited = await harness.client.post(f"{model_url}/test", headers=headers)
    assert limited.status_code == 429
    assert limited.json()["code"] == "MODEL_TEST_RATE_LIMITED"
    assert str(TEST_LIMIT) in limited.json()["message"]
    # 429 不应把连接标记为已测试或写入额外失败用量
    after_limit = (await harness.client.get(BASE, headers=headers)).json()
    assert after_limit["models"][0]["last_tested_at"] is not None

    async with harness.sessions() as session:
        usages = list(
            await session.scalars(
                select(ModelUsageRecord).where(
                    ModelUsageRecord.user_id == harness.student,
                    ModelUsageRecord.feature == "model_test",
                )
            )
        )
    assert len(usages) == TEST_LIMIT
    for usage in usages:
        assert usage.model_source == "custom"
        assert usage.status == "success"
        assert usage.cost_yuan == 0
        assert usage.input_tokens == 0 and usage.output_tokens == 0

    # 测试连接无需先分配；删除后配置消失，再测试返回 404
    deleted = await harness.client.delete(model_url, headers=headers)
    assert deleted.status_code == 204
    after_delete = (await harness.client.get(BASE, headers=headers)).json()
    assert after_delete["models"] == []
    assert after_delete["assignments"]["assistant"]["effective"] == "official"
    again = await harness.client.post(f"{model_url}/test", headers=headers)
    assert again.status_code == 404
    assert again.json()["code"] == "MODEL_CONFIG_NOT_FOUND"


@pytest.mark.asyncio
async def test_settings_are_isolated_per_user(
    model_settings_api: ModelSettingsHarness,
) -> None:
    harness = model_settings_api

    student_model = await _create_model(
        harness,
        name="学生模型",
        api_base="https://student.example.com/v1",
        model="student-model",
        api_key="sk-student-secret",
    )
    other_model = await _create_model(
        harness,
        name="其他模型",
        api_base="https://other.example.com/v1",
        model="other-model",
        api_key="sk-other-secret",
        headers=harness.other_auth,
    )
    student_model_id = str(student_model["id"])
    other_model_id = str(other_model["id"])

    student_view = await harness.client.get(BASE, headers=harness.student_auth)
    other_view = await harness.client.get(BASE, headers=harness.other_auth)
    assert [item["id"] for item in student_view.json()["models"]] == [student_model_id]
    assert [item["id"] for item in other_view.json()["models"]] == [other_model_id]
    assert student_view.json()["models"][0]["api_base"] == "https://student.example.com/v1"
    assert student_view.json()["models"][0]["model"] == "student-model"
    assert other_view.json()["models"][0]["api_base"] == "https://other.example.com/v1"
    assert other_view.json()["models"][0]["model"] == "other-model"
    assert student_view.json()["assignments"]["generation"]["effective"] == "official"
    assert other_view.json()["assignments"]["assistant"]["effective"] == "official"
    assert "sk-student-secret" not in student_view.text
    assert "sk-other-secret" not in other_view.text

    # 尝试操作/分配别人的模型一律 404，不会泄露或改动
    cross_update = await harness.client.put(
        f"{BASE}/{other_model_id}",
        headers=harness.student_auth,
        json={"model": "hijacked"},
    )
    assert cross_update.status_code == 404
    cross_delete = await harness.client.delete(
        f"{BASE}/{other_model_id}", headers=harness.student_auth
    )
    assert cross_delete.status_code == 404
    cross_test = await harness.client.post(
        f"{BASE}/{other_model_id}/test", headers=harness.student_auth
    )
    assert cross_test.status_code == 404
    cross_assign = await harness.client.put(
        f"{ASSIGNMENTS}/generation",
        headers=harness.student_auth,
        json={"model_id": other_model_id},
    )
    assert cross_assign.status_code == 404

    # 分配只影响自己；其他用户的测试连接只记录在自己的账下
    own_assign = await harness.client.put(
        f"{ASSIGNMENTS}/generation",
        headers=harness.student_auth,
        json={"model_id": student_model_id},
    )
    assert own_assign.status_code == 200
    other_state = (await harness.client.get(BASE, headers=harness.other_auth)).json()
    assert other_state["assignments"]["generation"]["effective"] == "official"
    tested = await harness.client.post(
        f"{BASE}/{student_model_id}/test", headers=harness.student_auth
    )
    assert tested.status_code == 200
    async with harness.sessions() as session:
        count = int(
            await session.scalar(
                select(func.count())
                .select_from(ModelUsageRecord)
                .where(
                    ModelUsageRecord.user_id == harness.other,
                    ModelUsageRecord.feature == "model_test",
                )
            )
            or 0
        )
    assert count == 0
