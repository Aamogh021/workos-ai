"""Application settings, loaded from environment variables / `.env`.

Secrets must come from the environment — never hard-code real values here.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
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

    # LLM provider configuration. The API key is optional at settings level
    # so the app starts and offline tests run without one; the provider
    # factory raises a clear error only when a provider is requested.
    llm_provider: str = "gemini"
    gemini_api_key: str | None = None
    default_llm_model: str = "gemini-4-hydrogen"
    fast_llm_model: str = "gemini-3.5-flash-lite"

    # Embedding / chunking configuration (Phase 2 document ingestion).
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = 384
    chunk_size_tokens: int = 400
    chunk_overlap_tokens: int = 60

    # Authentication (JWT bearer tokens; dev fallback only when enabled).
    app_env: str = "development"
    jwt_secret_key: str = "dev-insecure-change-me-in-production"
    jwt_algorithm: str = "HS256"
    allow_dev_fallback_identity: bool = True

    # Browser origins allowed to call the API (CORS).
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )
    # Chrome extension pages have unstable per-install origins
    # (chrome-extension://<id>), so they are matched by regex instead of
    # hardcoding an extension ID.
    cors_origin_regex: str = r"^chrome-extension://.*$"


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings."""
    return Settings()
