# WorkOS AI

AI-powered enterprise productivity assistant: React dashboard, Chrome
extension, FastAPI backend, RAG knowledge engine, and specialised AI agents.

**Status: Phase 0 scaffolding only.** Repository structure, tooling, and
placeholder entry points exist; no product functionality (chat, LLM calls,
RAG, agents, or real authentication) is implemented yet.

## Repository structure

```text
workos-ai/
├── apps/
│   ├── web/                 # React + TypeScript dashboard (Vite, Tailwind CSS, shadcn/ui)
│   └── extension/           # Chrome Extension, Manifest V3 (WXT)
├── services/
│   └── api/                 # Python + FastAPI backend (modular monolith skeleton)
├── infra/
│   └── docker/              # Local PostgreSQL + pgvector (Docker Compose)
├── docs/
│   └── architecture.md      # Architecture decisions and boundaries
├── .github/workflows/ci.yml # Lint / typecheck / test / build checks
├── package.json             # Root workspace orchestration scripts (pnpm)
├── pnpm-workspace.yaml
└── .env.example             # Placeholder environment variables (copy to `.env`)
```

`packages/shared` is intentionally not created yet: it will be added only
when real code duplication between apps justifies a shared package.

## Prerequisites

- **Node.js 22 LTS** (see `.nvmrc`; `nvm use` if you use nvm)
- **pnpm** 10.x (`packageManager` is pinned in the root `package.json`)
- **Python 3.12** (see `services/api/.python-version`; managed by uv)
- **uv** — Python environment/dependency tooling
- **Docker** with Compose — for the local PostgreSQL + pgvector service

## Local development

```sh
# 1. Environment (placeholder values only; `.env` is git-ignored)
cp .env.example .env

# 2. Install JavaScript and Python dependencies
pnpm install
uv sync --directory services/api

# 3. Start local infrastructure (PostgreSQL + pgvector)
pnpm db:up            # or: docker compose -f infra/docker/docker-compose.yml up -d

# 4. Run the apps (separate terminals)
pnpm dev:web          # http://127.0.0.1:5173
pnpm dev:extension    # WXT dev build; load `.output` as an unpacked extension
pnpm dev:api          # http://127.0.0.1:8000 — try GET /api/v1/health
```

## Workspace commands

| Command | Description |
|---|---|
| `pnpm build` | Build web app and extension |
| `pnpm lint` | ESLint (web) + Ruff (API) |
| `pnpm format:check` | Ruff format check (API) |
| `pnpm typecheck` | TypeScript (web, extension) + mypy (API) |
| `pnpm test` | Backend tests (pytest) |
| `pnpm db:up` / `pnpm db:down` | Start/stop local PostgreSQL + pgvector |

## Approved technical decisions

- React + TypeScript; Tailwind CSS + shadcn/ui
- WXT for the Chrome Extension (Manifest V3)
- Python + FastAPI; PostgreSQL with pgvector via Docker
- Gemini as the initial LLM provider later, behind a providers abstraction
- BGE-small-en-v1.5 embeddings later (384 dimensions)
- Authentication interfaces designed now; no auth provider installed yet
- Secrets via environment variables only — never commit secrets

See [`docs/architecture.md`](docs/architecture.md) for boundaries and rationale.
