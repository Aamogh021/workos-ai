"""Offline tests for document ingestion: parsing, chunking, persistence
shape, tenant isolation, and role-based visibility.

Embeddings use a deterministic fake provider and sessions are fakes, so
these tests run in milliseconds with no model downloads or database.
"""

import asyncio
import io
from collections.abc import AsyncGenerator, Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.core.identity import Identity, get_current_identity
from app.db.session import get_session
from app.main import create_app
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.rag.chunker import chunk_parsed_document
from app.rag.embeddings import BaseEmbeddingProvider, get_embedding_provider
from app.rag.ingestion import (
    EmptyDocumentError,
    IngestionService,
    build_visible_documents_query,
    is_document_visible,
)
from app.rag.parsers import UnsupportedDocumentTypeError, parse_document

ORG_A = UUID("11111111-1111-1111-1111-111111111111")
ORG_B = UUID("22222222-2222-2222-2222-222222222222")
USER_1 = UUID("33333333-3333-3333-3333-333333333333")
USER_2 = UUID("44444444-4444-4444-4444-444444444444")


class FakeEmbeddingProvider(BaseEmbeddingProvider):
    """Deterministic offline embedding provider (384-dim)."""

    @property
    def provider_name(self) -> str:
        return "fake"

    @property
    def dimension(self) -> int:
        return 384

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vector = [0.0] * self.dimension
            vector[0] = float(len(text) % 97) / 97.0
            vectors.append(vector)
        return vectors


class FakeSession:
    """Minimal async-session fake capturing added objects."""

    def __init__(self) -> None:
        self.added: list[object] = []
        self.committed = False
        self.rolled_back = False

    def add(self, obj: object) -> None:
        self.added.append(obj)

    def add_all(self, objects: object) -> None:
        self.added.extend(objects)  # type: ignore[arg-type]

    async def flush(self) -> None:
        # Mirror SQLAlchemy column defaults applied on a real flush.
        for obj in self.added:
            if isinstance(obj, Document) and obj.id is None:
                obj.id = uuid4()
            if getattr(obj, "created_at", None) is None and hasattr(obj, "created_at"):
                obj.created_at = datetime.now(UTC)  # type: ignore[attr-defined]

    async def commit(self) -> None:
        self.committed = True

    async def rollback(self) -> None:
        self.rolled_back = True

    async def refresh(self, obj: object) -> None:
        return None


class _FakeResult:
    def __init__(self, documents: list[Document]) -> None:
        self._documents = documents

    def scalars(self) -> "_FakeResult":
        return self

    def all(self) -> list[Document]:
        return list(self._documents)


class FakeListSession:
    """Session fake returning preset documents and capturing statements."""

    def __init__(self, documents: list[Document]) -> None:
        self._documents = documents
        self.statement: object = None

    async def execute(self, statement: object) -> _FakeResult:
        self.statement = statement
        return _FakeResult(self._documents)


def _make_pdf_bytes(text: str = "Hello PDF world") -> bytes:
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)

    font = DictionaryObject()
    font.update(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    fonts = DictionaryObject()
    fonts[NameObject("/F1")] = writer._add_object(font)  # noqa: SLF001
    resources = DictionaryObject()
    resources.update({NameObject("/Font"): fonts})

    content = DecodedStreamObject()
    content.set_data(f"BT /F1 24 Tf 72 720 Td ({text}) Tj ET".encode())

    page[NameObject("/Resources")] = resources
    page[NameObject("/Contents")] = writer._add_object(content)  # noqa: SLF001

    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _document(
    *,
    org_id: UUID,
    uploaded_by: UUID | None,
    visibility: str,
    allowed_roles: list[str] | None = None,
) -> Document:
    return Document(
        id=uuid4(),
        org_id=org_id,
        uploaded_by=uploaded_by,
        title="Doc",
        source_type="txt",
        visibility=visibility,
        allowed_roles=allowed_roles,
        status="ready",
        created_at=datetime.now(UTC),
    )


# --- Parsers ---------------------------------------------------------------


def test_parse_pdf_preserves_page_metadata() -> None:
    parsed = parse_document("doc.pdf", _make_pdf_bytes())

    assert parsed.source_type == "pdf"
    assert len(parsed.blocks) == 1
    assert parsed.blocks[0].page == 1
    assert "Hello PDF world" in parsed.blocks[0].text


def test_parse_txt_preserves_section_metadata() -> None:
    data = b"# Company Guide\n\nFirst paragraph.\n\n## Access\n\nSecond paragraph."
    parsed = parse_document("notes.txt", data)

    assert parsed.source_type == "txt"
    assert [block.section for block in parsed.blocks] == [
        "Company Guide",
        "Access",
    ]
    assert "First paragraph." in parsed.blocks[0].text


def test_parse_csv_preserves_row_metadata() -> None:
    data = b"name,role\nAda,admin\nGrace,member\n"
    parsed = parse_document("people.csv", data)

    assert parsed.source_type == "csv"
    assert [block.row for block in parsed.blocks] == [2, 3]
    assert "name: Ada" in parsed.blocks[0].text
    assert "role: member" in parsed.blocks[1].text


def test_parse_docx_extracts_headings_and_paragraphs() -> None:
    import docx

    document = docx.Document()
    document.add_heading("Onboarding", level=1)
    document.add_paragraph("Welcome to the company.")
    buffer = io.BytesIO()
    document.save(buffer)

    parsed = parse_document("welcome.docx", buffer.getvalue())

    assert parsed.source_type == "docx"
    assert parsed.blocks[0].section == "Onboarding"
    assert "Welcome to the company." in parsed.blocks[0].text


def test_parse_unsupported_type_raises() -> None:
    with pytest.raises(UnsupportedDocumentTypeError):
        parse_document("malware.exe", b"MZ")


# --- Chunker ---------------------------------------------------------------


def test_chunker_overlap_between_consecutive_chunks() -> None:
    words = " ".join(f"w{i}" for i in range(300))
    parsed = parse_document("long.txt", words.encode())

    chunks = chunk_parsed_document(
        parsed, chunk_size_tokens=100, chunk_overlap_tokens=20
    )

    assert len(chunks) > 1
    assert all(chunk.token_count <= 100 for chunk in chunks)
    assert [c.metadata["chunk_index"] for c in chunks] == list(range(len(chunks)))
    first_words = chunks[0].content.split()
    second_words = chunks[1].content.split()
    assert second_words[:20] == first_words[-20:]


def test_chunker_metadata_for_markdown_sections() -> None:
    parsed = parse_document("guide.md", b"# Guide\n\nShort paragraph.")
    chunks = chunk_parsed_document(
        parsed, chunk_size_tokens=400, chunk_overlap_tokens=60
    )

    assert len(chunks) == 1
    assert chunks[0].metadata["section"] == "Guide"
    assert chunks[0].metadata["chunk_index"] == 0


# --- Ingestion service -----------------------------------------------------


def test_ingest_txt_persists_document_chunks_and_audit() -> None:
    session = FakeSession()
    service = IngestionService(session, FakeEmbeddingProvider())
    data = b"# Guide\n\nHello tenant world.\n\nSecond paragraph here."

    result = asyncio.run(
        service.ingest_file(
            org_id=ORG_A,
            uploaded_by=USER_1,
            filename="guide.txt",
            data=data,
            title="Guide",
            visibility="restricted",
            allowed_roles=["finance"],
        )
    )

    document = result.document
    assert session.committed
    assert not session.rolled_back
    assert result.chunk_count >= 1
    assert document.org_id == ORG_A
    assert document.uploaded_by == USER_1
    assert document.visibility == "restricted"
    assert document.allowed_roles == ["finance"]
    assert document.status == "ready"
    assert document.source_type == "txt"

    chunks = [obj for obj in session.added if isinstance(obj, DocumentChunk)]
    assert len(chunks) == result.chunk_count
    assert all(chunk.org_id == ORG_A for chunk in chunks)
    assert all(chunk.document_id == document.id for chunk in chunks)
    assert all(len(chunk.embedding or []) == 384 for chunk in chunks)
    assert chunks[0].metadata_json["section"] == "Guide"

    audits = [obj for obj in session.added if isinstance(obj, AuditLog)]
    assert len(audits) == 1
    assert audits[0].action == "document.ingested"
    assert audits[0].org_id == ORG_A
    assert audits[0].user_id == USER_1
    assert audits[0].resource_id == document.id


def test_ingest_unsupported_type_leaves_no_writes() -> None:
    session = FakeSession()
    service = IngestionService(session, FakeEmbeddingProvider())

    with pytest.raises(UnsupportedDocumentTypeError):
        asyncio.run(
            service.ingest_file(
                org_id=ORG_A,
                uploaded_by=USER_1,
                filename="bad.exe",
                data=b"MZ",
                title="Bad",
                visibility="private",
                allowed_roles=None,
            )
        )

    assert session.added == []
    assert not session.committed


def test_ingest_empty_text_raises() -> None:
    session = FakeSession()
    service = IngestionService(session, FakeEmbeddingProvider())

    with pytest.raises(EmptyDocumentError):
        asyncio.run(
            service.ingest_file(
                org_id=ORG_A,
                uploaded_by=USER_1,
                filename="empty.txt",
                data=b"   \n\n  ",
                title="Empty",
                visibility="private",
                allowed_roles=None,
            )
        )

    assert session.added == []


# --- Visibility: tenant isolation and roles --------------------------------


def test_visibility_tenant_isolation() -> None:
    other_tenant_doc = _document(org_id=ORG_B, uploaded_by=USER_2, visibility="org")

    assert not is_document_visible(
        other_tenant_doc, org_id=ORG_A, user_id=USER_1, roles=("admin",)
    )


def test_visibility_role_rules() -> None:
    restricted = _document(
        org_id=ORG_A,
        uploaded_by=USER_2,
        visibility="restricted",
        allowed_roles=["finance"],
    )
    private_other = _document(org_id=ORG_A, uploaded_by=USER_2, visibility="private")
    org_doc = _document(org_id=ORG_A, uploaded_by=USER_2, visibility="org")

    # Allowed role can see the restricted document.
    assert is_document_visible(
        restricted, org_id=ORG_A, user_id=USER_1, roles=("finance",)
    )
    # Unrelated role cannot.
    assert not is_document_visible(
        restricted, org_id=ORG_A, user_id=USER_1, roles=("member",)
    )
    # Uploader can see their own restricted document.
    assert is_document_visible(
        restricted, org_id=ORG_A, user_id=USER_2, roles=("member",)
    )
    # Org-visible documents are visible to members.
    assert is_document_visible(org_doc, org_id=ORG_A, user_id=USER_1, roles=("member",))
    # Another user's private document is hidden, but admins see all in-org.
    assert not is_document_visible(
        private_other, org_id=ORG_A, user_id=USER_1, roles=("member",)
    )
    assert is_document_visible(
        private_other, org_id=ORG_A, user_id=USER_1, roles=("admin",)
    )


def test_visible_documents_query_filters_by_tenant() -> None:
    statement = build_visible_documents_query(
        org_id=ORG_A, user_id=USER_1, roles=("finance",)
    )
    compiled = str(
        statement.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )

    assert str(ORG_A) in compiled
    assert "documents.org_id" in compiled
    assert "visibility" in compiled


# --- HTTP endpoints --------------------------------------------------------


def _client_with_overrides(
    session: object,
    identity: Identity,
    embedding_provider: BaseEmbeddingProvider | None = None,
) -> TestClient:
    app = create_app()

    async def fake_get_session() -> AsyncGenerator[object, None]:
        yield session

    app.dependency_overrides[get_session] = fake_get_session
    app.dependency_overrides[get_current_identity] = lambda: identity
    if embedding_provider is not None:
        app.dependency_overrides[get_embedding_provider] = lambda: embedding_provider
    return TestClient(app)


def test_ingest_endpoint_persists_under_caller_tenant() -> None:
    session = FakeSession()
    identity = Identity(subject="u1", org_id=ORG_A, user_id=USER_1, roles=("member",))
    client = _client_with_overrides(
        session, identity, embedding_provider=FakeEmbeddingProvider()
    )

    response = client.post(
        "/api/v1/documents/ingest",
        files={"file": ("notes.txt", b"# Notes\n\nHello tenant.", "text/plain")},
        data={
            "title": "Notes",
            "visibility": "restricted",
            "allowed_roles": "finance",
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["title"] == "Notes"
    assert payload["status"] == "ready"
    assert payload["chunk_count"] >= 1

    documents = [obj for obj in session.added if isinstance(obj, Document)]
    assert len(documents) == 1
    assert documents[0].org_id == ORG_A
    assert documents[0].uploaded_by == USER_1
    assert documents[0].allowed_roles == ["finance"]


def test_ingest_endpoint_unsupported_type_returns_415() -> None:
    session = FakeSession()
    identity = Identity(subject="u1", org_id=ORG_A, user_id=USER_1, roles=("member",))
    client = _client_with_overrides(
        session, identity, embedding_provider=FakeEmbeddingProvider()
    )

    response = client.post(
        "/api/v1/documents/ingest",
        files={"file": ("bad.exe", b"MZ", "application/octet-stream")},
        data={"title": "Bad"},
    )

    assert response.status_code == 415
    assert session.added == []


def test_list_endpoint_returns_visible_documents() -> None:
    document = _document(org_id=ORG_A, uploaded_by=USER_1, visibility="org")
    session = FakeListSession([document])
    identity = Identity(subject="u2", org_id=ORG_A, user_id=USER_2, roles=("member",))
    client = _client_with_overrides(session, identity)

    response = client.get("/api/v1/documents")

    assert response.status_code == 200
    assert [item["title"] for item in response.json()] == ["Doc"]
    assert session.statement is not None
