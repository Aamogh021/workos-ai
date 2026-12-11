"""Top-level API router assembly.

Versioned routers are included here; `app.main` mounts this router under
the configured API prefix (`/api/v1`).
"""

from fastapi import APIRouter

from app.api.v1.agents import router as agents_router
from app.api.v1.audit import router as audit_router
from app.api.v1.auth import router as auth_router
from app.api.v1.documents import router as documents_router
from app.api.v1.health import router as health_router
from app.api.v1.rag import router as rag_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(documents_router)
api_router.include_router(rag_router)
api_router.include_router(agents_router)
api_router.include_router(auth_router)
api_router.include_router(audit_router)
