"""Health-check routes.

`/health` is a liveness probe (no I/O). `/health/db` is a readiness probe
that verifies PostgreSQL (with pgvector) is reachable.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.schemas.health import DatabaseHealthResponse, HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Report that the API process is up. Performs no I/O."""
    return HealthResponse(status="ok")


@router.get("/health/db", response_model=DatabaseHealthResponse)
async def get_database_health(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DatabaseHealthResponse:
    """Report database readiness.

    Returns 200 when Postgres is reachable (`SELECT 1` succeeds) and a
    clean 503 payload otherwise — internal error details are never exposed.
    """
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return DatabaseHealthResponse(status="ok", database="ok")
