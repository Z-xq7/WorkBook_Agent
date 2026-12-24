"""用户自定义模型设置 HTTP 接口的集成测试。"""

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
from app.infrastructure.model_settings_models import UserModelSettingRecord
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "model settings integration password"
ENCRYPTION_KEY = "model-settings-integration-encryption-key-32bytes"
TEST_LIMIT = 3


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


EXPECTED_VIEW_KEYS = {
    "scope",
    "enabled",
    "api_base",
    "model",
    "api_key_configured",
    "last_tested_at",
    "updated_at",
    "effective",
    "effective_model",
}


@pytest.mark.asyncio
async def test_defaults_auth_and_scope_views(
    model_settings_api: ModelSettingsHarness,
) -> None:
    harness = model_settings_api
    unauthorized = await harness.client.get("/api/v1/me/model-settings")
    assert unauthorized.status_code == 401

    response = await harness.client.get(
        "/api/v1/me/model-settings", headers=harness.student_auth
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body["scopes"]) == {"generation", "assistant"}
    for scope, view in body["scopes"].items():
        assert set(view) == EXPECTED_VIEW_KEYS
        assert view == {
            "scope": scope,
            "enabled": False,
            "api_base": None,
            "model": None,
            "api_key_configured": False,
            "last_tested_at": None,
            "updated_at": None,
            "effective": "official",
            "effective_model": "deepseek-flash",
        }
    assert '"api_key"' not in response.text
    for forbidden in ("api_key_ciphertext", "ciphertext", "sk-", "价格", "费用", "付费"):
        assert forbidden not in response.text


@pytest.mark.asyncio
async def test_update_validation_and_key_protection(
    model_settings_api: ModelSettingsHarness,
) -> None:
    harness = model_settings_api
    base_url = "/api/v1/me/model-settings"
    headers = harness.student_auth

    async def put(scope: str, payload: dict[str, object]) -> httpx.Response:
        return await harness.client.put(
            f"{base_url}/{scope}", headers=headers, json=payload
        )

    # 启用但缺少字段
    incomplete = await put("generation", {"enabled": True})
    assert incomplete.status_code == 422
    assert incomplete.json()["code"] == "MODEL_SETTINGS_INVALID"
    assert "接口地址、模型名与 API Key" in incomplete.json()["message"]

    valid = "https://api.example.com/v1"
    invalid_payloads: list[dict[str, object]] = [
        {"enabled": True, "api_base": "http://api.example.com", "model": "m", "api_key": "k"},
        {"enabled": True, "api_base": "https://localhost/v1", "model": "m", "api_key": "k"},
        {"enabled": True, "api_base": "https://10.0.0.1/v1", "model": "m", "api_key": "k"},
        {"enabled": True, "api_base": f"{valid}?x=1", "model": "m", "api_key": "k"},
        {"enabled": True, "api_base": valid, "model": "bad model", "api_key": "k"},
        {"enabled": True, "api_base": valid, "model": "m", "api_key": "bad\nkey"},
        {"enabled": True, "api_base": valid, "model": "m", "api_key": "k", "extra": 1},
    ]
    for payload in invalid_payloads:
        response = await put("generation", payload)
        assert response.status_code == 422, (payload, response.text)

    extra = await put(
        "generation",
        {"enabled": False, "api_base": "https://api.example.com/v1", "model": "m", "x": 1},
    )
    assert extra.status_code == 422
    bad_scope = await put(
        "other",
        {"enabled": False, "api_base": "https://api.example.com/v1", "model": "m"},
    )
    assert bad_scope.status_code == 422
    no_auth_put = await harness.client.put(
        f"{base_url}/generation",
        json={"enabled": False},
    )
    assert no_auth_put.status_code == 401

    # 非法请求不落库
    after_invalid = await harness.client.get(base_url, headers=headers)
    assert after_invalid.json()["scopes"]["generation"]["enabled"] is False
    assert after_invalid.json()["scopes"]["generation"]["effective"] == "official"
    async with harness.sessions() as session:
        rows = list(
            await session.scalars(
                select(UserModelSettingRecord).where(
                    UserModelSettingRecord.user_id == harness.student
                )
            )
        )
    assert rows == []

    # 保存未启用的部分配置：允许暂不填密钥
    partial = await put(
        "generation",
        {
            "enabled": False,
            "api_base": "  https://API.Example.com/v1/  ",
            "model": " my-model ",
        },
    )
    assert partial.status_code == 200, partial.text
    partial_body = partial.json()
    assert partial_body["enabled"] is False
    assert partial_body["api_base"] == "https://api.example.com/v1"
    assert partial_body["model"] == "my-model"
    assert partial_body["api_key_configured"] is False
    assert partial_body["effective"] == "official"

    without_key = await put(
        "generation",
        {
            "enabled": True,
            "api_base": "https://api.example.com/v1",
            "model": "my-model",
        },
    )
    assert without_key.status_code == 422

    secret = "sk-super-secret-value-123456"
    saved = await put(
        "generation",
        {
            "enabled": True,
            "api_base": "https://api.example.com/v1",
            "model": "my-model",
            "api_key": f"  {secret}  ",
        },
    )
    assert saved.status_code == 200, saved.text
    saved_body = saved.json()
    assert saved_body["enabled"] is True
    assert saved_body["api_key_configured"] is True
    assert saved_body["effective"] == "custom"
    assert saved_body["effective_model"] == "my-model"
    assert saved_body["last_tested_at"] is None
    assert saved_body["updated_at"] is not None
    assert secret not in saved.text
    assert "api_key" not in saved_body

    # 落库为密文，可解密回原值；接口与 GET 均不泄露密钥
    async with harness.sessions() as session:
        row = await session.scalar(
            select(UserModelSettingRecord).where(
                UserModelSettingRecord.user_id == harness.student,
                UserModelSettingRecord.scope == "generation",
            )
        )
    assert row is not None
    assert row.api_key_ciphertext is not None
    assert secret.encode() not in row.api_key_ciphertext
    assert decrypt_api_key(harness.settings, row.api_key_ciphertext) == secret
    fetched = await harness.client.get(base_url, headers=headers)
    assert secret not in fetched.text
    assert fetched.json()["scopes"]["generation"]["effective"] == "custom"
    assert fetched.json()["scopes"]["generation"]["api_key_configured"] is True
    # 两个作用域相互独立
    assert fetched.json()["scopes"]["assistant"]["effective"] == "official"

    # 已保存配置后，非法更新必须保持原配置不变
    rejected = await put(
        "generation",
        {
            "enabled": True,
            "api_base": "http://api.example.com/v1",
            "model": "changed-model",
            "api_key": "new-key",
        },
    )
    assert rejected.status_code == 422
    unchanged = await harness.client.get(base_url, headers=headers)
    generation = unchanged.json()["scopes"]["generation"]
    assert generation["api_base"] == "https://api.example.com/v1"
    assert generation["model"] == "my-model"
    assert generation["effective"] == "custom"

    # 不传 key 再次保存：保留旧密钥；改 base/model 会重置已测试状态
    changed = await put(
        "generation",
        {
            "enabled": True,
            "api_base": "https://api.example.com/v2",
            "model": "my-model-2",
        },
    )
    assert changed.status_code == 200, changed.text
    changed_body = changed.json()
    assert changed_body["api_key_configured"] is True
    assert changed_body["effective"] == "custom"
    assert changed_body["effective_model"] == "my-model-2"
    assert changed_body["last_tested_at"] is None
    async with harness.sessions() as session:
        row = await session.scalar(
            select(UserModelSettingRecord).where(
                UserModelSettingRecord.user_id == harness.student,
                UserModelSettingRecord.scope == "generation",
            )
        )
    assert row is not None and row.api_key_ciphertext is not None
    assert decrypt_api_key(harness.settings, row.api_key_ciphertext) == secret

    # 停用：恢复平台默认模型但保留配置，可再次启用且无需重复输入 key
    disabled = await put("generation", {"enabled": False})
    assert disabled.status_code == 200
    disabled_body = disabled.json()
    assert disabled_body["enabled"] is False
    assert disabled_body["effective"] == "official"
    assert disabled_body["effective_model"] == "deepseek-flash"
    assert disabled_body["api_key_configured"] is True
    assert disabled_body["api_base"] == "https://api.example.com/v2"
    reenabled = await put("generation", {"enabled": True})
    assert reenabled.status_code == 200
    assert reenabled.json()["effective"] == "custom"
    assert reenabled.json()["effective_model"] == "my-model-2"


@pytest.mark.asyncio
async def test_test_connection_rate_limit_reset_and_delete(
    model_settings_api: ModelSettingsHarness,
) -> None:
    harness = model_settings_api
    base_url = "/api/v1/me/model-settings"
    headers = harness.student_auth

    missing = await harness.client.post(
        f"{base_url}/assistant/test", headers=headers
    )
    assert missing.status_code == 409
    assert missing.json()["code"] == "MODEL_SETTINGS_INCOMPLETE"

    saved = await harness.client.put(
        f"{base_url}/assistant",
        headers=headers,
        json={
            "enabled": True,
            "api_base": "https://api.example.com/v1",
            "model": "assistant-model",
            "api_key": "sk-assistant-test-key",
        },
    )
    assert saved.status_code == 200, saved.text

    first = await harness.client.post(f"{base_url}/assistant/test", headers=headers)
    assert first.status_code == 200, first.text
    payload = first.json()
    assert payload == {
        "ok": True,
        "message": "测试环境已完成配置校验",
        "model": "assistant-model",
        "latency_ms": 0,
    }
    after_test = await harness.client.get(base_url, headers=headers)
    assert after_test.json()["scopes"]["assistant"]["last_tested_at"] is not None

    # 修改模型名重置已测试标记，但保留密钥
    renamed = await harness.client.put(
        f"{base_url}/assistant",
        headers=headers,
        json={"enabled": True, "model": "assistant-model-2"},
    )
    assert renamed.status_code == 200
    renamed_body = renamed.json()
    assert renamed_body["api_key_configured"] is True
    assert renamed_body["last_tested_at"] is None
    assert renamed_body["effective_model"] == "assistant-model-2"

    second = await harness.client.post(f"{base_url}/assistant/test", headers=headers)
    assert second.status_code == 200
    assert second.json()["model"] == "assistant-model-2"
    third = await harness.client.post(f"{base_url}/assistant/test", headers=headers)
    assert third.status_code == 200
    limited = await harness.client.post(f"{base_url}/assistant/test", headers=headers)
    assert limited.status_code == 429
    assert limited.json()["code"] == "MODEL_TEST_RATE_LIMITED"
    assert str(TEST_LIMIT) in limited.json()["message"]
    # 429 不应把连接标记为已测试或写入额外失败用量
    after_limit = await harness.client.get(base_url, headers=headers)
    assert after_limit.json()["scopes"]["assistant"]["last_tested_at"] is not None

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

    # 删除配置恢复平台默认
    deleted = await harness.client.delete(f"{base_url}/assistant", headers=headers)
    assert deleted.status_code == 204
    after_delete = await harness.client.get(base_url, headers=headers)
    view = after_delete.json()["scopes"]["assistant"]
    assert view["effective"] == "official"
    assert view["effective_model"] == "deepseek-flash"
    assert view["api_base"] is None
    assert view["model"] is None
    assert view["api_key_configured"] is False
    assert view["last_tested_at"] is None
    again = await harness.client.post(f"{base_url}/assistant/test", headers=headers)
    assert again.status_code == 409
    assert again.json()["code"] == "MODEL_SETTINGS_INCOMPLETE"
    deleted_again = await harness.client.delete(
        f"{base_url}/assistant", headers=headers
    )
    assert deleted_again.status_code == 204


@pytest.mark.asyncio
async def test_settings_are_isolated_per_user(
    model_settings_api: ModelSettingsHarness,
) -> None:
    harness = model_settings_api
    base_url = "/api/v1/me/model-settings"

    first = await harness.client.put(
        f"{base_url}/generation",
        headers=harness.student_auth,
        json={
            "enabled": True,
            "api_base": "https://student.example.com/v1",
            "model": "student-model",
            "api_key": "sk-student-secret",
        },
    )
    assert first.status_code == 200, first.text
    second = await harness.client.put(
        f"{base_url}/generation",
        headers=harness.other_auth,
        json={
            "enabled": True,
            "api_base": "https://other.example.com/v1",
            "model": "other-model",
            "api_key": "sk-other-secret",
        },
    )
    assert second.status_code == 200, second.text

    student_view = await harness.client.get(base_url, headers=harness.student_auth)
    other_view = await harness.client.get(base_url, headers=harness.other_auth)
    assert student_view.json()["scopes"]["generation"]["api_base"] == (
        "https://student.example.com/v1"
    )
    assert student_view.json()["scopes"]["generation"]["model"] == "student-model"
    assert student_view.json()["scopes"]["assistant"]["effective"] == "official"
    assert other_view.json()["scopes"]["generation"]["api_base"] == (
        "https://other.example.com/v1"
    )
    assert other_view.json()["scopes"]["generation"]["model"] == "other-model"
    assert other_view.json()["scopes"]["assistant"]["effective"] == "official"
    assert "sk-student-secret" not in student_view.text
    assert "sk-other-secret" not in other_view.text

    # 其他用户的测试连接只记录在自己的账下
    tested = await harness.client.post(
        f"{base_url}/generation/test", headers=harness.student_auth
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
