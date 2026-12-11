"""Provider-agnostic LLM request/response schemas.

These types are the only contract application code depends on; concrete
providers (e.g. Gemini) translate them to and from their native SDK types.
"""

from typing import Literal

from pydantic import BaseModel, Field

LLMRole = Literal["system", "user", "assistant"]


class LLMMessage(BaseModel):
    """A single chat message."""

    role: LLMRole
    content: str = Field(min_length=1)


class TokenUsage(BaseModel):
    """Token consumption reported by a provider (fields may be unknown)."""

    prompt_token_count: int | None = None
    candidates_token_count: int | None = None
    total_token_count: int | None = None


class LLMRequest(BaseModel):
    """A provider-agnostic generation request."""

    messages: list[LLMMessage] = Field(min_length=1)
    model: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_output_tokens: int | None = Field(default=None, gt=0)


class LLMResponse(BaseModel):
    """A provider-agnostic generation response."""

    text: str
    model: str
    provider: str
    usage: TokenUsage | None = None


class LLMProviderError(RuntimeError):
    """Raised when an LLM provider cannot fulfil a request.

    Providers wrap native SDK/network errors in this type so callers never
    depend on vendor-specific exception classes.
    """
