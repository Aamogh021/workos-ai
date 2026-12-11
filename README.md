# WorkOS AI

AI-powered **enterprise productivity assistant**: a React dashboard and a
Chrome extension backed by a FastAPI + LangGraph multi-agent system with a
permission-aware Company Brain (hybrid RAG over PostgreSQL/pgvector), an
LLM provider abstraction (Google Gemini), local BGE embeddings, JWT/RBAC
security, and a tenant-scoped audit trail.

## Architecture

```mermaid
flowchart LR
    Web["React Dashboard<br/>(apps/web)"] --> API
    Ext["Chrome Extension MV3<br/>(apps/extension)"] --> API
    API["FastAPI Backend<br/>(services/api)"] --> Orch["LangGraph Orchestrator<br/>guardrails → router → specialists"]
    Orch --> QA["Grounded Q&A"]
    QA --> Ret["Hybrid Retriever<br/>dense + lexical + RRF"]
    Ret --> DB[("PostgreSQL + pgvector<br/>documents · chunks · audit")]
    API --> DB
    Orch --> Gemini["Gemini (google-genai)"]
    API --> FastEmbed["FastEmbed<br/>BGE-small-en-v1.5 (local ONNX)"]
    FastEmbed --> DB
```

## Repository Structure

```text
workos-ai/
├── apps/
│   ├── web/                  # React + TS dashboard (Vite, Tailwind, shadcn/ui)
│   └── extension/            # Chrome Extension MV3 (WXT + React)
├── services/api/             # FastAPI backend
│   ├── app/
│   │   ├── agents/           # LangGraph graph, router, guardrails, specialists
│   │   ├── llm/              # Provider abstraction + Gemini adapter
│   │   ├── rag/              # Parsers, chunker, embeddings, ingestion, retrieval, QA
│   │   ├── api/v1/           # health, auth, documents, rag, agents, audit routes
│   │   ├── core/             # Settings (CORS/JWT/LLM/embeddings), identity/RBAC
│   │   ├── db/               # Async SQLAlchemy session, seed + demo seed CLIs
│   │   └── models/           # Tenant-scoped SQLAlchemy models
│   ├── alembic/              # Async migrations (pgvector, HNSW index)
│   └── evals/                # Offline benchmark suite (see below)
├── datasets/acme-corp/       # Realistic demo corpus (4 documents, all visibility tiers)
├── infra/docker/             # Dev DB compose + production compose (db/api/web)
├── docs/
│   ├── architecture.md       # Design decisions, flows, security model
│   └── evaluation_report.md  # Latest generated evaluation metrics
└── .env.example              # Placeholder env vars (copy to .env)
```

## Quickstart

### Prerequisites

- Node.js 22 LTS (`.nvmrc`) + pnpm 10
- Python 3.12 (`.python-version`, managed by uv) + [uv](https://docs.astral.sh/uv/)
- Docker with Compose
- Optional: a Google Gemini API key (`GEMINI_API_KEY`) for live LLM
  answers — retrieval, ingestion, and tests work without it. First demo
  seed downloads the BGE embedding model (~100 MB, cached afterwards).

### Local development

```sh
# 1. Environment (placeholders only — .env is git-ignored)
cp .env.example .env        # set GEMINI_API_KEY if you want live LLM answers

# 2. Install dependencies
pnpm install
uv sync --directory services/api

# 3. Database + migrations + demo data
pnpm db:up                                       # PostgreSQL + pgvector
uv run --directory services/api alembic upgrade head
uv run --directory services/api python -m app.db.seed_demo   # idempotent

# 4. Run the apps (separate terminals)
pnpm dev:api            # http://127.0.0.1:8000  (try /api/v1/health)
pnpm dev:web            # http://127.0.0.1:5173
pnpm dev:extension      # WXT dev build
```

**Chrome extension (unpacked load):**

```sh
pnpm --filter @workos/extension build
```

Then open `chrome://extensions`, enable **Developer mode**, choose
**Load unpacked**, and select `apps/extension/.output/chrome-mv3`.

### Production packaging (Docker)

```sh
docker compose -f infra/docker/docker-compose.prod.yml up --build
docker compose -f infra/docker/docker-compose.prod.yml exec api alembic upgrade head
docker compose -f infra/docker/docker-compose.prod.yml exec api python -m app.db.seed_demo
# Web: http://localhost:8080   API: http://localhost:8000/api/v1/health
```

The API image is Python 3.12-slim + uv (locked, `--no-dev`); the web image
is a Node 22 pnpm-workspace build served by Nginx (SPA fallback). Override
`JWT_SECRET_KEY`, database credentials, and `GEMINI_API_KEY` via a
git-ignored `.env` — never commit secrets.

## Demo Role Switcher

Both the web dashboard and the extension include a demo role switcher
(`admin`, `engineering`, `finance`, `hr`, `member`). Switching calls the
development-only `POST /auth/dev-token` endpoint, stores the issued JWT,
and re-scopes every permission-filtered view (try Governance & Audit as
`member` to see the 403 empty state).

## Evaluation Summary

`services/api/evals/` contains a reproducible offline benchmark (16 cases
over the 37-chunk demo corpus). Latest generated results
([`docs/evaluation_report.md`](docs/evaluation_report.md)):

- Retrieval Recall@3 / MRR@3: **1.000** (dense-only and hybrid RRF)
- RBAC unauthorized leak rate: **0.0%**
- Prompt-injection block rate, specialist denial accuracy, HITL trigger
  accuracy: **100%** on the curated cases

These are small, curated offline numbers — dense retrieval uses a
deterministic hashing embedder and routing a keyword stub (see the
report's methodology); production ranking runs BGE + pgvector HNSW +
Postgres full-text with RRF. Reproduce with:

```sh
uv run --directory services/api python -m evals.run_eval
```

## Security Highlights

- **JWT bearer auth** (HS256) with a deterministic dev fallback that only
  applies when no `Authorization` header is sent *and*
  `ALLOW_DEV_FALLBACK_IDENTITY=true`; invalid/expired tokens always 401.
- **RBAC in SQL before ranking** — tenant (`org_id`) and document
  visibility are enforced in the retrieval queries themselves, so
  unauthorized content can never influence results. Specialist agents
  additionally enforce role requirements (finance/HR) in the graph.
- **Guardrails:** prompt-injection screening before any LLM call,
  untrusted-context handling for retrieved text, and human-approval
  flags on sensitive employment decisions.
- **Tenant-scoped audit log** (admin/executive only) recording ingestion,
  Q&A, and every agent chat route/denial.
- **Least-privilege extension:** `activeTab`/`scripting`/`storage`/
  `contextMenus`, host permissions only for the local API; backend CORS
  allows the web origins plus any `chrome-extension://` origin by regex.
- Secrets via environment only (`.env` git-ignored); no test/demo secret
  is valid for production without override.

## Workspace Commands

| Command | Description |
|---|---|
| `pnpm dev:web` / `dev:extension` / `dev:api` | Run each app |
| `pnpm build` | Build web + extension |
| `pnpm lint` / `pnpm typecheck` / `pnpm test` | Lint, types, backend tests |
| `pnpm db:up` / `db:down` | Local PostgreSQL + pgvector |
| `uv run --directory services/api python -m app.db.seed_demo` | Seed demo dataset (idempotent) |
| `uv run --directory services/api python -m evals.run_eval` | Run evaluation, refresh report |
| `docker compose -f infra/docker/docker-compose.prod.yml up --build` | Production packaging |

See [`docs/architecture.md`](docs/architecture.md) for design decisions,
data flow, and the security model.
