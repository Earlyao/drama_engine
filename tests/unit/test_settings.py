"""Tests for centralized configuration loading."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from drama_engine.config.settings import Settings, get_settings

CONFIG_ENV_VARS = [
    "APP_NAME",
    "ENVIRONMENT",
    "DEBUG",
    "DATABASE_URL",
    "REDIS_URL",
    "OPENAI_API_KEY",
    "DEEPSEEK_API_KEY",
    "DEEPSEEK_BASE_URL",
    "DEFAULT_MODEL",
    "LOG_LEVEL",
    "LLM_REQUEST_TIMEOUT_SECONDS",
    "LLM_MAX_RETRIES",
    "LLM_PROVIDER",
    "LLM_CHEAP_MODEL",
    "LLM_STANDARD_MODEL",
    "LLM_STRONG_MODEL",
    "WEB_SEARCH_PROVIDER",
    "WEB_SEARCH_API_KEY",
    "WEB_SEARCH_ENDPOINT",
    "WEB_SEARCH_TIMEOUT_SECONDS",
    "WEB_SEARCH_MAX_RETRIES",
    "WEB_DISCOVERY_QUERIES",
]


def clear_config_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove supported config variables for deterministic tests."""

    get_settings.cache_clear()
    for name in CONFIG_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def test_default_development_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings provides safe development defaults without requiring secrets."""

    clear_config_env(monkeypatch)

    settings = Settings(_env_file=None)

    assert settings.app_name == "drama-engine"
    assert settings.environment == "development"
    assert settings.debug is True
    assert settings.log_level == "INFO"
    assert settings.database_url.startswith("postgresql+asyncpg://")
    assert settings.redis_url is None
    assert settings.openai_api_key is None
    assert settings.default_model is None
    assert settings.deepseek_api_key is None
    assert settings.deepseek_base_url == "https://api.deepseek.com"
    assert settings.llm_request_timeout_seconds == 30.0
    assert settings.llm_max_retries == 2
    assert settings.llm_provider == "openai"
    assert settings.llm_cheap_model is None
    assert settings.llm_standard_model is None
    assert settings.llm_strong_model is None


def test_environment_variable_override(monkeypatch: pytest.MonkeyPatch) -> None:
    """get_settings reads supported environment variables and caches the result."""

    clear_config_env(monkeypatch)
    monkeypatch.setenv("APP_NAME", "custom-drama-engine")
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("LOG_LEVEL", "debug")

    settings = get_settings()

    assert settings.app_name == "custom-drama-engine"
    assert settings.environment == "test"
    assert settings.debug is False
    assert settings.log_level == "DEBUG"


def test_database_url_configuration() -> None:
    """DATABASE_URL is typed as a PostgreSQL async SQLAlchemy URL."""

    settings = Settings(DATABASE_URL="postgresql+asyncpg://user:pass@localhost:5432/drama")

    assert settings.database_url == "postgresql+asyncpg://user:pass@localhost:5432/drama"


def test_openai_key_presence_detection() -> None:
    """OpenAI key presence is detectable without exposing the key."""

    unset = Settings(OPENAI_API_KEY="")
    configured = Settings(OPENAI_API_KEY="sk-test-placeholder")

    assert unset.is_openai_configured is False
    assert configured.is_openai_configured is True
    assert configured.diagnostics().openai_configured is True


def test_invalid_configuration_is_rejected() -> None:
    """Clearly invalid configuration values fail validation."""

    with pytest.raises(ValidationError):
        Settings(DATABASE_URL="sqlite:///local.db")

    with pytest.raises(ValidationError):
        Settings(REDIS_URL="http://localhost:6379/0")

    with pytest.raises(ValidationError):
        Settings(ENVIRONMENT="staging")

    with pytest.raises(ValidationError):
        Settings(LOG_LEVEL="VERBOSE")


def test_secret_values_are_not_exposed_by_repr_or_diagnostics() -> None:
    """Secrets are masked in reprs and absent from diagnostics."""

    secret = "sk-secret-value"
    settings = Settings(DEBUG=True, OPENAI_API_KEY=secret, _env_file=None)

    assert secret not in repr(settings)
    assert "openai_api_key" not in repr(settings)
    assert secret not in repr(settings.diagnostics())
    assert settings.diagnostics().model_dump() == {
        "app_name": "drama-engine",
        "environment": "development",
        "debug": True,
        "log_level": "INFO",
        "database_configured": True,
        "redis_configured": False,
        "openai_configured": True,
        "default_model_configured": False,
        "deepseek_configured": False,
    }


def test_deepseek_configuration() -> None:
    settings = Settings(
        LLM_PROVIDER="deepseek",
        DEEPSEEK_API_KEY="ds-placeholder",
        DEFAULT_MODEL="deepseek-chat",
        _env_file=None,
    )

    assert settings.llm_provider == "deepseek"
    assert settings.is_deepseek_configured is True
    assert settings.default_model == "deepseek-chat"
    assert "ds-placeholder" not in repr(settings)
