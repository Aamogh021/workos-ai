"""RAG search/QA API request and response schemas."""

from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class _QueryRequest(BaseModel):
    """Shared query + top_k validation for RAG endpoints."""

    query: str = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)

    @field_validator("query")
    @classmethod
    def strip_query(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("query must not be empty")
        return stripped


class SearchRequest(_QueryRequest):
    """Hybrid search request body."""


class AskRequest(_QueryRequest):
    """Grounded question-answering request body."""


class RetrievedChunkResponse(BaseModel):
    """One fused retrieval result returned by `/rag/search`."""

    chunk_id: UUID
    document_id: UUID
    document_title: str
    chunk_index: int
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    dense_score: float | None = None
    lexical_score: float | None = None
    rrf_score: float = 0.0


class CitationResponse(BaseModel):
    """Citation metadata returned with a grounded answer."""

    chunk_id: UUID
    document_id: UUID
    document_title: str
    chunk_index: int
    page: int | None = None
    section: str | None = None
    row: int | None = None


class GroundedAnswerResponse(BaseModel):
    """Grounded Q&A result returned by `/rag/ask`."""

    answer: str
    citations: list[CitationResponse]
    grounded: bool
