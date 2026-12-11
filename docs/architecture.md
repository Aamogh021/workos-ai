# Architecture (Phase 0)

WorkOS AI is a monorepo with three independently maintainable deployables
and a modular-monolith backend. Phase 0 establishes structure and seams
only; the behaviours below marked "later" are intentionally not implemented.

## Components

| Component | Path | Responsibility |
|---|---|---|
| Web dashboard | `apps/web` | React + TypeScript SPA (Vite). Tailwind CSS v4 + shadcn/ui prerequisites (`components.json`, `src/lib/utils.ts`, one example `ui/button`). Placeholder page only in Phase 0. |
| Chrome extension | `apps/extension` | WXT-generated Manifest V3 extension. Entry points: background service worker and popup, both placeholders in Phase 0. No permissions or host permissions are requested yet. |
| API backend | `services/api` | FastAPI application. `app/main.py` wires settings + routers; `app/core/config.py` loads env-based settings; `app/core/identity.py` is the authentication seam (stub, performs no authentication); `app/api/v1/health.py` is the only route. |
| Local infrastructure | `infra/docker` | PostgreSQL 16 + pgvector via Docker Compose, named persistent volume, health check, env-var configuration. The `vector` extension is enabled on first volume initialisation. |

## Approved decisions

- **Baselines:** Node.js 22 LTS (`.nvmrc`), Python 3.12 (`services/api/.python-version`, `requires-python >=3.12,<3.13`).
- **Package managers:** pnpm workspaces for TypeScript (`apps/*`), uv for Python (`services/api/pyproject.toml`). Python is deliberately outside pnpm.
- **LLM (later):** Google Gemini behind a providers abstraction in the backend. No SDK or calls in Phase 0.
- **Embeddings (later):** BGE-small-en-v1.5, 384 dimensions, independent of the LLM provider. The pgvector schema in a later phase will use `vector(384)`. No embedding code in Phase 0.
- **Authentication (later):** the `Identity` dependency abstraction exists now (`services/api/app/core/identity.py`, `CurrentIdentity` alias). It returns a fixed local identity and verifies nothing. No auth provider or library is installed.
- **Secrets:** environment variables only (`.env.example` holds placeholders; `.env` is git-ignored).

## Deliberately not created yet

- `packages/shared` — no justified duplication exists between apps yet.
- Database layer (SQLAlchemy/Alembic), Redis/queues, object storage — no
  demonstrated need in Phase 0; PostgreSQL is provisioned for later phases.
- RAG, agents/LangGraph, document processing, chat, and any external
  integration — future phases, built on the seams above.

## Tooling

- Web: ESLint (flat config) + `tsc --noEmit`
- Extension: `tsc --noEmit` via WXT-generated tsconfig
- API: Ruff (lint + format check), mypy (strict), pytest
- CI (`.github/workflows/ci.yml`): separate web, extension, API, and
  Docker-Compose-config jobs on Node 22 / Python 3.12. No deployment.
