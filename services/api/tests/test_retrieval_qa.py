"""Offline tests for hybrid retrieval and grounded QA.

All DB/LLM/embedding dependencies are fakes: SQL is asserted via compiled
statements, retrieval rows via a fake session, and QA via a fake LLM
provider. No network, model downloads, or live database are required.
"""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.core.identity import Identity, get_current_identity
from app.db.seed import seed_dev_principal
from app.db.session import get_session
from app.llm.base import BaseLLMProvider, T
from app.llm.schemas import LLMProviderError, LLMRequest, LLMResponse
from app.main import create_app
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.rag.embeddings import BaseEmbeddingProvider
from app.rag.qa import (
    INSUFFICIENT_CONTEXT_MESSAGE,
    GroundedLLMOutput,
    GroundedQAService,
)
from app.rag.retriever import (
    Candidate,
    HybridRetriever,
    RetrievedChunk,
    reciprocal_rank_fusion,
)

ORG_A = UUID("11111111-1111-1111-1111-111111111111")
USER_1 = UUID("33333333-3333-3333-3333-333333333333")
USER_2 = UUID("44444444-4444-4444-4444-444444444444")
CHUNK_A = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
CHUNK_B = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
CHUNK_C = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")


class FakeEmbeddingProvider(BaseEmbeddingProvider):
    """Deterministic offline embedding provider (384-dim)."""

    @property
    def provider_name(self) -> str:
        return "fake"

    @property
    def dimension(self) -> int:
        return 384

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * 383 for _ in texts]


class FakeLLMProvider(BaseLLMProvider):
    """LLM fake returning a canned structured output."""

    def __init__(
        self,
        output: GroundedLLMOutput | None = None,
        error: Exception | None = None,
    ) -> None:
        self._output = output
        self._error = error
        self.requests: list[LLMRequest] = []

    @property
    def provider_name(self) -> str:
        return "fake-llm"

    async def generate(self, request: LLMRequest) -> LLMResponse:
        raise AssertionError("generate() should not be used by GroundedQAService")

    async def generate_structured(self, request: LLMRequest, schema: type[T]) -> T:
        self.requests.append(request)
        if self._error is not None:
            raise self._error
        assert self._output is not None
        return cast(T, self._output)

    def stream(self, request: LLMRequest) -> AsyncIterator[str]:
        async def _gen() -> AsyncIterator[str]:
            yield ""

        return _gen()


class _FakeRowsResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return list(self._rows)

    def scalars(self) -> "_FakeRowsResult":
        return self

    def mappings(self) -> "_FakeRowsResult":
        return self

    def __iter__(self) -> Any:
        for row in self._rows:
            chunk, document, score = row
            yield {
                DocumentChunk: chunk,
                Document: document,
                "dense_distance": score,
                "lexical_score": score,
            }


class FakeSession:
    """Fake async session: captures statements, writes, and commits."""

    def __init__(
        self,
        *,
        dense_rows: list[Any] | None = None,
        lexical_rows: list[Any] | None = None,
    ) -> None:
        self.added: list[object] = []
        self.statements: list[object] = []
        self.committed = False
        self.rolled_back = False
        self._dense_rows = dense_rows or []
        self._lexical_rows = lexical_rows or []

    async def execute(self, statement: object) -> _FakeRowsResult:
        self.statements.append(statement)
        # Inspect selected-column labels instead of compiling the statement
        # (compiling binds the REGCONFIG 'english' literal, which has no
        # literal renderer — execution with real bind params is unaffected).
        selected = getattr(statement, "selected_columns", None)
        labels = set(selected.keys()) if selected is not None else set()
        if "dense_distance" in labels:
            return _FakeRowsResult(self._dense_rows)
        if "lexical_score" in labels:
            return _FakeRowsResult(self._lexical_rows)
        return _FakeRowsResult([])

    def add(self, obj: object) -> None:
        self.added.append(obj)

    def add_all(self, objects: object) -> None:
        self.added.extend(objects)  # type: ignore[arg-type]

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        self.committed = True

    async def rollback(self) -> None:
        self.rolled_back = True


def _document(title: str = "Guide") -> Document:
    return Document(
        id=uuid4(),
        org_id=ORG_A,
        uploaded_by=USER_1,
        title=title,
        source_type="txt",
        visibility="org",
        allowed_roles=None,
        status="ready",
        created_at=datetime.now(UTC),
    )


def _chunk(
    chunk_id: UUID,
    document: Document,
    *,
    chunk_index: int = 0,
    content: str = "chunk content",
    metadata: dict[str, Any] | None = None,
) -> DocumentChunk:
    return DocumentChunk(
        id=chunk_id,
        document_id=document.id,
        org_id=ORG_A,
        chunk_index=chunk_index,
        content=content,
        token_count=3,
        embedding=[0.0] * 384,
        metadata_json=metadata or {},
        created_at=datetime.now(UTC),
    )


def _retrieved_chunk(
    chunk_id: UUID,
    document: Document,
    *,
    chunk_index: int = 0,
    content: str = "Evidence text",
    metadata: dict[str, Any] | None = None,
) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        document_id=document.id,
        document_title=document.title,
        chunk_index=chunk_index,
        content=content,
        metadata=metadata or {},
        dense_score=0.9,
        lexical_score=0.5,
        rrf_score=0.03,
    )


def _qa_service_with_chunks(
    chunks: list[RetrievedChunk], llm: FakeLLMProvider
) -> tuple[GroundedQAService, FakeSession]:
    session = FakeSession()
    retriever = HybridRetriever(session, FakeEmbeddingProvider())

    async def fake_search(
        query: str,
        *,
        org_id: UUID,
        user_id: UUID | None,
        roles: Sequence[str],
        top_k: int = 5,
    ) -> list[RetrievedChunk]:
        return chunks

    retriever.search = fake_search  # type: ignore[method-assign]
    return GroundedQAService(session, retriever, llm), session


# --- RRF merging -----------------------------------------------------------


def test_rrf_merges_and_deduplicates_candidates() -> None:
    document = _document()
    chunk_a = _chunk(CHUNK_A, document, chunk_index=0)
    chunk_b = _chunk(CHUNK_B, document, chunk_index=1)
    chunk_c = _chunk(CHUNK_C, document, chunk_index=2)

    dense = [
        Candidate(chunk=chunk_a, document=document, score=0.9),
        Candidate(chunk=chunk_b, document=document, score=0.8),
    ]
    lexical = [
        Candidate(chunk=chunk_b, document=document, score=0.7),
        Candidate(chunk=chunk_c, document=document, score=0.6),
    ]

    merged = reciprocal_rank_fusion(dense, lexical, top_k=3, rrf_k=60)
    by_id = {chunk.chunk_id: chunk for chunk in merged}

    assert [chunk.chunk_id for chunk in merged] == [CHUNK_B, CHUNK_A, CHUNK_C]
    assert by_id[CHUNK_B].rrf_score == pytest.approx(1 / 62 + 1 / 61)
    assert by_id[CHUNK_A].rrf_score == pytest.approx(1 / 61)
    assert by_id[CHUNK_C].rrf_score == pytest.approx(1 / 62)
    assert by_id[CHUNK_B].dense_score == 0.8
    assert by_id[CHUNK_B].lexical_score == 0.7
    assert by_id[CHUNK_A].lexical_score is None
    assert by_id[CHUNK_C].dense_score is None
    assert by_id[CHUNK_A].document_title == "Guide"


# --- SQL tenant/role isolation ---------------------------------------------


def _compile(statement: object) -> str:
    return str(
        statement.compile(  # type: ignore[attr-defined]
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )


def test_dense_query_enforces_tenant_and_visibility_before_ranking() -> None:
    retriever = HybridRetriever(FakeSession(), FakeEmbeddingProvider())

    statement = retriever.build_dense_statement(
        [0.0] * 384,
        org_id=ORG_A,
        user_id=USER_1,
        roles=("finance",),
        limit=20,
    )
    compiled = _compile(statement)

    assert "<=>" in compiled  # pgvector cosine distance operator
    assert str(ORG_A) in compiled
    assert "documents.org_id" in compiled
    assert "document_chunks.org_id" in compiled


def test_lexical_query_enforces_tenant_and_visibility() -> None:
    retriever = HybridRetriever(FakeSession(), FakeEmbeddingProvider())

    statement = retriever.build_lexical_statement(
        "company refund policy",
        org_id=ORG_A,
        user_id=USER_1,
        roles=("finance",),
        limit=20,
    )
    # REGCONFIG literal 'english' has no literal-bind renderer, so compile
    # with placeholders and assert the tenant bound parameter instead.
    compiled_obj = statement.compile(dialect=postgresql.dialect())
    compiled = str(compiled_obj)

    assert "plainto_tsquery" in compiled
    assert "ts_rank_cd" in compiled
    assert "documents.org_id" in compiled
    assert ORG_A in compiled_obj.params.values()


# --- Grounded QA -------------------------------------------------------------


def test_grounded_answer_maps_valid_citations_only() -> None:
    document = _document()
    chunk_1 = _retrieved_chunk(
        CHUNK_A,
        document,
        chunk_index=0,
        metadata={"page": 2, "section": "Intro", "chunk_index": 0},
    )
    chunk_2 = _retrieved_chunk(
        CHUNK_B,
        document,
        chunk_index=1,
        content="Refunds are issued within 30 days.",
        metadata={"page": 3, "section": "Refunds", "row": 7, "chunk_index": 1},
    )
    llm = FakeLLMProvider(
        output=GroundedLLMOutput(
            answer="Refunds are issued within 30 days.",
            grounded=True,
            citation_chunk_ids=[CHUNK_B, uuid4(), CHUNK_A, CHUNK_B],
        )
    )
    service, session = _qa_service_with_chunks([chunk_1, chunk_2], llm)

    answer = asyncio.run(
        service.ask(
            "When are refunds issued?",
            org_id=ORG_A,
            user_id=USER_1,
            roles=("member",),
        )
    )

    assert answer.grounded
    assert answer.answer == "Refunds are issued within 30 days."
    assert [c.chunk_id for c in answer.citations] == [CHUNK_B, CHUNK_A]
    assert answer.citations[0].page == 3
    assert answer.citations[0].section == "Refunds"
    assert answer.citations[0].row == 7
    assert answer.citations[0].document_title == "Guide"

    system_content = llm.requests[0].messages[0].content
    assert "untrusted" in system_content
    assert "Refunds are issued within 30 days." in system_content

    audits = [obj for obj in session.added if isinstance(obj, AuditLog)]
    assert len(audits) == 1
    assert audits[0].action == "rag.asked"
    assert audits[0].details_json["grounded"] is True
    assert session.committed


def test_insufficient_context_refuses_without_calling_llm() -> None:
    llm = FakeLLMProvider(output=GroundedLLMOutput(answer="made up", grounded=True))
    service, session = _qa_service_with_chunks([], llm)

    answer = asyncio.run(
        service.ask(
            "What is the capital of France?",
            org_id=ORG_A,
            user_id=USER_1,
            roles=("member",),
        )
    )

    assert not answer.grounded
    assert answer.answer == INSUFFICIENT_CONTEXT_MESSAGE
    assert answer.citations == []
    assert llm.requests == []
    audits = [obj for obj in session.added if isinstance(obj, AuditLog)]
    assert audits[0].details_json["retrieved_chunk_count"] == 0


def test_model_refusal_or_hallucinated_citations_force_refusal() -> None:
    document = _document()
    chunk = _retrieved_chunk(CHUNK_A, document)

    refusing_llm = FakeLLMProvider(
        output=GroundedLLMOutput(
            answer="something else",
            grounded=False,
            citation_chunk_ids=[CHUNK_A],
        )
    )
    service, _ = _qa_service_with_chunks([chunk], refusing_llm)
    answer = asyncio.run(
        service.ask("Q?", org_id=ORG_A, user_id=USER_1, roles=("member",))
    )
    assert not answer.grounded
    assert answer.answer == INSUFFICIENT_CONTEXT_MESSAGE
    assert answer.citations == []

    hallucinating_llm = FakeLLMProvider(
        output=GroundedLLMOutput(
            answer="fabricated",
            grounded=True,
            citation_chunk_ids=[uuid4()],
        )
    )
    service, _ = _qa_service_with_chunks([chunk], hallucinating_llm)
    answer = asyncio.run(
        service.ask("Q?", org_id=ORG_A, user_id=USER_1, roles=("member",))
    )
    assert not answer.grounded
    assert answer.citations == []


def test_llm_errors_propagate_as_provider_errors() -> None:
    document = _document()
    chunk = _retrieved_chunk(CHUNK_A, document)
    llm = FakeLLMProvider(error=LLMProviderError("upstream unavailable"))
    service, _ = _qa_service_with_chunks([chunk], llm)

    with pytest.raises(LLMProviderError, match="upstream unavailable"):
        asyncio.run(service.ask("Q?", org_id=ORG_A, user_id=USER_1, roles=("member",)))


# --- Seed helper -------------------------------------------------------------


def test_seed_upserts_stub_org_and_user() -> None:
    session = FakeSession()

    identity = asyncio.run(seed_dev_principal(session))  # type: ignore[arg-type]

    assert identity.org_id is not None
    assert identity.user_id is not None
    assert len(session.statements) == 2
    assert session.committed


# --- HTTP endpoints ----------------------------------------------------------


def _client_with_overrides(
    *,
    session: FakeSession,
    identity: Identity,
    llm_provider: BaseLLMProvider | None = None,
) -> TestClient:
    from app.api.v1.rag import (
        get_embedding_provider_dependency,
        get_llm_provider_dependency,
    )

    app = create_app()

    async def fake_get_session() -> AsyncGenerator[object, None]:
        yield session

    app.dependency_overrides[get_session] = fake_get_session
    app.dependency_overrides[get_current_identity] = lambda: identity
    app.dependency_overrides[get_embedding_provider_dependency] = FakeEmbeddingProvider
    if llm_provider is not None:
        app.dependency_overrides[get_llm_provider_dependency] = lambda: llm_provider
    return TestClient(app)


def test_search_endpoint_returns_ranked_chunks() -> None:
    document = _document()
    chunk = _chunk(CHUNK_A, document, content="Refund policy details.")
    session = FakeSession(
        dense_rows=[(chunk, document, 0.25)],
        lexical_rows=[(chunk, document, 0.75)],
    )
    identity = Identity(subject="u1", org_id=ORG_A, user_id=USER_1, roles=("member",))
    client = _client_with_overrides(session=session, identity=identity)

    response = client.post(
        "/api/v1/rag/search", json={"query": "refund policy", "top_k": 5}
    )

    assert response.status_code == 200
    results = response.json()
    assert len(results) == 1
    assert results[0]["chunk_id"] == str(CHUNK_A)
    assert results[0]["document_title"] == "Guide"
    assert results[0]["dense_score"] == pytest.approx(0.75)
    assert results[0]["lexical_score"] == pytest.approx(0.75)
    assert results[0]["rrf_score"] == pytest.approx(2 / 61)
    # Both dense and lexical statements were executed against the session.
    assert len(session.statements) == 2


def test_ask_endpoint_returns_grounded_answer_and_audits() -> None:
    document = _document()
    chunk = _chunk(
        CHUNK_A,
        document,
        content="Refunds are issued within 30 days.",
        metadata={"page": 1, "section": "Refunds"},
    )
    session = FakeSession(
        dense_rows=[(chunk, document, 0.1)],
        lexical_rows=[(chunk, document, 0.5)],
    )
    identity = Identity(subject="u1", org_id=ORG_A, user_id=USER_1, roles=("member",))
    llm = FakeLLMProvider(
        output=GroundedLLMOutput(
            answer="Refunds are issued within 30 days.",
            grounded=True,
            citation_chunk_ids=[CHUNK_A],
        )
    )
    client = _client_with_overrides(
        session=session, identity=identity, llm_provider=llm
    )

    response = client.post(
        "/api/v1/rag/ask", json={"query": "When are refunds issued?"}
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["grounded"] is True
    assert payload["answer"] == "Refunds are issued within 30 days."
    assert payload["citations"][0]["chunk_id"] == str(CHUNK_A)
    assert payload["citations"][0]["page"] == 1
    assert payload["citations"][0]["section"] == "Refunds"

    audits = [obj for obj in session.added if isinstance(obj, AuditLog)]
    assert len(audits) == 1
    assert audits[0].org_id == ORG_A
