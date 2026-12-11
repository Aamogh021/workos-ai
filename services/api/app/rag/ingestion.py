"""Document ingestion service: parse -> chunk -> embed -> persist atomically.

A single database transaction creates the `Document`, its `DocumentChunk`
rows, and the `AuditLog` entry. Parsing, chunking, and embedding all happen
before any write, so failures never leave partial documents behind.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import UUID

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.rag.chunker import chunk_parsed_document
from app.rag.embeddings import BaseEmbeddingProvider
from app.rag.parsers import DocumentParseError, parse_document

DocumentVisibility = Literal["private", "org", "restricted"]

_VALID_VISIBILITIES = ("private", "org", "restricted")


class EmptyDocumentError(DocumentParseError):
    """Raised when a document yields no extractable text chunks."""


@dataclass(frozen=True, slots=True)
class IngestionResult:
    """Outcome of a successful ingestion."""

    document: Document
    chunk_count: int


def is_document_visible(
    document: Document,
    *,
    org_id: UUID,
    user_id: UUID | None,
    roles: Sequence[str],
) -> bool:
    """Pure visibility predicate mirroring `build_visible_documents_query`.

    A document is visible when it belongs to the caller's organization and
    any of: caller is an admin, visibility is ``org``, caller uploaded it,
    or visibility is ``restricted`` and the caller's roles intersect
    ``allowed_roles``.
    """
    if document.org_id != org_id:
        return False
    if "admin" in roles:
        return True
    if document.visibility == "org":
        return True
    if user_id is not None and document.uploaded_by == user_id:
        return True
    if document.visibility == "restricted" and document.allowed_roles is not None:
        return bool(set(document.allowed_roles) & set(roles))
    return False


def build_visible_documents_query(
    *,
    org_id: UUID,
    user_id: UUID | None,
    roles: Sequence[str],
) -> Select[Document]:
    """Build the tenant- and role-filtered document list query."""
    query = select(Document).where(Document.org_id == org_id)

    if "admin" in roles:
        return query.order_by(Document.created_at.desc())

    conditions = [Document.visibility == "org"]
    if user_id is not None:
        conditions.append(Document.uploaded_by == user_id)
    if roles:
        conditions.append(
            and_(
                Document.visibility == "restricted",
                Document.allowed_roles.overlap(list(roles)),
            )
        )

    return query.where(or_(*conditions)).order_by(Document.created_at.desc())


async def list_visible_documents(
    session: AsyncSession,
    *,
    org_id: UUID,
    user_id: UUID | None,
    roles: Sequence[str],
) -> list[Document]:
    """List documents visible to a caller in one organization."""
    statement = build_visible_documents_query(
        org_id=org_id, user_id=user_id, roles=roles
    )
    result = await session.execute(statement)
    return list(result.scalars().all())


class IngestionService:
    """Ingests uploaded files into Postgres with embeddings."""

    def __init__(
        self,
        session: AsyncSession,
        embedding_provider: BaseEmbeddingProvider,
        *,
        chunk_size_tokens: int = 400,
        chunk_overlap_tokens: int = 60,
    ) -> None:
        self._session = session
        self._embedding_provider = embedding_provider
        self._chunk_size_tokens = chunk_size_tokens
        self._chunk_overlap_tokens = chunk_overlap_tokens

    async def ingest_file(
        self,
        *,
        org_id: UUID,
        uploaded_by: UUID | None,
        filename: str,
        data: bytes,
        title: str,
        visibility: str,
        allowed_roles: Sequence[str] | None,
    ) -> IngestionResult:
        """Parse, chunk, embed, and persist one uploaded file atomically."""
        if visibility not in _VALID_VISIBILITIES:
            raise ValueError(
                f"Invalid visibility '{visibility}'; "
                f"expected one of: {', '.join(_VALID_VISIBILITIES)}."
            )

        parsed = parse_document(filename, data)
        chunks = chunk_parsed_document(
            parsed,
            chunk_size_tokens=self._chunk_size_tokens,
            chunk_overlap_tokens=self._chunk_overlap_tokens,
        )
        if not chunks:
            raise EmptyDocumentError(
                "No extractable text found in the uploaded document."
            )

        embeddings = await self._embedding_provider.embed_texts(
            [chunk.content for chunk in chunks]
        )
        if len(embeddings) != len(chunks):
            raise ValueError(
                f"Embedding provider returned {len(embeddings)} vectors "
                f"for {len(chunks)} chunks."
            )
        for embedding in embeddings:
            if len(embedding) != self._embedding_provider.dimension:
                raise ValueError(
                    f"Embedding dimension {len(embedding)} does not match "
                    f"provider dimension {self._embedding_provider.dimension}."
                )

        document = Document(
            org_id=org_id,
            uploaded_by=uploaded_by,
            title=title.strip() or Path(filename).name or "Untitled document",
            source_type=parsed.source_type,
            visibility=visibility,
            allowed_roles=list(allowed_roles) if allowed_roles else None,
            status="ready",
        )

        try:
            self._session.add(document)
            await self._session.flush()

            self._session.add_all(
                [
                    DocumentChunk(
                        document_id=document.id,
                        org_id=org_id,
                        chunk_index=int(chunk.metadata["chunk_index"]),
                        content=chunk.content,
                        token_count=chunk.token_count,
                        embedding=embedding,
                        metadata_json=dict(chunk.metadata),
                    )
                    for chunk, embedding in zip(chunks, embeddings, strict=True)
                ]
            )
            self._session.add(
                AuditLog(
                    org_id=org_id,
                    user_id=uploaded_by,
                    action="document.ingested",
                    resource_type="document",
                    resource_id=document.id,
                    details_json={
                        "title": document.title,
                        "source_type": document.source_type,
                        "visibility": document.visibility,
                        "chunk_count": len(chunks),
                    },
                )
            )
            await self._session.commit()
        except Exception:
            await self._session.rollback()
            raise

        return IngestionResult(document=document, chunk_count=len(chunks))
