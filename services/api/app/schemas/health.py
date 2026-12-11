"""Response schemas."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Health-check response body."""

    status: str


class DatabaseHealthResponse(BaseModel):
    """Database readiness response body."""

    status: str
    database: str
