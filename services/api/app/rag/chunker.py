"""Structure-aware text chunker.

Chunking is token-based (whitespace tokens) and block-aware: windows never
cross `ParsedBlock` boundaries (pages, sections, paragraphs, CSV rows),
so metadata stays exact. Each chunk records deterministic metadata:
`chunk_index` (0-based, global), `page`, `section`, and `row` when set.
Content is sliced from the original block text, preserving formatting.
"""

import re
from dataclasses import dataclass
from typing import Any

from app.rag.parsers import ParsedDocument

_TOKEN_RE = re.compile(r"\S+")


@dataclass(frozen=True, slots=True)
class DocumentChunkData:
    """One chunk ready for embedding and persistence."""

    content: str
    token_count: int
    metadata: dict[str, Any]


def chunk_parsed_document(
    parsed: ParsedDocument,
    *,
    chunk_size_tokens: int,
    chunk_overlap_tokens: int,
) -> list[DocumentChunkData]:
    """Split a parsed document into overlapping token windows per block."""
    if chunk_size_tokens <= 0:
        raise ValueError("chunk_size_tokens must be positive.")
    if not 0 <= chunk_overlap_tokens < chunk_size_tokens:
        raise ValueError("chunk_overlap_tokens must be >= 0 and < chunk_size_tokens.")

    step = chunk_size_tokens - chunk_overlap_tokens
    chunks: list[DocumentChunkData] = []

    for block in parsed.blocks:
        tokens = list(_TOKEN_RE.finditer(block.text))
        if not tokens:
            continue

        for start in range(0, len(tokens), step):
            window = tokens[start : start + chunk_size_tokens]
            metadata: dict[str, Any] = {
                "chunk_index": len(chunks),
                "page": block.page,
                "section": block.section,
            }
            if block.row is not None:
                metadata["row"] = block.row

            chunks.append(
                DocumentChunkData(
                    content=block.text[window[0].start() : window[-1].end()],
                    token_count=len(window),
                    metadata=metadata,
                )
            )

            if start + chunk_size_tokens >= len(tokens):
                break

    return chunks
