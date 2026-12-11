"""Multi-agent chat endpoint.

The orchestrator is built by a dependency factory from the request
session/embeddings/LLM providers, which keeps the route thin and lets
tests substitute a fully mocked orchestrator. Every completed chat
(including guardrail blocks and access denials) is audit-logged with the
selected agent, approval flag, and routing reason.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.graph import WorkOSOrchestrator
from app.agents.state import AgentResponse
from app.core.config import Settings, get_settings
from app.core.identity import CurrentIdentity, Identity
from app.db.session import get_session
from app.llm.base import BaseLLMProvider
from app.llm.factory import get_llm_provider
from app.llm.schemas import LLMProviderError
from app.models.audit_log import AuditLog
from app.rag.embeddings import BaseEmbeddingProvider, get_embedding_provider
from app.rag.qa import GroundedQAService
from app.rag.retriever import HybridRetriever
from app.schemas.agents import AgentChatRequest

router = APIRouter(prefix="/agents", tags=["agents"])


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


def get_workos_orchestrator(
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    embedding_provider: Annotated[
        BaseEmbeddingProvider, Depends(get_embedding_provider_dependency)
    ],
    llm_provider: Annotated[BaseLLMProvider, Depends(get_llm_provider_dependency)],
) -> WorkOSOrchestrator:
    """Build the orchestrator with retriever + grounded QA wired in."""
    retriever = HybridRetriever(session, embedding_provider)
    grounded_qa_service = GroundedQAService(session, retriever, llm_provider)
    return WorkOSOrchestrator(
        llm_provider,
        grounded_qa_service=grounded_qa_service,
        retriever=retriever,
        fast_llm_model=settings.fast_llm_model,
        specialist_model=settings.default_llm_model,
    )


def _require_org_id(identity: Identity) -> UUID:
    if identity.org_id is None:
        raise HTTPException(
            status_code=503, detail="Caller organization is not configured"
        )
    return identity.org_id


@router.post("/chat", response_model=AgentResponse)
async def chat(
    payload: Annotated[AgentChatRequest, Body(embed=False)],
    session: Annotated[AsyncSession, Depends(get_session)],
    identity: CurrentIdentity,
    orchestrator: Annotated[WorkOSOrchestrator, Depends(get_workos_orchestrator)],
) -> AgentResponse:
    """Route one chat message to a specialist agent (audited)."""
    org_id = _require_org_id(identity)

    try:
        response = await orchestrator.ask(
            payload.message,
            org_id=org_id,
            user_id=identity.user_id,
            roles=identity.roles,
            top_k=payload.top_k,
        )
    except LLMProviderError as exc:
        raise HTTPException(status_code=503, detail="LLM provider unavailable") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    session.add(
        AuditLog(
            org_id=org_id,
            user_id=identity.user_id,
            action="agent.chat",
            resource_type="agent",
            resource_id=None,
            details_json={
                "selected_agent": response.selected_agent,
                "requires_approval": response.requires_approval,
                "approval_reason": response.approval_reason,
                "routing_reason": response.routing_reason,
                "citation_count": len(response.citations),
                "audit_events": response.audit_events,
            },
        )
    )
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    return response
