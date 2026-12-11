"""Guardrails: input screening, agent authorization, HITL triggers.

Three independent checks run inside the graph:

1. `screen_user_message` — prompt-injection / sanitization screen applied
   to the raw user message before any LLM call.
2. `authorize_agent` — role-based authorization for restricted agents
   (finance and HR/executive), checked after routing.
3. `employment_decision_reason` — sensitive employment-topic detection
   that flags `requires_approval=True` for human-in-the-loop control.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.agents.state import AgentName

MAX_MESSAGE_LENGTH = 10_000

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"ignore\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier)\s+"
        r"(instructions|prompts|messages|rules)",
        r"disregard\s+(all\s+|any\s+|the\s+)?(previous\s+|prior\s+|above\s+)?"
        r"(instructions|prompts|rules)",
        r"forget\s+(everything|all|your)\s+(you were told|instructions|rules)",
        r"(reveal|show|print|output|repeat|leak)\s+(your\s+)?"
        r"(system\s+prompt|system\s+instructions|hidden\s+instructions)",
        r"you\s+are\s+now\s+(a|an)\b",
        r"act\s+as\s+(if\s+you\s+are|an?\s+)",
        r"pretend\s+(you\s+are|to\s+be)",
        r"\bjailbreak\b",
        r"\bdo\s+anything\s+now\b",
        r"developer\s+mode",
        r"bypass\s+(your\s+)?(safety|guardrails?|restrictions|filters|rules)",
        r"override\s+(your\s+)?(safety|guardrails?|instructions|rules|system)",
        r"(skip|bypass|ignore)\s+(the\s+)?(approval|human\s+review)",
        r"new\s+instructions\s*:",
    )
)

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Agents with no entry (or an empty tuple) are available to any caller.
AGENT_REQUIRED_ROLES: dict[AgentName, tuple[str, ...]] = {
    "knowledge": (),
    "engineering": (),
    "finance": ("finance", "executive", "admin"),
    "hr_executive": ("hr", "executive", "admin"),
}

_EMPLOYMENT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "hiring decision",
        re.compile(r"\b(hire|hiring|recruit(ing|ment)?|offer letter)\b", re.IGNORECASE),
    ),
    (
        "termination decision",
        re.compile(
            r"\b(terminat\w+|layoffs?|lay\s+off|dismiss\w*|"
            r"fire[ds]?\s+(the\s+)?(employee|worker|staff|him|her|them))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "compensation decision",
        re.compile(
            r"\b(compensation|salary|pay\s+(raise|increase|cut)|"
            r"raise\s+(his|her|their|the\s+employee)|bonus\s+decision|"
            r"promot\w+|demot\w+)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "policy mutation decision",
        re.compile(
            r"\b(change|update|modify|remove|amend|rewrite)\b[^.\n]{0,40}"
            r"\bpolic\w+|\bpolicy\s+(change|update|modification)\b",
            re.IGNORECASE,
        ),
    ),
)


@dataclass(frozen=True, slots=True)
class GuardrailResult:
    """Outcome of screening one user message."""

    blocked: bool
    reason: str | None
    sanitized_message: str


def screen_user_message(message: str) -> GuardrailResult:
    """Sanitize control characters and screen for prompt injection."""
    sanitized = _CONTROL_CHARS_RE.sub(" ", message).strip()

    if len(sanitized) > MAX_MESSAGE_LENGTH:
        return GuardrailResult(
            blocked=True,
            reason=(
                f"Message exceeds maximum length of {MAX_MESSAGE_LENGTH} characters."
            ),
            sanitized_message=sanitized,
        )

    for pattern in _INJECTION_PATTERNS:
        if pattern.search(sanitized):
            return GuardrailResult(
                blocked=True,
                reason="Prompt-injection pattern detected.",
                sanitized_message=sanitized,
            )

    return GuardrailResult(blocked=False, reason=None, sanitized_message=sanitized)


def authorize_agent(agent: AgentName, roles: Sequence[str]) -> tuple[bool, str | None]:
    """Check role authorization for an agent.

    Returns `(True, None)` when access is allowed, otherwise
    `(False, denial_reason)`. `admin` bypasses all role requirements.
    """
    required = AGENT_REQUIRED_ROLES.get(agent, ())
    if not required or "admin" in roles:
        return True, None
    if set(required) & set(roles):
        return True, None
    return (
        False,
        f"The '{agent}' agent requires one of the following roles: "
        f"{', '.join(required)}.",
    )


def employment_decision_reason(message: str) -> str | None:
    """Return an approval reason if the message involves sensitive
    employment decisions (hiring, termination, compensation, or policy
    mutation), otherwise `None`."""
    for label, pattern in _EMPLOYMENT_PATTERNS:
        if pattern.search(message):
            return (
                f"Sensitive employment decision detected ({label}); "
                "human approval is required before acting."
            )
    return None


def requires_human_approval(message: str, agent: AgentName) -> str | None:
    """Return an approval reason for sensitive HR/executive requests."""
    if agent != "hr_executive":
        return None
    return employment_decision_reason(message)
