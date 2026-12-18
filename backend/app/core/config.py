from __future__ import annotations

from pathlib import Path
from typing import Literal, Self

from pydantic import SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV_FILE = Path(__file__).resolve().parents[3] / ".local" / "env.local"
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class ConfigurationError(RuntimeError):
    """Required runtime configuration is missing or unsafe."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str
    test_database_url: str | None = None
    jwt_secret: str
    refresh_hmac_secret: str
    access_token_ttl_minutes: int = 30
    refresh_token_ttl_days: int = 7
    cookie_secure: bool = False
    trusted_hosts: str = "localhost,127.0.0.1,testserver"
    storage_root: Path = PROJECT_ROOT / ".local" / "storage"
    embedding_provider: Literal["volcengine_multimodal", "deterministic_fake"] = (
        "volcengine_multimodal"
    )
    embedding_api_base: str = "https://ark.cn-beijing.volces.com/api/v3"
    embedding_api_key: SecretStr | None = None
    embedding_model: str = "doubao-embedding-vision-251215"
    embedding_dimension: int = 1024
    embedding_timeout_seconds: float = 30.0
    embedding_max_concurrency: int = 3
    embedding_input_price_yuan_per_million: float = 0.5

    @field_validator("database_url")
    @classmethod
    def require_async_postgres_url(cls, value: str) -> str:
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use PostgreSQL with asyncpg")
        return value

    @field_validator("test_database_url")
    @classmethod
    def validate_test_database_url(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("postgresql+asyncpg://"):
            raise ValueError("TEST_DATABASE_URL must use PostgreSQL with asyncpg")
        return value

    @field_validator("jwt_secret", "refresh_hmac_secret")
    @classmethod
    def require_strong_secret(cls, value: str) -> str:
        if len(value.encode("utf-8")) < 32:
            raise ValueError("signing secret must contain at least 32 bytes")
        return value

    @field_validator("access_token_ttl_minutes")
    @classmethod
    def require_access_ttl(cls, value: int) -> int:
        if value != 30:
            raise ValueError("access token lifetime is fixed at 30 minutes")
        return value

    @field_validator("refresh_token_ttl_days")
    @classmethod
    def require_refresh_ttl(cls, value: int) -> int:
        if value != 7:
            raise ValueError("refresh token lifetime is fixed at 7 days")
        return value

    @field_validator("embedding_dimension")
    @classmethod
    def require_embedding_dimension(cls, value: int) -> int:
        if value != 1024:
            raise ValueError("Embedding 向量维度固定为 1024")
        return value

    @field_validator("embedding_max_concurrency")
    @classmethod
    def require_embedding_concurrency(cls, value: int) -> int:
        if not 1 <= value <= 3:
            raise ValueError("Embedding 并发数必须在 1 到 3 之间")
        return value

    @field_validator("embedding_timeout_seconds")
    @classmethod
    def require_embedding_timeout(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("Embedding 超时时间必须大于 0")
        return value

    @field_validator("embedding_input_price_yuan_per_million")
    @classmethod
    def require_embedding_price(cls, value: float) -> float:
        if value < 0:
            raise ValueError("Embedding 单价不能为负数")
        return value

    @model_validator(mode="after")
    def require_secure_cookies_in_production(self) -> Self:
        if self.app_env == "production" and not self.cookie_secure:
            raise ValueError("production deployment requires COOKIE_SECURE=true")
        return self

    @property
    def trusted_host_list(self) -> tuple[str, ...]:
        return tuple(host.strip() for host in self.trusted_hosts.split(",") if host.strip())

    @classmethod
    def load(cls) -> Self:
        try:
            return cls()
        except ValidationError as error:
            fields = ", ".join(
                ".".join(str(part) for part in item["loc"]) for item in error.errors()
            )
            raise ConfigurationError(f"Invalid runtime configuration: {fields}") from error
