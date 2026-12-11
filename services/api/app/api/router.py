"""Top-level API router assembly.

Versioned routers are included here; `app.main` mounts this router under
the configured API prefix (`/api/v1`).
"""

from fastapi import APIRouter

from app.api.v1.health import router as health_router

api_router = APIRouter()
api_router.include_router(health_router)
