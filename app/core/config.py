"""Application configuration loaded from environment variables.

Uses pydantic-settings so config is validated at startup — bad envs fail fast,
not at the first request.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Application ---
    app_name: str = "agentic-workflow-system"
    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    api_v1_prefix: str = "/v1"

    # --- Database ---
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/agentic"

    # --- LLM Client ---
    llm_provider: Literal["mock", "openai", "anthropic"] = "mock"
    llm_model: str = "mock-gpt-4o-mini"
    llm_timeout_seconds: int = 30
    llm_max_retries: int = Field(default=3, ge=0, le=10)

    # --- Workflow Engine ---
    workflow_max_concurrent: int = Field(default=10, ge=1, le=100)
    workflow_step_timeout_seconds: int = Field(default=60, ge=1)
    workflow_default_retry_attempts: int = Field(default=3, ge=0, le=10)
    workflow_retry_backoff_base: float = Field(default=2.0, ge=1.0)

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    @property
    def is_test(self) -> bool:
        return self.app_env == "test"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance. Cached so we read env once per process."""
    return Settings()
