"""Offline unit tests for the LLM provider abstraction and Gemini adapter.

No real network calls are made: `GeminiProvider` is exercised with an
injected fake client, and factory tests only construct clients.
"""

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel

from app.core.config import Settings
from app.llm.factory import get_llm_provider
from app.llm.gemini import GeminiProvider
from app.llm.schemas import LLMMessage, LLMProviderError, LLMRequest


class _Answer(BaseModel):
    answer: str
    value: int


class _FakeModels:
    """Fake `client.aio.models` surface recording calls."""

    def __init__(self, response: object = None, error: Exception | None = None) -> None:
        self._response = response
        self._error = error
        self.calls: list[dict[str, Any]] = []

    async def generate_content(self, **kwargs: Any) -> object:
        self.calls.append(kwargs)
        if self._error is not None:
            raise self._error
        return self._response


def _provider_with_fake(
    response: object = None, error: Exception | None = None
) -> tuple[GeminiProvider, _FakeModels]:
    fake_models = _FakeModels(response=response, error=error)
    fake_client = SimpleNamespace(aio=SimpleNamespace(models=fake_models))
    provider = GeminiProvider(client=fake_client, default_model="gemini-test-model")
    return provider, fake_models


def _settings(**overrides: Any) -> Settings:
    kwargs: dict[str, Any] = {"_env_file": None, "gemini_api_key": "test-key"}
    kwargs.update(overrides)
    return Settings(**kwargs)


def _fake_gemini_response(**overrides: Any) -> SimpleNamespace:
    fields: dict[str, Any] = {
        "text": "hello from gemini",
        "model_version": "gemini-fake-v1",
        "usage_metadata": SimpleNamespace(
            prompt_token_count=3,
            candidates_token_count=2,
            total_token_count=5,
        ),
        "parsed": None,
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


def test_settings_llm_defaults() -> None:
    settings = Settings(_env_file=None, gemini_api_key=None)

    assert settings.llm_provider == "gemini"
    assert settings.gemini_api_key is None
    assert settings.default_llm_model == "gemini-4-hydrogen"
    assert settings.fast_llm_model == "gemini-3.5-flash-lite"


def test_factory_returns_gemini_provider() -> None:
    provider = get_llm_provider(_settings())

    assert isinstance(provider, GeminiProvider)
    assert provider.provider_name == "gemini"


def test_factory_missing_api_key_raises() -> None:
    with pytest.raises(LLMProviderError, match="GEMINI_API_KEY"):
        get_llm_provider(_settings(gemini_api_key=None))


def test_factory_unsupported_provider_raises() -> None:
    with pytest.raises(LLMProviderError, match="Unsupported LLM provider"):
        get_llm_provider(_settings(llm_provider="unsupported-provider"))


def test_gemini_provider_requires_key_or_client() -> None:
    with pytest.raises(LLMProviderError, match="GEMINI_API_KEY"):
        GeminiProvider(api_key=None)
    with pytest.raises(LLMProviderError, match="GEMINI_API_KEY"):
        GeminiProvider(api_key="")


def test_generate_with_mocked_gemini() -> None:
    provider, fake_models = _provider_with_fake(response=_fake_gemini_response())
    request = LLMRequest(
        messages=[
            LLMMessage(role="system", content="Be brief."),
            LLMMessage(role="user", content="Say hello."),
        ],
        temperature=0.5,
    )

    response = asyncio.run(provider.generate(request))

    assert response.text == "hello from gemini"
    assert response.model == "gemini-fake-v1"
    assert response.provider == "gemini"
    assert response.usage is not None
    assert response.usage.prompt_token_count == 3
    assert response.usage.candidates_token_count == 2
    assert response.usage.total_token_count == 5

    call = fake_models.calls[0]
    assert call["model"] == "gemini-test-model"
    assert call["config"].system_instruction == "Be brief."
    assert call["config"].temperature == 0.5
    assert call["contents"][0].role == "user"


def test_generate_structured_with_mocked_gemini() -> None:
    expected = _Answer(answer="yes", value=42)
    provider, fake_models = _provider_with_fake(
        response=_fake_gemini_response(
            text='{"answer": "yes", "value": 42}',
            parsed=expected,
        )
    )
    request = LLMRequest(messages=[LLMMessage(role="user", content="Answer.")])

    result = asyncio.run(provider.generate_structured(request, _Answer))

    assert result == expected
    call = fake_models.calls[0]
    assert call["config"].response_mime_type == "application/json"
    assert call["config"].response_schema is _Answer


def test_generate_wraps_sdk_errors() -> None:
    provider, _ = _provider_with_fake(error=RuntimeError("upstream boom"))
    request = LLMRequest(messages=[LLMMessage(role="user", content="Hi.")])

    with pytest.raises(LLMProviderError, match="upstream boom"):
        asyncio.run(provider.generate(request))
