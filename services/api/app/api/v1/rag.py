"""Hybrid retrieval and grounded Q&A routes.

Tenant and role context comes from the placeholder `CurrentIdentity`
dependency (no real authentication yet). Retrieval happens inside SQL
with visibility enforced before ranking; `/ask` additionally records an
`AuditLog` entry via `GroundedQAService`.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.identity import CurrentIdentity, Identity
from app.db.session import get_session
from app.llm.base import BaseLLMProvider
from app.llm.factory import get_llm_provider
from app.llm.schemas import LLMProviderError
from app.rag.embeddings import BaseEmbeddingProvider, get_embedding_provider
from app.rag.qa import GroundedQAService
from app.rag.retriever import HybridRetriever
from app.schemas.rag import (
    AskRequest,
    CitationResponse,
    GroundedAnswerResponse,
    RetrievedChunkResponse,
    SearchRequest,
)

router = APIRouter(prefix="/rag", tags=["rag"])


def get_llm_provider_dependency(
    settings: Annotated[Settings, Depends(get_settings)],
) -> BaseLLMProvider:
    """FastAPI dependency wrapping the settings-based LLM factory."""
    return get_llm_provider(settings)


def get_embedding_provider_dependency(
    settings: Annotated[Settings, Depends(get_settings)],
) -> BaseEmbeddingProvider:
    """FastAPI dependency wrapping the settings-based embedding factory."""
    return get_embedding_provider(settings)


def _require_org_id(identity: Identity) -> UUID:
    if identity.org_id is None:
        raise HTTPException(
            status_code=503, detail="Caller organization is not configured"
        )
    return identity.org_id


@router.post("/search", response_model=list[RetrievedChunkResponse])
async def search_chunks(
    payload: Annotated[SearchRequest, Body(embed=False)],
    session: Annotated[AsyncSession, Depends(get_session)],
    identity: CurrentIdentity,
    embedding_provider: Annotated[
        BaseEmbeddingProvider, Depends(get_embedding_provider_dependency)
    ],
) -> list[RetrievedChunkResponse]:
    """Hybrid dense+lexical search over the caller's visible documents."""
    org_id = _require_org_id(identity)
    retriever = HybridRetriever(session, embedding_provider)

    try:
        chunks = await retriever.search(
            payload.query,
            org_id=org_id,
            user_id=identity.user_id,
            roles=identity.roles,
            top_k=payload.top_k,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return [
        RetrievedChunkResponse(
            chunk_id=chunk.chunk_id,
            document_id=chunk.document_id,
            document_title=chunk.document_title,
            chunk_index=chunk.chunk_index,
            content=chunk.content,
            metadata=chunk.metadata,
            dense_score=chunk.dense_score,
            lexical_score=chunk.lexical_score,
            rrf_score=chunk.rrf_score,
        )
        for chunk in chunks
    ]


@router.post("/ask", response_model=GroundedAnswerResponse)
async def ask_question(
    payload: Annotated[AskRequest, Body(embed=False)],
    session: Annotated[AsyncSession, Depends(get_session)],
    identity: CurrentIdentity,
    embedding_provider: Annotated[
        BaseEmbeddingProvider, Depends(get_embedding_provider_dependency)
    ],
    llm_provider: Annotated[BaseLLMProvider, Depends(get_llm_provider_dependency)],
) -> GroundedAnswerResponse:
    """Answer a question grounded in retrieved chunks (audited)."""
    org_id = _require_org_id(identity)
    retriever = HybridRetriever(session, embedding_provider)
    service = GroundedQAService(session, retriever, llm_provider)

    try:
        answer = await service.ask(
            payload.query,
            org_id=org_id,
            user_id=identity.user_id,
            roles=identity.roles,
            top_k=payload.top_k,
        )
    except LLMProviderError as exc:
        raise HTTPException(status_code=503, detail="LLM provider unavailable") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return GroundedAnswerResponse(
        answer=answer.answer,
        citations=[
            CitationResponse(
                chunk_id=citation.chunk_id,
                document_id=citation.document_id,
                document_title=citation.document_title,
                chunk_index=citation.chunk_index,
                page=citation.page,
                section=citation.section,
                row=citation.row,
            )
            for citation in answer.citations
        ],
        grounded=answer.grounded,
    )
