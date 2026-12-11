"""Health-check route (Phase 0 scaffolding only)."""

from fastapi import APIRouter

from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Report that the API process is up. Performs no I/O."""
    return HealthResponse(status="ok")
