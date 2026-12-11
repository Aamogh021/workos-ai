"""Permission-aware hybrid retrieval over document chunks.

Visibility is enforced in SQL *before* ranking: both the dense and the
lexical queries join chunks to the subquery of documents visible to the
caller (same rules as document listing), so inaccessible content can
never influence results. Dense and lexical candidate lists are merged
with Reciprocal Rank Fusion (k=60 by default).
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.rag.embeddings import BaseEmbeddingProvider
from app.rag.ingestion import build_visible_documents_query

DEFAULT_RRF_K = 60

_LEXEME_RE = re.compile(r"[^\W_]", re.UNICODE)


@dataclass(frozen=True, slots=True)
class Candidate:
    """One ranked candidate from a single retrieval method."""

    chunk: DocumentChunk
    document: Document
    score: float


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    """A chunk returned to callers after hybrid fusion."""

    chunk_id: UUID
    document_id: UUID
    document_title: str
    chunk_index: int
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)
    dense_score: float | None = None
    lexical_score: float | None = None
    rrf_score: float = 0.0


@dataclass(slots=True)
class _MergedCandidate:
    chunk: DocumentChunk
    document: Document
    dense_score: float | None = None
    lexical_score: float | None = None
    rrf_score: float = 0.0


def reciprocal_rank_fusion(
    dense_candidates: Sequence[Candidate],
    lexical_candidates: Sequence[Candidate],
    *,
    top_k: int,
    rrf_k: int = DEFAULT_RRF_K,
) -> list[RetrievedChunk]:
    """Merge ranked dense/lexical candidates with Reciprocal Rank Fusion.

    A chunk appearing in both lists accumulates `1 / (k + rank)` from each
    list (ranks are 1-based); results are deduplicated by chunk and sorted
    by descending RRF score with deterministic tie-breaking.
    """
    merged: dict[UUID, _MergedCandidate] = {}

    for rank, candidate in enumerate(dense_candidates, start=1):
        entry = merged.get(candidate.chunk.id)
        if entry is None:
            entry = _MergedCandidate(chunk=candidate.chunk, document=candidate.document)
            merged[candidate.chunk.id] = entry
        entry.dense_score = candidate.score
        entry.rrf_score += 1.0 / (rrf_k + rank)

    for rank, candidate in enumerate(lexical_candidates, start=1):
        entry = merged.get(candidate.chunk.id)
        if entry is None:
            entry = _MergedCandidate(chunk=candidate.chunk, document=candidate.document)
            merged[candidate.chunk.id] = entry
        entry.lexical_score = candidate.score
        entry.rrf_score += 1.0 / (rrf_k + rank)

    ordered = sorted(
        merged.values(),
        key=lambda entry: (
            -entry.rrf_score,
            entry.document.title,
            entry.chunk.chunk_index,
            str(entry.chunk.id),
        ),
    )

    return [
        RetrievedChunk(
            chunk_id=entry.chunk.id,
            document_id=entry.document.id,
            document_title=entry.document.title,
            chunk_index=entry.chunk.chunk_index,
            content=entry.chunk.content,
            metadata=dict(entry.chunk.metadata_json),
            dense_score=entry.dense_score,
            lexical_score=entry.lexical_score,
            rrf_score=entry.rrf_score,
        )
        for entry in ordered[:top_k]
    ]


def _has_lexemes(query: str) -> bool:
    """Return True when the query contains any word character."""
    return _LEXEME_RE.search(query) is not None


class HybridRetriever:
    """Dense + lexical retrieval with RRF fusion, tenant/role isolated."""

    def __init__(
        self,
        session: AsyncSession,
        embedding_provider: BaseEmbeddingProvider,
        *,
        rrf_k: int = DEFAULT_RRF_K,
    ) -> None:
        if rrf_k <= 0:
            raise ValueError("rrf_k must be positive.")
        self._session = session
        self._embedding_provider = embedding_provider
        self._rrf_k = rrf_k

    @staticmethod
    def _candidate_limit(top_k: int) -> int:
        return max(top_k * 4, top_k)

    @staticmethod
    def _visible_document_ids(
        *,
        org_id: UUID,
        user_id: UUID | None,
        roles: Sequence[str],
    ) -> Select[Any]:
        """Select of document IDs visible to the caller (SQL-enforced)."""
        return build_visible_documents_query(
            org_id=org_id, user_id=user_id, roles=roles
        ).with_only_columns(Document.id)

    def build_dense_statement(
        self,
        query_vector: list[float],
        *,
        org_id: UUID,
        user_id: UUID | None,
        roles: Sequence[str],
        limit: int,
    ) -> Select[tuple[DocumentChunk, Document, float]]:
        """Cosine-distance dense search restricted to visible documents."""
        distance = DocumentChunk.embedding.cosine_distance(query_vector)
        visible_ids = self._visible_document_ids(
            org_id=org_id, user_id=user_id, roles=roles
        )
        return (
            select(DocumentChunk, Document, distance.label("dense_distance"))
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(
                DocumentChunk.org_id == org_id,
                DocumentChunk.document_id.in_(visible_ids),
                DocumentChunk.embedding.is_not(None),
            )
            .order_by(distance.asc())
            .limit(limit)
        )

    def build_lexical_statement(
        self,
        query: str,
        *,
        org_id: UUID,
        user_id: UUID | None,
        roles: Sequence[str],
        limit: int,
    ) -> Select[tuple[DocumentChunk, Document, float]]:
        """Full-text keyword search restricted to visible documents."""
        tsquery = func.plainto_tsquery("english", query)
        tsvector = func.to_tsvector("english", DocumentChunk.content)
        tsrank = func.ts_rank_cd(tsvector, tsquery)
        visible_ids = self._visible_document_ids(
            org_id=org_id, user_id=user_id, roles=roles
        )
        return (
            select(DocumentChunk, Document, tsrank.label("lexical_score"))
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(
                DocumentChunk.org_id == org_id,
                DocumentChunk.document_id.in_(visible_ids),
                tsvector.op("@@")(tsquery),
            )
            .order_by(tsrank.desc())
            .limit(limit)
        )

    async def search(
        self,
        query: str,
        *,
        org_id: UUID,
        user_id: UUID | None,
        roles: Sequence[str],
        top_k: int = 5,
    ) -> list[RetrievedChunk]:
        """Run hybrid retrieval and return the fused top-k chunks."""
        if top_k <= 0:
            raise ValueError("top_k must be positive.")
        if not query.strip():
            raise ValueError("query must not be empty.")

        limit = self._candidate_limit(top_k)
        query_vector = await self._embedding_provider.embed_text(query)
        if len(query_vector) != self._embedding_provider.dimension:
            raise ValueError(
                f"Query embedding dimension {len(query_vector)} does not "
                f"match provider dimension {self._embedding_provider.dimension}."
            )

        dense_result = await self._session.execute(
            self.build_dense_statement(
                query_vector,
                org_id=org_id,
                user_id=user_id,
                roles=roles,
                limit=limit,
            )
        )
        dense_candidates = [
            Candidate(
                chunk=row[DocumentChunk],
                document=row[Document],
                score=1.0 - float(row["dense_distance"]),
            )
            for row in dense_result.mappings()
        ]

        lexical_candidates: list[Candidate] = []
        if _has_lexemes(query):
            lexical_result = await self._session.execute(
                self.build_lexical_statement(
                    query,
                    org_id=org_id,
                    user_id=user_id,
                    roles=roles,
                    limit=limit,
                )
            )
            lexical_candidates = [
                Candidate(
                    chunk=row[DocumentChunk],
                    document=row[Document],
                    score=float(row["lexical_score"]),
                )
                for row in lexical_result.mappings()
            ]

        return reciprocal_rank_fusion(
            dense_candidates,
            lexical_candidates,
            top_k=top_k,
            rrf_k=self._rrf_k,
        )
