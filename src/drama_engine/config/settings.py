"""Centralized application settings loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
LLMProvider = Literal["openai", "deepseek"]


class SettingsDiagnostics(BaseModel):
    """Secret-safe summary of whether critical configuration is present."""

    app_name: str
    environment: Environment
    debug: bool
    log_level: LogLevel
    database_configured: bool
    redis_configured: bool
    openai_configured: bool
    default_model_configured: bool
    deepseek_configured: bool

    model_config = ConfigDict(extra="forbid")


class Settings(BaseSettings):
    """Runtime configuration for the Drama Engine service.

    The settings object is the single application-level configuration interface.
    Secret fields use Pydantic's secret types so their values are masked in reprs
    and validation output.
    """

    app_name: str = Field(default="drama-engine", validation_alias="APP_NAME")
    environment: Environment = Field(default="development", validation_alias="ENVIRONMENT")
    debug: bool = Field(default=True, validation_alias="DEBUG")

    database_url: str = Field(
        default="postgresql+asyncpg://drama:drama@localhost:5432/drama_engine",
        validation_alias="DATABASE_URL",
    )
    redis_url: str | None = Field(default=None, validation_alias="REDIS_URL")

    openai_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="OPENAI_API_KEY",
        repr=False,
    )
    default_model: str | None = Field(default=None, validation_alias="DEFAULT_MODEL")

    deepseek_api_key: SecretStr | None = Field(
        default=None, validation_alias="DEEPSEEK_API_KEY", repr=False
    )
    deepseek_base_url: str = Field(
        default="https://api.deepseek.com", validation_alias="DEEPSEEK_BASE_URL"
    )

    log_level: LogLevel = Field(default="INFO", validation_alias="LOG_LEVEL")

    llm_request_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        validation_alias="LLM_REQUEST_TIMEOUT_SECONDS",
    )
    llm_max_retries: int = Field(default=2, ge=0, le=5, validation_alias="LLM_MAX_RETRIES")

    llm_provider: LLMProvider = Field(default="openai", validation_alias="LLM_PROVIDER")
    llm_cheap_model: str | None = Field(default=None, validation_alias="LLM_CHEAP_MODEL")
    llm_standard_model: str | None = Field(default=None, validation_alias="LLM_STANDARD_MODEL")
    llm_strong_model: str | None = Field(default=None, validation_alias="LLM_STRONG_MODEL")

    hot_score_p0_threshold: float = Field(
        default=90.0, ge=0, le=100, validation_alias="HOT_SCORE_P0_THRESHOLD"
    )
    hot_score_p1_threshold: float = Field(
        default=80.0, ge=0, le=100, validation_alias="HOT_SCORE_P1_THRESHOLD"
    )
    hot_score_p2_threshold: float = Field(
        default=70.0, ge=0, le=100, validation_alias="HOT_SCORE_P2_THRESHOLD"
    )
    candidate_quality_min_threshold: float = Field(
        default=50.0, ge=0, le=100, validation_alias="CANDIDATE_QUALITY_MIN_THRESHOLD"
    )

    web_search_provider: str | None = Field(default=None, validation_alias="WEB_SEARCH_PROVIDER")
    web_search_api_key: SecretStr | None = Field(
        default=None, validation_alias="WEB_SEARCH_API_KEY", repr=False
    )
    tavily_api_key: SecretStr | None = Field(
        default=None, validation_alias="TAVILY_API_KEY", repr=False
    )
    web_search_endpoint: str = Field(
        default="https://api.search.brave.com/res/v1/web/search",
        validation_alias="WEB_SEARCH_ENDPOINT",
    )
    web_search_timeout_seconds: float = Field(
        default=10.0, gt=0, validation_alias="WEB_SEARCH_TIMEOUT_SECONDS"
    )
    web_search_max_retries: int = Field(
        default=1, ge=0, le=3, validation_alias="WEB_SEARCH_MAX_RETRIES"
    )
    web_discovery_queries: str = Field(
        default=(
            "2026 热播短剧|2026 热门短剧|2026 短剧 热榜|抖音 热门短剧|"
            "红果 热播短剧|短剧 播放量 排行|短剧 热度 排行|短剧 周榜"
        ),
        validation_alias="WEB_DISCOVERY_QUERIES",
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        validate_default=True,
    )

    @field_validator("app_name", "database_url", mode="before")
    @classmethod
    def _reject_empty_required_strings(cls, value: object) -> object:
        """Reject blank values for required string settings."""

        if isinstance(value, str) and not value.strip():
            raise ValueError("value must not be empty")
        return value

    @field_validator("environment", mode="before")
    @classmethod
    def _normalize_environment(cls, value: object) -> object:
        """Normalize common environment aliases."""

        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized == "local":
                return "development"
            return normalized
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        """Accept lowercase log levels while storing uppercase values."""

        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("debug", mode="before")
    @classmethod
    def _normalize_debug(cls, value: object) -> object:
        """Accept common runtime aliases for boolean debug configuration."""

        if isinstance(value, str) and value.strip().lower() == "release":
            return False
        return value

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        """Ensure the database URL is an async PostgreSQL URL."""

        if not value.startswith(("postgresql+asyncpg://", "sqlite+aiosqlite://")):
            raise ValueError("DATABASE_URL must use postgresql+asyncpg:// or sqlite+aiosqlite://")
        return value

    @field_validator("redis_url")
    @classmethod
    def _validate_redis_url(cls, value: str | None) -> str | None:
        """Ensure Redis URLs, when configured, use a Redis scheme."""

        if value is None or value == "":
            return None
        if not value.startswith(("redis://", "rediss://")):
            raise ValueError("REDIS_URL must use the redis:// or rediss:// scheme")
        return value

    @field_validator("llm_provider", mode="before")
    @classmethod
    def _normalize_llm_provider(cls, value: object) -> object:
        """Normalize the configured LLM provider name."""

        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator(
        "default_model",
        "llm_cheap_model",
        "llm_standard_model",
        "llm_strong_model",
        "web_search_provider",
        "web_search_endpoint",
        "deepseek_base_url",
    )
    @classmethod
    def _normalize_optional_model(cls, value: str | None) -> str | None:
        """Treat empty model configuration as unset."""

        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator(
        "openai_api_key",
        "deepseek_api_key",
        "web_search_api_key",
        "tavily_api_key",
        mode="before",
    )
    @classmethod
    def _normalize_optional_secret(cls, value: object) -> object:
        """Treat empty API key configuration as unset."""

        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def is_openai_configured(self) -> bool:
        """Return whether an OpenAI API key is configured without exposing it."""

        return self.openai_api_key is not None and bool(self.openai_api_key.get_secret_value())

    @property
    def is_default_model_configured(self) -> bool:
        """Return whether a default model is configured."""

        return self.default_model is not None

    @property
    def is_deepseek_configured(self) -> bool:
        """Return whether a DeepSeek API key is configured without exposing it."""

        key = self.deepseek_api_key
        return key is not None and bool(key.get_secret_value())

    def diagnostics(self) -> SettingsDiagnostics:
        """Return a secret-safe configuration summary."""

        return SettingsDiagnostics(
            app_name=self.app_name,
            environment=self.environment,
            debug=self.debug,
            log_level=self.log_level,
            database_configured=bool(self.database_url),
            redis_configured=self.redis_url is not None,
            openai_configured=self.is_openai_configured,
            default_model_configured=self.is_default_model_configured,
            deepseek_configured=self.is_deepseek_configured,
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached settings for application wiring."""

    return Settings()
