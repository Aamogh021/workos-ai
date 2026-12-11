"""Seed the realistic Acme Corp demo dataset into Company Brain.

Ensures the dev organization/user rows exist (via `app.db.seed`), then
ingests every document in `datasets/acme-corp/` through the real
`IngestionService` + `FastEmbedProvider` pipeline. Documents whose
title already exists for the org are skipped, so reruns are idempotent:

    uv run python -m app.db.seed_demo
"""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.seed import seed_dev_principal
from app.db.session import async_session_maker
from app.models.document import Document
from app.rag.embeddings import FastEmbedProvider
from app.rag.ingestion import IngestionService

DATASET_DIR = Path(__file__).resolve().parents[4] / "datasets" / "acme-corp"


@dataclass(frozen=True, slots=True)
class DemoDocument:
    """One dataset file and its ingestion metadata."""

    filename: str
    title: str
    visibility: str
    allowed_roles: tuple[str, ...] | None = None


DEMO_DOCUMENTS: tuple[DemoDocument, ...] = (
    DemoDocument(
        filename="engineering_architecture.md",
        title="Engineering Architecture & Incident Runbook",
        visibility="org",
    ),
    DemoDocument(
        filename="q4_financial_report.csv",
        title="Q4 Financial Report — Departmental Spend & Variance",
        visibility="restricted",
        allowed_roles=("finance", "executive"),
    ),
    DemoDocument(
        filename="hr_policy_handbook.md",
        title="HR Policy Handbook",
        visibility="restricted",
        allowed_roles=("hr", "executive"),
    ),
    DemoDocument(
        filename="executive_q4_okrs.txt",
        title="Executive Q4 OKRs & Company KPIs",
        visibility="org",
    ),
)


async def seed_demo_documents(
    session: AsyncSession,
    embedding_provider: FastEmbedProvider,
) -> tuple[int, int]:
    """Ingest any missing demo documents. Returns (ingested, skipped)."""
    identity = await seed_dev_principal(session)
    if identity.org_id is None or identity.user_id is None:
        raise RuntimeError("Dev identity must define org_id and user_id to seed.")

    settings = get_settings()
    existing_result = await session.execute(
        select(Document.title).where(Document.org_id == identity.org_id)
    )
    existing_titles = set(existing_result.scalars().all())

    service = IngestionService(
        session,
        embedding_provider,
        chunk_size_tokens=settings.chunk_size_tokens,
        chunk_overlap_tokens=settings.chunk_overlap_tokens,
    )

    ingested = 0
    skipped = 0
    for demo in DEMO_DOCUMENTS:
        if demo.title in existing_titles:
            skipped += 1
            continue
        data = (DATASET_DIR / demo.filename).read_bytes()
        await service.ingest_file(
            org_id=identity.org_id,
            uploaded_by=identity.user_id,
            filename=demo.filename,
            data=data,
            title=demo.title,
            visibility=demo.visibility,
            allowed_roles=list(demo.allowed_roles) if demo.allowed_roles else None,
        )
        ingested += 1

    return ingested, skipped


async def main() -> None:
    """Seed the demo dataset using the application session factory."""
    settings = get_settings()
    provider = FastEmbedProvider(
        model_name=settings.embedding_model,
        dimension=settings.embedding_dimension,
    )
    async with async_session_maker() as session:
        ingested, skipped = await seed_demo_documents(session, provider)
    print(
        f"Seeded demo dataset: {ingested} document(s) ingested, "
        f"{skipped} already present (skipped)."
    )


if __name__ == "__main__":
    asyncio.run(main())
