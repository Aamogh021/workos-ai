"""Embedding providers.

`FastEmbedProvider` runs BGE-small-en-v1.5 locally via ONNX. The model is
loaded lazily on first use (weights download then, never at import), and
inference runs in a thread via `asyncio.to_thread` so CPU-bound embedding
work never blocks FastAPI's event loop.
"""

from __future__ import annotations

import asyncio
import math
import threading
from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import TYPE_CHECKING

from app.core.config import Settings, get_settings

if TYPE_CHECKING:
    from fastembed import TextEmbedding


class BaseEmbeddingProvider(ABC):
    """Interface every embedding provider must implement."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Short provider identifier (e.g. ``"fastembed"``)."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        """The vector dimension produced by this provider."""

    @abstractmethod
    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed a batch of texts, returning one vector per text."""

    async def embed_text(self, text: str) -> list[float]:
        """Embed a single text."""
        vectors = await self.embed_texts([text])
        return vectors[0]


class FastEmbedProvider(BaseEmbeddingProvider):
    """Local embedding provider backed by fastembed (ONNX runtime)."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-en-v1.5",
        dimension: int = 384,
    ) -> None:
        self._model_name = model_name
        self._dimension = dimension
        self._model: TextEmbedding | None = None
        self._load_lock = threading.Lock()

    @property
    def provider_name(self) -> str:
        return "fastembed"

    @property
    def dimension(self) -> int:
        return self._dimension

    def _load_model(self) -> TextEmbedding:
        if self._model is None:
            with self._load_lock:
                if self._model is None:
                    from fastembed import TextEmbedding

                    self._model = TextEmbedding(model_name=self._model_name)
        return self._model

    def _embed_sync(self, texts: list[str]) -> list[list[float]]:
        model = self._load_model()
        vectors: list[list[float]] = []
        for raw_vector in model.embed(texts):
            values = [float(value) for value in raw_vector]
            if len(values) != self._dimension:
                raise ValueError(
                    f"Expected embedding dimension {self._dimension}, "
                    f"got {len(values)} for model '{self._model_name}'."
                )
            norm = math.sqrt(sum(value * value for value in values))
            if norm == 0.0:
                raise ValueError(
                    f"FastEmbed produced a zero vector for model '{self._model_name}'."
                )
            vectors.append([value / norm for value in values])
        return vectors

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed texts off-loaded to a worker thread."""
        if not texts:
            return []
        return await asyncio.to_thread(self._embed_sync, list(texts))


_cached_provider: FastEmbedProvider | None = None
_cache_lock = threading.Lock()


def get_embedding_provider(
    settings: Settings | None = None,
) -> BaseEmbeddingProvider:
    """Return the process-wide embedding provider for the given settings.

    The instance is cached so the underlying ONNX model is loaded once.
    Usable directly as a FastAPI dependency (settings default to
    `get_settings()`).
    """
    global _cached_provider

    active_settings = settings if settings is not None else get_settings()
    with _cache_lock:
        if (
            _cached_provider is None
            or _cached_provider._model_name != active_settings.embedding_model
            or _cached_provider._dimension != active_settings.embedding_dimension
        ):
            _cached_provider = FastEmbedProvider(
                model_name=active_settings.embedding_model,
                dimension=active_settings.embedding_dimension,
            )
        return _cached_provider
