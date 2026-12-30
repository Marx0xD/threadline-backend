"""Configuration for AI model calls."""

from functools import lru_cache

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class AISettings(BaseSettings):
    """Validated settings for the currently selected provider and model."""

    provider: str = "openrouter"
    model: str
    api_key: SecretStr = Field(
        validation_alias=AliasChoices("THREADLINE_AI_API_KEY", "OPEN_ROUTER")
    )
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    timeout_seconds: float = Field(default=30.0, gt=0.0)
    max_output_tokens: int = Field(default=2_048, gt=0)

    model_config = SettingsConfigDict(
        env_prefix="THREADLINE_AI_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )


@lru_cache
def get_ai_settings() -> AISettings:
    """Return the process-wide AI settings instance."""

    return AISettings()
