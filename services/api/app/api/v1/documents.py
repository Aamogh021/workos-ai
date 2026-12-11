"""Document ingestion and listing routes.

Both routes derive tenant and role context from the placeholder
`CurrentIdentity` dependency (no real authentication yet). Retrieval,
chat/QA, and agent endpoints are intentionally out of scope here.
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.identity import CurrentIdentity, Identity
from app.db.session import get_session
from app.rag.embeddings import BaseEmbeddingProvider, get_embedding_provider
from app.rag.ingestion import IngestionService, list_visible_documents
from app.rag.parsers import DocumentParseError, UnsupportedDocumentTypeError
from app.schemas.documents import DocumentIngestResponse, DocumentResponse

router = APIRouter(prefix="/documents", tags=["documents"])


def _require_org_id(identity: Identity) -> UUID:
    if identity.org_id is None:
        raise HTTPException(
            status_code=503, detail="Caller organization is not configured"
        )
    return identity.org_id


def _normalize_allowed_roles(values: list[str] | None) -> list[str] | None:
    """Flatten repeated/comma-separated form values into a role list."""
    if not values:
        return None
    roles = [
        part.strip() for value in values for part in value.split(",") if part.strip()
    ]
    return roles or None


@router.post("/ingest", response_model=DocumentIngestResponse, status_code=201)
async def ingest_document(
    session: Annotated[AsyncSession, Depends(get_session)],
    identity: CurrentIdentity,
    embedding_provider: Annotated[
        BaseEmbeddingProvider, Depends(get_embedding_provider)
    ],
    settings: Annotated[Settings, Depends(get_settings)],
    file: Annotated[UploadFile, File()],
    title: Annotated[str, Form()] = "",
    visibility: Annotated[Literal["private", "org", "restricted"], Form()] = (
        "private"
    ),
    allowed_roles: Annotated[list[str] | None, Form()] = None,
) -> DocumentIngestResponse:
    """Ingest one uploaded file into the caller's organization."""
    org_id = _require_org_id(identity)
    data = await file.read()
    if not data:
        raise HTTPException(status_code=422, detail="Uploaded file is empty")

    service = IngestionService(
        session,
        embedding_provider,
        chunk_size_tokens=settings.chunk_size_tokens,
        chunk_overlap_tokens=settings.chunk_overlap_tokens,
    )

    try:
        result = await service.ingest_file(
            org_id=org_id,
            uploaded_by=identity.user_id,
            filename=file.filename or "upload",
            data=data,
            title=title,
            visibility=visibility,
            allowed_roles=_normalize_allowed_roles(allowed_roles),
        )
    except UnsupportedDocumentTypeError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except DocumentParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    document = result.document
    return DocumentIngestResponse(
        id=document.id,
        title=document.title,
        source_type=document.source_type,
        visibility=document.visibility,
        allowed_roles=document.allowed_roles,
        status=document.status,
        created_at=document.created_at,
        chunk_count=result.chunk_count,
    )


@router.get("", response_model=list[DocumentResponse])
async def list_documents(
    session: Annotated[AsyncSession, Depends(get_session)],
    identity: CurrentIdentity,
) -> list[DocumentResponse]:
    """List documents visible to the caller in their organization."""
    org_id = _require_org_id(identity)
    documents = await list_visible_documents(
        session,
        org_id=org_id,
        user_id=identity.user_id,
        roles=identity.roles,
    )
    return [DocumentResponse.model_validate(document) for document in documents]
