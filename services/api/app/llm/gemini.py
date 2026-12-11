"""Google Gemini adapter built on the official ``google-genai`` SDK.

Uses the async client surface (`client.aio`). All native SDK/network
errors are wrapped in `LLMProviderError`.
"""

from collections.abc import AsyncIterator
from typing import Any, cast

from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError

from app.llm.base import BaseLLMProvider, T
from app.llm.schemas import LLMProviderError, LLMRequest, LLMResponse, TokenUsage


class GeminiProvider(BaseLLMProvider):
    """LLM provider backed by Google Gemini via `google.genai.Client`."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        default_model: str | None = None,
        client: genai.Client | None = None,
    ) -> None:
        if client is None:
            if not api_key:
                raise LLMProviderError(
                    "Gemini API key is not configured; set GEMINI_API_KEY "
                    "in the environment."
                )
            client = genai.Client(api_key=api_key)
        self._client = client
        self._default_model = default_model

    @property
    def provider_name(self) -> str:
        return "gemini"

    def _resolve_model(self, request: LLMRequest) -> str:
        model = request.model or self._default_model
        if not model:
            raise LLMProviderError(
                "No Gemini model configured; set request.model or DEFAULT_LLM_MODEL."
            )
        return model

    @staticmethod
    def _build_contents(request: LLMRequest) -> list[types.Content]:
        contents: list[types.Content] = []
        for message in request.messages:
            if message.role == "system":
                continue
            role = "model" if message.role == "assistant" else "user"
            contents.append(
                types.Content(role=role, parts=[types.Part(text=message.content)])
            )
        return contents

    @staticmethod
    def _build_config(
        request: LLMRequest,
        *,
        response_schema: type[BaseModel] | None = None,
    ) -> types.GenerateContentConfig:
        fields: dict[str, Any] = {}

        system_parts = [
            message.content for message in request.messages if message.role == "system"
        ]
        if system_parts:
            fields["system_instruction"] = "\n\n".join(system_parts)
        if request.temperature is not None:
            fields["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            fields["max_output_tokens"] = request.max_output_tokens
        if response_schema is not None:
            fields["response_mime_type"] = "application/json"
            fields["response_schema"] = response_schema

        return types.GenerateContentConfig(**fields)

    @staticmethod
    def _map_usage(response: types.GenerateContentResponse) -> TokenUsage | None:
        usage = response.usage_metadata
        if usage is None:
            return None
        return TokenUsage(
            prompt_token_count=usage.prompt_token_count,
            candidates_token_count=usage.candidates_token_count,
            total_token_count=usage.total_token_count,
        )

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Generate text using the Gemini async client."""
        model = self._resolve_model(request)
        try:
            response = await self._client.aio.models.generate_content(
                model=model,
                contents=self._build_contents(request),
                config=self._build_config(request),
            )
            text = response.text or ""
        except Exception as exc:
            raise LLMProviderError(
                f"Gemini generation failed for model '{model}': {exc}"
            ) from exc

        return LLMResponse(
            text=text,
            model=response.model_version or model,
            provider=self.provider_name,
            usage=self._map_usage(response),
        )

    async def generate_structured(self, request: LLMRequest, schema: type[T]) -> T:
        """Generate JSON output validated against `schema`."""
        model = self._resolve_model(request)
        try:
            response = await self._client.aio.models.generate_content(
                model=model,
                contents=self._build_contents(request),
                config=self._build_config(request, response_schema=schema),
            )
            parsed = response.parsed
            text = response.text or ""
        except Exception as exc:
            raise LLMProviderError(
                f"Gemini structured generation failed for model '{model}': {exc}"
            ) from exc

        if isinstance(parsed, schema):
            return parsed
        if parsed is not None:
            return cast(T, parsed)
        try:
            return schema.model_validate_json(text)
        except (ValidationError, ValueError) as exc:
            raise LLMProviderError(
                f"Gemini structured output for model '{model}' did not "
                f"validate against {schema.__name__}: {exc}"
            ) from exc

    async def stream(self, request: LLMRequest) -> AsyncIterator[str]:
        """Stream text fragments using the Gemini async client."""
        model = self._resolve_model(request)
        try:
            response_stream = await self._client.aio.models.generate_content_stream(
                model=model,
                contents=self._build_contents(request),
                config=self._build_config(request),
            )
            async for chunk in response_stream:
                text = chunk.text
                if text:
                    yield text
        except Exception as exc:
            raise LLMProviderError(
                f"Gemini streaming failed for model '{model}': {exc}"
            ) from exc
