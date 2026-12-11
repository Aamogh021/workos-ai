"""Application settings, loaded from environment variables / `.env`.

Secrets must come from the environment — never hard-code real values here.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# The repository-root `.env` (git-ignored), regardless of the process cwd.
_REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    """Runtime settings for the WorkOS AI API."""

    model_config = SettingsConfigDict(
        env_file=_REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "WorkOS AI API"
    environment: str = "local"
    api_prefix: str = "/api/v1"

    # Async PostgreSQL connection string (asyncpg driver).
    # Local-development default matching the placeholder credentials in
    # `infra/docker/docker-compose.yml`; override via the environment.
    database_url: str = (
        "postgresql+asyncpg://workos:workos_local_placeholder_password"
        "@localhost:5432/workos_ai"
    )


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings."""
    return Settings()
