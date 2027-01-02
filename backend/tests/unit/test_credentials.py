from __future__ import annotations

import pytest

from app.core.config import ConfigurationError, Settings
from app.core.security import PasswordHasher
from app.domain.accounts import (
    InvalidLoginName,
    InvalidPassword,
    normalize_login_name,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Alice@Example.COM ", "alice@example.com"),
        ("ＡＢＣ１２３", "abc123"),
        ("Straße", "strasse"),
    ],
)
def test_normalizes_logins(raw: str, expected: str) -> None:
    assert normalize_login_name(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "abc\n123", "abc\x00def", "a" * 255, "has space", "ß" * 254],
)
def test_rejects_invalid_logins(raw: str) -> None:
    with pytest.raises(InvalidLoginName):
        normalize_login_name(raw)


@pytest.mark.parametrize("length", [11, 257])
def test_password_hasher_rejects_lengths_outside_contract(length: int) -> None:
    hasher = PasswordHasher()
    with pytest.raises(InvalidPassword):
        hasher.hash("x" * length)


def test_password_hash_round_trip_uses_a_non_plaintext_argon2id_value() -> None:
    hasher = PasswordHasher()
    password = "correct horse battery staple"
    encoded = hasher.hash(password)

    assert encoded != password
    assert encoded.startswith("$argon2id$")
    assert hasher.verify(encoded, password)
    assert not hasher.verify(encoded, "wrong password")
    assert not hasher.verify("not-an-argon2-hash", password)


@pytest.mark.parametrize("length", [12, 256])
def test_password_accepts_contract_boundaries(length: int) -> None:
    password = "密" * length
    hasher = PasswordHasher()
    assert hasher.verify(hasher.hash(password), password)


def test_settings_rejects_weak_security_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(ConfigurationError):
        Settings.load()


def test_production_requires_secure_cookies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    with pytest.raises(ConfigurationError):
        Settings.load()


def test_production_requires_explicit_model_encryption_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("LLM_PROVIDER", "deepseek_flash")
    monkeypatch.setenv("MODEL_SETTINGS_ENCRYPTION_KEY", "")
    with pytest.raises(ConfigurationError):
        Settings.load()

    monkeypatch.setenv("MODEL_SETTINGS_ENCRYPTION_KEY", "k" * 32)
    settings = Settings.load()
    assert settings.app_env == "production"
    assert settings.model_settings_encryption_key is not None
