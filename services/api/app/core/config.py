"""Application settings, loaded from environment variables / `.env`.

Phase 0: only the minimum configuration needed for the skeleton.
Secrets must come from the environment — never hard-code real values here.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the WorkOS AI API."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "WorkOS AI API"
    environment: str = "local"
    api_prefix: str = "/api/v1"

    # PostgreSQL connection string (driver added in a later phase).
    # Local-development default only; override via the environment.
    database_url: str = "postgresql+psycopg://workos@localhost:5432/workos_ai"


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings."""
    return Settings()
