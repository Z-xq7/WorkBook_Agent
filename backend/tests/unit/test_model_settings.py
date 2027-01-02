"""用户自定义模型设置的领域校验、加密与视图单元测试。"""

from __future__ import annotations

import socket
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError

from app.application.llm_ports import LlmPermanentError, LlmTransientError
from app.application.model_settings_service import _test_failure_message
from app.core.config import Settings
from app.domain.model_settings import (
    CustomModelUnavailable,
    ModelAssignmentView,
    ModelConfigView,
    ModelScope,
    ModelSettingsInvalid,
    ModelSource,
    normalize_api_base,
    normalize_api_key,
    normalize_config_name,
    normalize_model_name,
    validate_public_host,
    validate_scope,
)
from app.infrastructure.model_crypto import decrypt_api_key, encrypt_api_key


def _settings(**updates: object) -> Settings:
    base: dict[str, object] = {
        "app_env": "test",
        "model_settings_encryption_key": SecretStr("k" * 32),
    }
    base.update(updates)
    return Settings.load().model_copy(update=base)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://api.example.com", "https://api.example.com"),
        ("  https://API.Example.com/v1/  ", "https://api.example.com/v1"),
        ("https://api.example.com:8443/v1/chat", "https://api.example.com:8443/v1/chat"),
        ("https://a-b.c-d.example.com/v1/models", "https://a-b.c-d.example.com/v1/models"),
    ],
)
def test_normalize_api_base_accepts_public_https_addresses(
    raw: str, expected: str
) -> None:
    assert normalize_api_base(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "http://api.example.com/v1",
        "ftp://api.example.com",
        "https://user:pass@api.example.com/v1",
        "https://api.example.com/v1?key=1",
        "https://api.example.com/v1#frag",
        "https://api.example.com/v1?",
        "https://localhost/v1",
        "https://api.localhost/v1",
        "https://service.internal/v1",
        "https://printer.local/v1",
        "https://127.0.0.1/v1",
        "https://10.0.0.8/v1",
        "https://[::1]/v1",
        "https://intranet/v1",
        "https://api..example.com/v1",
        "https://api.example.com./v1",
        "https://localhost./v1",
        "https://api.example.com/v1//chat",
        "https://api.example.com/中文",
        "https://api.example.com:99999/v1",
        "https://api.example.com/" + "a" * 250,
        "https://api.example .com/v1",
    ],
)
def test_normalize_api_base_rejects_unsafe_or_malformed_values(raw: str) -> None:
    with pytest.raises(ModelSettingsInvalid):
        normalize_api_base(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("deepseek-chat", "deepseek-chat"),
        ("  gpt-4.1-mini  ", "gpt-4.1-mini"),
        ("Qwen/Qwen2.5-72B:latest", "Qwen/Qwen2.5-72B:latest"),
        ("vendor_model.v1", "vendor_model.v1"),
    ],
)
def test_normalize_model_name_accepts_common_names(raw: str, expected: str) -> None:
    assert normalize_model_name(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "with space", "中文模型", "-leading-dash", ".dot", "a" * 65, "bad\nmodel"],
)
def test_normalize_model_name_rejects_invalid_names(raw: str) -> None:
    with pytest.raises(ModelSettingsInvalid):
        normalize_model_name(raw)


def test_normalize_api_key_strips_and_bounds_length() -> None:
    assert normalize_api_key("  sk-abc123  ") == "sk-abc123"
    assert normalize_api_key("k" * 512) == "k" * 512
    for raw in ["", "   ", "k" * 513, "line\nbreak", "tab\tkey", "with space"]:
        with pytest.raises(ModelSettingsInvalid):
            normalize_api_key(raw)


def test_normalize_config_name_accepts_display_names_and_rejects_invalid() -> None:
    assert normalize_config_name("  DeepSeek 主力  ") == "DeepSeek 主力"
    assert normalize_config_name("a" * 40) == "a" * 40
    for raw in ["", "   ", "a" * 41, "bad\nname", "tab\tname", "bell\x07"]:
        with pytest.raises(ModelSettingsInvalid):
            normalize_config_name(raw)


def test_validate_scope_and_view_serialization_do_not_leak_secret() -> None:
    assert validate_scope("generation") is ModelScope.GENERATION
    assert validate_scope("assistant") is ModelScope.ASSISTANT
    with pytest.raises(ModelSettingsInvalid):
        validate_scope("payments")

    now = datetime(2026, 12, 24, 8, 0, tzinfo=UTC)
    model_id = uuid4()
    view = ModelConfigView(
        id=model_id,
        name="主力模型",
        api_base="https://api.example.com/v1",
        model="my-model",
        api_key_configured=True,
        last_tested_at=now,
        updated_at=now,
    )
    payload = view.to_dict()
    assert payload == {
        "id": str(model_id),
        "name": "主力模型",
        "api_base": "https://api.example.com/v1",
        "model": "my-model",
        "api_key_configured": True,
        "last_tested_at": now.isoformat(),
        "updated_at": now.isoformat(),
    }
    assert "api_key" not in payload
    assert "ciphertext" not in payload

    assignment = ModelAssignmentView(
        scope=ModelScope.ASSISTANT,
        model_id=model_id,
        model_name="主力模型",
        effective=ModelSource.CUSTOM,
        effective_model="my-model",
    ).to_dict()
    assert assignment == {
        "scope": "assistant",
        "model_id": str(model_id),
        "model_name": "主力模型",
        "effective": "custom",
        "effective_model": "my-model",
    }
    default = ModelAssignmentView(
        scope=ModelScope.GENERATION,
        model_id=None,
        model_name=None,
        effective=ModelSource.OFFICIAL,
        effective_model="deepseek-flash",
    ).to_dict()
    assert default["model_id"] is None
    assert default["model_name"] is None
    assert default["effective"] == "official"


def test_encrypt_decrypt_round_trip_and_failure_modes() -> None:
    settings = _settings()
    ciphertext = encrypt_api_key(settings, "sk-secret-value")
    assert b"sk-secret-value" not in ciphertext
    assert encrypt_api_key(settings, "sk-secret-value") != ciphertext
    assert decrypt_api_key(settings, ciphertext) == "sk-secret-value"

    other = _settings(model_settings_encryption_key=SecretStr("z" * 32))
    with pytest.raises(CustomModelUnavailable):
        decrypt_api_key(other, ciphertext)
    with pytest.raises(CustomModelUnavailable):
        decrypt_api_key(settings, b"not-a-fernet-token")
    with pytest.raises(CustomModelUnavailable):
        decrypt_api_key(settings, ciphertext[:-4])


def test_crypto_falls_back_to_jwt_secret_when_dedicated_key_absent() -> None:
    configured = Settings.load().model_copy(
        update={
            "app_env": "test",
            "model_settings_encryption_key": None,
            "jwt_secret": "jwt-fallback-secret-value",
        }
    )
    ciphertext = encrypt_api_key(configured, "sk-fallback")
    assert decrypt_api_key(configured, ciphertext) == "sk-fallback"

    different_jwt = configured.model_copy(
        update={"jwt_secret": "another-jwt-secret-value"}
    )
    with pytest.raises(CustomModelUnavailable):
        decrypt_api_key(different_jwt, ciphertext)


def _fake_getaddrinfo(addresses: list[str]):
    def fake(host: str, port: int, type: int = 0):
        del host, port, type
        return [
            (
                socket.AF_INET6 if ":" in address else socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                (address, 443),
            )
            for address in addresses
        ]

    return fake


def test_validate_public_host_allows_only_global_addresses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo(["93.184.216.34"]))
    validate_public_host("api.example.com")

    monkeypatch.setattr(
        socket, "getaddrinfo", _fake_getaddrinfo(["2606:2800:220:1:248:1893:25c8:1946"])
    )
    validate_public_host("api.example.com")

    for private in [
        ["10.0.0.1"],
        ["127.0.0.1"],
        ["169.254.169.254"],
        ["192.168.1.10"],
        ["100.64.0.1"],
        ["93.184.216.34", "10.0.0.8"],
        ["2606:2800:220:1:248:1893:25c8:1946", "fc00::1"],
    ]:
        monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo(private))
        with pytest.raises(ModelSettingsInvalid):
            validate_public_host("api.example.com")

    def refuse(host: str, port: int, type: int = 0):
        del host, port, type
        raise socket.gaierror("not found")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    with pytest.raises(ModelSettingsInvalid):
        validate_public_host("missing.example.com")

    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo([]))
    with pytest.raises(ModelSettingsInvalid):
        validate_public_host("empty.example.com")


def test_settings_validates_assistant_and_model_encryption_configuration() -> None:
    base = Settings.load().model_dump()
    with pytest.raises(ValidationError):
        Settings.model_validate({**base, "assistant_llm_api_base": "http://api.example.com"})
    with pytest.raises(ValidationError):
        Settings.model_validate({**base, "assistant_llm_model": "other-model"})
    with pytest.raises(ValidationError):
        Settings.model_validate({**base, "assistant_max_turns": 0})
    with pytest.raises(ValidationError):
        Settings.model_validate({**base, "assistant_max_turns": 201})
    assert Settings.model_validate({**base, "assistant_max_turns": 200}).assistant_max_turns == 200
    with pytest.raises(ValidationError):
        Settings.model_validate({**base, "assistant_daily_session_limit": 0})
    with pytest.raises(ValidationError):
        Settings.model_validate({**base, "assistant_max_output_tokens": 0})
    with pytest.raises(ValidationError):
        Settings.model_validate({**base, "assistant_max_output_tokens": 4001})
    with pytest.raises(ValidationError):
        Settings.model_validate({**base, "assistant_llm_timeout_seconds": 0})
    with pytest.raises(ValidationError):
        Settings.model_validate({**base, "model_settings_encryption_key": "short"})
    empty_key = Settings.model_validate({**base, "model_settings_encryption_key": ""})
    assert empty_key.model_settings_encryption_key is None
    with pytest.raises(ValidationError):
        Settings.model_validate({**base, "model_test_rate_limit_per_minute": 0})
    with pytest.raises(ValidationError):
        Settings.model_validate({**base, "assistant_monthly_protection_yuan": -1})

    configured = Settings.model_validate(
        {
            **base,
            "model_settings_encryption_key": "x" * 32,
            "assistant_llm_api_base": "https://api.deepseek.com",
            "assistant_llm_model": "deepseek-flash",
        }
    )
    assert configured.assistant_max_turns == 50
    assert configured.assistant_daily_session_limit == 10
    assert configured.assistant_max_output_tokens == 800
    assert configured.assistant_monthly_protection_yuan == 50.0
    assert uuid4() != uuid4()


def test_model_test_failure_messages_are_stable_and_hide_upstream_text() -> None:
    assert _test_failure_message(LlmTransientError("LLM 请求超时")) == (
        "连接模型服务超时，请检查接口地址与网络"
    )
    assert _test_failure_message(LlmTransientError("LLM 服务暂时不可用")) == (
        "模型服务暂时不可用，请稍后重试"
    )
    assert _test_failure_message(LlmTransientError("LLM 服务请求限流")) == (
        "模型服务限流，请稍后重试"
    )
    assert _test_failure_message(LlmPermanentError("LLM 响应格式无效")) == (
        "模型服务响应格式无效"
    )
    assert _test_failure_message(LlmPermanentError("模型响应内容过大")) == (
        "模型服务响应内容过大"
    )
    assert _test_failure_message(LlmPermanentError("未配置 LLM API 密钥")) == (
        "未配置有效的 API Key"
    )
    assert _test_failure_message(
        LlmPermanentError("LLM 服务拒绝请求，请检查模型配置 sk-leak")
    ) == "密钥无效或接口地址、模型名不正确"
    assert "sk-leak" not in _test_failure_message(LlmPermanentError("sk-leak"))
