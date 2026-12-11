"""Abstract LLM provider interface."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import TypeVar

from pydantic import BaseModel

from app.llm.schemas import LLMRequest, LLMResponse

T = TypeVar("T", bound=BaseModel)


class BaseLLMProvider(ABC):
    """Interface every LLM provider must implement."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Short provider identifier (e.g. ``"gemini"``)."""

    @abstractmethod
    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Generate a text response for the request."""

    @abstractmethod
    async def generate_structured(self, request: LLMRequest, schema: type[T]) -> T:
        """Generate a response validated against the given Pydantic schema."""

    @abstractmethod
    def stream(self, request: LLMRequest) -> AsyncIterator[str]:
        """Stream response text fragments for the request."""
