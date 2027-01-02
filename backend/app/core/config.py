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
    export_browser_path: str | None = None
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
    llm_provider: Literal["deterministic_fake", "deepseek_flash"] = (
        "deterministic_fake"
    )
    llm_api_base: str = "https://api.deepseek.com"
    llm_api_key: SecretStr | None = None
    llm_model: str = "deepseek-flash"
    llm_timeout_seconds: float = 30.0
    llm_question_timeout_seconds: float = 20.0
    llm_task_timeout_seconds: float = 180.0
    llm_heartbeat_timeout_seconds: float = 60.0
    llm_max_concurrency: int = 3
    llm_global_task_concurrency: int = 5
    llm_max_transient_retries: int = 2
    llm_input_price_yuan_per_million: float = 0.0
    llm_output_price_yuan_per_million: float = 0.0
    assistant_llm_api_base: str = "https://api.deepseek.com"
    assistant_llm_api_key: SecretStr | None = None
    assistant_llm_model: str = "deepseek-flash"
    assistant_llm_timeout_seconds: float = 30.0
    assistant_max_turns: int = 50
    assistant_daily_session_limit: int = 10
    assistant_max_output_tokens: int = 800
    assistant_monthly_protection_yuan: float = 50.0
    tutor_exercise_limit: int = 10
    tutor_followup_limit: int = 5
    question_feedback_suspend_threshold: int = 3
    model_settings_encryption_key: SecretStr | None = None
    model_test_rate_limit_per_minute: int = 5
    generation_dedup_threshold: float = 0.85
    generation_scorecard_threshold: float = 4.0
    generation_rag_top_k: int = 3
    reference_point_hit_threshold: float = 0.60
    reference_grade_timeout_seconds: float = 45.0
    mastery_include_short_answer: bool = True
    mastery_short_answer_weight: float = 0.5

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

    @field_validator("llm_api_base", "assistant_llm_api_base")
    @classmethod
    def require_llm_https_base(cls, value: str) -> str:
        clean = value.strip().rstrip("/")
        if not clean.startswith("https://"):
            raise ValueError("LLM_API_BASE 必须使用 HTTPS")
        return clean

    @field_validator("llm_model", "assistant_llm_model")
    @classmethod
    def require_deepseek_flash(cls, value: str) -> str:
        if value != "deepseek-flash":
            raise ValueError("本系统只允许使用 deepseek-flash")
        return value

    @field_validator("llm_max_concurrency")
    @classmethod
    def require_llm_concurrency(cls, value: int) -> int:
        if not 1 <= value <= 3:
            raise ValueError("LLM 并发数必须在 1 到 3 之间")
        return value

    @field_validator(
        "llm_timeout_seconds",
        "llm_question_timeout_seconds",
        "llm_task_timeout_seconds",
        "llm_heartbeat_timeout_seconds",
        "assistant_llm_timeout_seconds",
    )
    @classmethod
    def require_positive_llm_timeout(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("LLM 超时时间必须大于 0")
        return value

    @field_validator("llm_global_task_concurrency")
    @classmethod
    def require_global_generation_concurrency(cls, value: int) -> int:
        if not 1 <= value <= 10:
            raise ValueError("全局生成并发数必须在 1 到 10 之间")
        return value

    @field_validator("llm_max_transient_retries")
    @classmethod
    def require_llm_retry_limit(cls, value: int) -> int:
        if not 0 <= value <= 2:
            raise ValueError("LLM 瞬时重试次数必须在 0 到 2 之间")
        return value

    @field_validator(
        "llm_input_price_yuan_per_million",
        "llm_output_price_yuan_per_million",
    )
    @classmethod
    def require_nonnegative_llm_price(cls, value: float) -> float:
        if value < 0:
            raise ValueError("LLM 单价不能为负数")
        return value

    @field_validator("assistant_max_turns")
    @classmethod
    def require_assistant_max_turns(cls, value: int) -> int:
        if not 1 <= value <= 200:
            raise ValueError("助手单会话轮次必须在 1 到 200 之间")
        return value

    @field_validator("assistant_daily_session_limit")
    @classmethod
    def require_assistant_daily_limit(cls, value: int) -> int:
        if not 1 <= value <= 100:
            raise ValueError("助手日会话上限必须在 1 到 100 之间")
        return value

    @field_validator("assistant_max_output_tokens")
    @classmethod
    def require_assistant_output_tokens(cls, value: int) -> int:
        if not 1 <= value <= 4000:
            raise ValueError("助手输出 token 上限必须在 1 到 4000 之间")
        return value

    @field_validator("assistant_monthly_protection_yuan")
    @classmethod
    def require_assistant_protection(cls, value: float) -> float:
        if value < 0:
            raise ValueError("平台默认模型月度保护阈值不能为负数")
        return value

    @field_validator("tutor_exercise_limit")
    @classmethod
    def require_tutor_exercise_limit(cls, value: int) -> int:
        if not 1 <= value <= 50:
            raise ValueError("题内提示与追问每卷上限必须在 1 到 50 之间")
        return value

    @field_validator("tutor_followup_limit")
    @classmethod
    def require_tutor_followup_limit(cls, value: int) -> int:
        if not 1 <= value <= 10:
            raise ValueError("题内追问每轮上限必须在 1 到 10 之间")
        return value

    @field_validator("question_feedback_suspend_threshold")
    @classmethod
    def require_feedback_suspend_threshold(cls, value: int) -> int:
        if not 1 <= value <= 20:
            raise ValueError("题目反馈自动停用阈值必须在 1 到 20 之间")
        return value

    @field_validator("model_test_rate_limit_per_minute")
    @classmethod
    def require_model_test_limit(cls, value: int) -> int:
        if not 1 <= value <= 30:
            raise ValueError("模型测试连接每分钟上限必须在 1 到 30 之间")
        return value

    @field_validator("model_settings_encryption_key")
    @classmethod
    def require_encryption_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        secret = value.get_secret_value()
        if secret == "":
            return None
        if len(secret.encode("utf-8")) < 32:
            raise ValueError("MODEL_SETTINGS_ENCRYPTION_KEY 至少需要 32 字节")
        return value

    @field_validator("generation_dedup_threshold")
    @classmethod
    def require_dedup_threshold(cls, value: float) -> float:
        if not 0 <= value <= 1:
            raise ValueError("题目去重阈值必须在 0 到 1 之间")
        return value

    @field_validator("generation_scorecard_threshold")
    @classmethod
    def require_scorecard_threshold(cls, value: float) -> float:
        if not 0 <= value <= 5:
            raise ValueError("质量评分阈值必须在 0 到 5 之间")
        return value

    @field_validator("generation_rag_top_k")
    @classmethod
    def require_generation_rag_top_k(cls, value: int) -> int:
        if not 1 <= value <= 10:
            raise ValueError("生成检索 Top-K 必须在 1 到 10 之间")
        return value

    @field_validator(
        "reference_point_hit_threshold", "mastery_short_answer_weight"
    )
    @classmethod
    def require_unit_interval(cls, value: float) -> float:
        if not 0 <= value <= 1:
            raise ValueError("参考评分比例配置必须在 0 到 1 之间")
        return value

    @field_validator("reference_grade_timeout_seconds")
    @classmethod
    def require_reference_grade_timeout(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("参考评分超时时间必须大于 0")
        return value

    @model_validator(mode="after")
    def require_secure_cookies_in_production(self) -> Self:
        if self.app_env == "production" and not self.cookie_secure:
            raise ValueError("production deployment requires COOKIE_SECURE=true")
        if self.app_env == "production" and self.llm_provider == "deterministic_fake":
            raise ValueError("production deployment cannot use deterministic_fake LLM")
        if self.app_env == "production" and self.model_settings_encryption_key is None:
            raise ValueError(
                "production deployment requires MODEL_SETTINGS_ENCRYPTION_KEY"
            )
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
