"""LangGraph orchestration: guardrails -> routing -> specialist -> finalize.

Flow (deterministic conditional edges):

    guardrail_check --blocked--> finalize_response
                   \\--passed--> route_intent --denied--> finalize_response
                                               \\--authorized--> specialist
    specialist -> finalize_response -> END

Authorization is enforced centrally in the route node after intent
classification; prompt injection is screened before any LLM call.
"""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from langgraph.graph import END, START, StateGraph

from app.agents.guardrails import authorize_agent, screen_user_message
from app.agents.router import IntentRouter
from app.agents.specialists import Specialists
from app.agents.state import AgentResponse, AgentState
from app.llm.base import BaseLLMProvider
from app.rag.qa import GroundedQAService
from app.rag.retriever import HybridRetriever

_GUARDRAIL_REFUSAL = (
    "I can't process instructions that attempt to override my system "
    "instructions. Please rephrase your request as a normal question."
)

_FALLBACK_ANSWER = "I wasn't able to complete that request."


class WorkOSOrchestrator:
    """Service facade over the compiled multi-agent graph."""

    def __init__(
        self,
        llm_provider: BaseLLMProvider,
        *,
        grounded_qa_service: GroundedQAService | None = None,
        retriever: HybridRetriever | None = None,
        fast_llm_model: str | None = None,
        specialist_model: str | None = None,
    ) -> None:
        self._router = IntentRouter(llm_provider, fast_model=fast_llm_model)
        self._specialists = Specialists(
            llm_provider,
            grounded_qa_service=grounded_qa_service,
            retriever=retriever,
            specialist_model=specialist_model,
        )
        self._graph: Any = self._build_graph().compile()

    def _build_graph(self) -> StateGraph[AgentState]:
        builder: StateGraph[AgentState] = StateGraph(AgentState)
        builder.add_node("guardrail_check", self._guardrail_node)
        builder.add_node("route_intent", self._route_node)
        builder.add_node("knowledge", self._specialists.knowledge_node)
        builder.add_node("engineering", self._specialists.engineering_node)
        builder.add_node("finance", self._specialists.finance_node)
        builder.add_node("hr_executive", self._specialists.hr_executive_node)
        builder.add_node("finalize_response", self._finalize_node)

        builder.add_edge(START, "guardrail_check")
        builder.add_conditional_edges(
            "guardrail_check",
            self._after_guardrail,
            {"route": "route_intent", "finalize": "finalize_response"},
        )
        builder.add_conditional_edges(
            "route_intent",
            self._dispatch,
            {
                "knowledge": "knowledge",
                "engineering": "engineering",
                "finance": "finance",
                "hr_executive": "hr_executive",
                "finalize": "finalize_response",
            },
        )
        for node_name in ("knowledge", "engineering", "finance", "hr_executive"):
            builder.add_edge(node_name, "finalize_response")
        builder.add_edge("finalize_response", END)
        return builder

    async def _guardrail_node(self, state: AgentState) -> AgentState:
        result = screen_user_message(state["user_message"])
        audit_events = [
            *state.get("audit_events", []),
            (
                "guardrail.prompt_injection_blocked"
                if result.blocked
                else "guardrail.passed"
            ),
        ]
        if result.blocked:
            return {
                "blocked": True,
                "final_answer": _GUARDRAIL_REFUSAL,
                "audit_events": audit_events,
            }
        return {
            "user_message": result.sanitized_message,
            "audit_events": audit_events,
        }

    @staticmethod
    def _after_guardrail(state: AgentState) -> str:
        return "finalize" if state.get("blocked", False) else "route"

    async def _route_node(self, state: AgentState) -> AgentState:
        decision = await self._router.route(
            state["user_message"], state.get("roles", [])
        )
        audit_events = [
            *state.get("audit_events", []),
            f"router.selected.{decision.agent}",
        ]

        authorized, denial_reason = authorize_agent(
            decision.agent, state.get("roles", [])
        )
        if not authorized:
            return {
                "selected_agent": decision.agent,
                "routing_reason": decision.reason,
                "blocked": True,
                "final_answer": (
                    f"I can't route this request to the '{decision.agent}' "
                    f"agent. {denial_reason}"
                ),
                "audit_events": [*audit_events, "agent.access_denied"],
            }

        return {
            "selected_agent": decision.agent,
            "routing_reason": decision.reason,
            "audit_events": audit_events,
        }

    @staticmethod
    def _dispatch(state: AgentState) -> str:
        if state.get("blocked", False):
            return "finalize"
        return state.get("selected_agent") or "knowledge"

    @staticmethod
    async def _finalize_node(state: AgentState) -> AgentState:
        if state.get("final_answer"):
            return {}
        return {"final_answer": _FALLBACK_ANSWER}

    async def ask(
        self,
        message: str,
        *,
        org_id: UUID,
        user_id: UUID | None,
        roles: Sequence[str],
        top_k: int = 5,
    ) -> AgentResponse:
        """Run one message through the multi-agent graph."""
        initial_state: AgentState = {
            "org_id": org_id,
            "user_id": user_id,
            "roles": list(roles),
            "user_message": message,
            "top_k": top_k,
            "tool_outputs": {},
            "citations": [],
            "requires_approval": False,
            "approval_reason": None,
            "audit_events": [],
            "blocked": False,
        }
        result: AgentState = await self._graph.ainvoke(initial_state)
        return AgentResponse(
            answer=result.get("final_answer") or _FALLBACK_ANSWER,
            selected_agent=result.get("selected_agent"),
            routing_reason=result.get("routing_reason", ""),
            citations=result.get("citations", []),
            requires_approval=bool(result.get("requires_approval", False)),
            approval_reason=result.get("approval_reason"),
            audit_events=result.get("audit_events", []),
        )

    async def run(
        self,
        message: str,
        *,
        org_id: UUID,
        user_id: UUID | None,
        roles: Sequence[str],
        top_k: int = 5,
    ) -> AgentResponse:
        """Alias for `ask`."""
        return await self.ask(
            message, org_id=org_id, user_id=user_id, roles=roles, top_k=top_k
        )
