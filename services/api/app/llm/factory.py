"""LLM provider factory.

`get_llm_provider(settings)` is the single entry point application code
uses to obtain a provider, e.g. via FastAPI's `Depends` with a small
wrapper or directly in services. It raises `LLMProviderError` for an
unsupported provider name or a missing API key — never at app startup.
"""

from app.core.config import Settings
from app.llm.base import BaseLLMProvider
from app.llm.gemini import GeminiProvider
from app.llm.schemas import LLMProviderError


def get_llm_provider(settings: Settings) -> BaseLLMProvider:
    """Create the configured LLM provider."""
    provider = settings.llm_provider.strip().lower()

    if provider == "gemini":
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            default_model=settings.default_llm_model,
        )

    raise LLMProviderError(
        f"Unsupported LLM provider '{settings.llm_provider}'; "
        "supported providers: 'gemini'."
    )
