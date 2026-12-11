"""LangGraph state and structured routing/output schemas."""

from typing import Any, Literal, TypedDict
from uuid import UUID

from pydantic import BaseModel, Field

from app.rag.qa import Citation

AgentName = Literal["knowledge", "engineering", "finance", "hr_executive"]


class AgentState(TypedDict, total=False):
    """Mutable state threaded through the orchestration graph.

    All keys are optional because nodes return partial updates; the
    orchestrator seeds the identity/request fields before invocation.
    """

    org_id: UUID
    user_id: UUID | None
    roles: list[str]
    user_message: str
    top_k: int
    selected_agent: AgentName
    routing_reason: str
    tool_outputs: dict[str, Any]
    citations: list[Citation]
    final_answer: str
    requires_approval: bool
    approval_reason: str | None
    audit_events: list[str]
    blocked: bool


class RouteDecision(BaseModel):
    """Structured intent-routing output produced by the router LLM."""

    agent: AgentName
    reason: str = Field(min_length=1)


class AgentResponse(BaseModel):
    """Final orchestrator response returned by the chat endpoint."""

    answer: str
    selected_agent: AgentName | None = None
    routing_reason: str = ""
    citations: list[Citation] = Field(default_factory=list)
    requires_approval: bool = False
    approval_reason: str | None = None
    audit_events: list[str] = Field(default_factory=list)
