"""Document API response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DocumentResponse(BaseModel):
    """A document as returned by the documents API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    source_type: str
    visibility: str
    allowed_roles: list[str] | None = None
    status: str
    created_at: datetime


class DocumentIngestResponse(DocumentResponse):
    """Ingest result, including how many chunks were created."""

    chunk_count: int
