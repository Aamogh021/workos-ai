"""Application entry point.

Phase 0 scaffolding only: wires settings and the versioned API router.
No business, AI, or authentication functionality lives here yet.
"""

from fastapi import FastAPI

from app.api.router import api_router
from app.core.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    active_settings = settings if settings is not None else get_settings()

    application = FastAPI(title=active_settings.app_name)
    application.include_router(api_router, prefix=active_settings.api_prefix)
    return application


app = create_app()
