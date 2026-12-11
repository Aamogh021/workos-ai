# WorkOS AI — Architecture

WorkOS AI is a pnpm-workspace monorepo with three deployables (web SPA,
Chrome extension, FastAPI backend) and a **modular-monolith backend**:
agents, RAG, LLM providers, auth, and persistence live in one FastAPI
service with strict internal boundaries, and can be extracted later
along those seams.

## Components

| Component | Path | Responsibility |
|---|---|---|
| Web dashboard | `apps/web` | React + TypeScript + Vite SPA (Tailwind v4 + shadcn/ui, Stitch design tokens). Three live views: AI Workspace (agent chat), Company Brain (ingest/list/hybrid search), Governance & Audit. Role switcher mints dev JWTs. |
| Chrome extension | `apps/extension` | WXT MV3 + React popup (400px, Stitch palette). Page-context capture (`activeTab` + `scripting`), Save-to-Company-Brain, quick agent composer, context-menu shortcut from the background worker. Least-privilege permissions; API host permissions only. |
| API backend | `services/api/app` | FastAPI app (`main.py` wires CORS + routers). Subpackages: `agents` (LangGraph), `rag` (ingestion/retrieval/QA), `llm` (provider abstraction + Gemini), `core` (settings, identity/RBAC), `db` (async session, seeds), `models` (tenant-scoped ORM). |
| Database | Docker `db` | PostgreSQL 16 + pgvector. Alembic owns the schema; `vector(384)` + HNSW cosine index; tenant id denormalized onto chunks for single-step filtered search. |
| Demo dataset | `datasets/acme-corp/` | Four RBAC-tiered enterprise documents ingested idempotently by `app.db.seed_demo`. |

## Request Flows

### Agent chat (`POST /api/v1/agents/chat`)

```text
guardrail_check ──injection──▶ finalize (refusal)
      │ passed
route_intent (fast LLM) ──unauthorized──▶ finalize (denial)
      │ authorized
specialist node ─▶ finalize_response
```

- **Guardrails first:** prompt-injection screening + sanitization run
  before any LLM call.
- **Routing:** `IntentRouter` classifies with the fast model into
  `knowledge | engineering | finance | hr_executive`; central
  authorization then denies restricted agents by role.
- **Specialists:** knowledge delegates to grounded QA over Company
  Brain; engineering answers via LLM; finance/HR retrieve authorized
  context first and generate from it. HR employment topics
  (hiring/termination/compensation/policy mutation) set
  `requires_approval=True` for human-in-the-loop handling.
- Every completed chat (including denials/blocks) is audit-logged.

### Company Brain ingestion (`POST /api/v1/documents/ingest`)

Multipart upload → parser (PDF/DOCX/TXT/MD/CSV with page/section/row
metadata) → block-aware chunker (400 tokens/60 overlap) → local
BGE-small embeddings (384-dim, L2-normalized, offloaded via
`asyncio.to_thread`) → single Postgres transaction writing `Document`,
`DocumentChunk`s, and an `AuditLog` row.

### Hybrid retrieval & grounded QA

Visibility is enforced **in SQL before ranking**: both the dense
(pgvector cosine) and lexical (`plainto_tsquery` + `ts_rank_cd`)
queries join against the caller's visible-documents subquery.
Reciprocal Rank Fusion (k=60) merges the candidate lists. Grounded QA
then answers strictly from retrieved chunks (presented as untrusted
data), validates citation IDs against what was actually retrieved, and
refuses with `grounded=False` when context is insufficient.

## Key Decisions

- **Modular monolith first.** One backend deployable; agents/RAG/LLM
  are packages with clean seams. No queues, caches, or microservices
  until a measured need appears.
- **pgvector, not a dedicated vector DB.** One Postgres holds tenants,
  documents, vectors (HNSW cosine), and audit rows transactionally —
  appropriate at current scale; the retriever abstracts the store.
- **Provider abstractions everywhere it matters.** `BaseLLMProvider`
  (Gemini adapter on `google-genai`, `client.aio`) and
  `BaseEmbeddingProvider` (FastEmbed) keep models swappable; the rest
  of the code depends only on the schemas.
- **LangGraph without a checkpointer (yet).** The graph is compiled
  per orchestrator instance with deterministic conditional edges; state
  is request-scoped. HITL is currently a surfaced flag, not a
  resumable interrupt — persistence is the natural next step.
- **Stateless JWT + gated dev fallback.** Bearer tokens carry
  `sub/org_id/email/roles`; the deterministic dev identity is used
  only with no header *and* `ALLOW_DEV_FALLBACK_IDENTITY=true`.
  `/auth/dev-token` exists only when `APP_ENV=development` and powers
  the demo role switchers in web + extension.
- **Offline-first evaluation.** The eval suite
  (`services/api/evals/`) computes retrieval/guardrail/RBAC/HITL
  metrics deterministically over the demo corpus with the production
  parsers, chunker, and guardrail logic; see
  [`evaluation_report.md`](evaluation_report.md) for methodology and
  its stated limits (hash embedder, BM25-lite lexical analogue,
  keyword routing stub).

## Security Model

- Tenant isolation by `org_id` on every query; document visibility
  (`org` / `restricted`+roles / uploader / admin) enforced in SQL.
- Specialist authorization (finance, HR) checked in the graph;
  audit-log API restricted to admin/executive and org-scoped.
- Prompt-injection screening on user input; retrieved content treated
  as untrusted evidence in all prompts.
- CORS: explicit web origins + `chrome-extension://` regex; extension
  host permissions limited to the local API.
- Secrets exclusively via environment (`.env` git-ignored); production
  compose defaults are placeholders that must be overridden.

## Deployment Packaging

- `services/api/Dockerfile` — Python 3.12-slim, uv locked install
  (`--frozen --no-dev`), `uvicorn app.main:app`.
- `apps/web/Dockerfile` — Node 22 workspace build → Nginx Alpine with
  SPA fallback (build context is the repo root for the pnpm lockfile).
- `infra/docker/docker-compose.prod.yml` — `db` (pgvector, healthcheck)
  → `api` (healthcheck, depends on healthy db) → `web` (depends on
  healthy api). Run `alembic upgrade head` and `app.db.seed_demo`
  inside the api container for a fresh volume.

## Deliberately Not Here (yet)

Real IdP-backed auth (refresh/revocation), graph checkpointing/HITL
resume, streaming responses, object storage for uploads, background
job queues, retrieval reranking, and frontend/extension test suites.
Each has a defined seam above when a phase calls for it.
