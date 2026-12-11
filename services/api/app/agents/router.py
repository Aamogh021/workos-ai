"""LLM-based intent router for specialist agent selection."""

from collections.abc import Sequence

from app.agents.state import RouteDecision
from app.llm.base import BaseLLMProvider
from app.llm.schemas import LLMMessage, LLMRequest

_ROUTER_SYSTEM_PROMPT = """You are the intent router for WorkOS AI.

Classify the user's request into exactly one specialist agent:

- "knowledge": questions answerable from internal company documents
  (policies, guides, past records) — the Company Brain.
- "engineering": technical explanation, codebase or architecture
  questions, debugging, code or PR review.
- "finance": budgets, expenditure, variance, financial reports, or
  anomaly analysis.
- "hr_executive": HR policy, onboarding, people operations, or
  executive KPI/leadership summaries.

Caller roles: {roles}

Choose the single best agent even if the request touches several areas.
Authorization is enforced separately after routing. Give a one-sentence
reason for your choice."""


class IntentRouter:
    """Classifies a user message with the (fast) router LLM model."""

    def __init__(
        self,
        llm_provider: BaseLLMProvider,
        *,
        fast_model: str | None = None,
    ) -> None:
        self._llm_provider = llm_provider
        self._fast_model = fast_model

    async def route(self, message: str, roles: Sequence[str]) -> RouteDecision:
        """Return the routing decision for one user message."""
        roles_text = ", ".join(roles) if roles else "(none)"
        request = LLMRequest(
            messages=[
                LLMMessage(
                    role="system",
                    content=_ROUTER_SYSTEM_PROMPT.format(roles=roles_text),
                ),
                LLMMessage(role="user", content=message),
            ],
            model=self._fast_model,
            temperature=0.0,
        )
        return await self._llm_provider.generate_structured(request, RouteDecision)
