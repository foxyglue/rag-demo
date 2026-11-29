# rag-demo

A scalable, document-grounded conversational RAG portfolio PoC. Users upload and manage private documents, ask follow-up questions, receive streaming grounded answers and inspect citations. The architecture is designed to increase capacity through configuration and paid managed tiers, not a promise of proven scale or zero cost.

## Stack
React + TypeScript + Vite + TanStack Router/Query + Tailwind/shadcn; FastAPI; separate Docling CPU worker; Google Cloud Storage, Firestore, Firebase Auth, Cloud Tasks; Qdrant Cloud with dense Gemini embeddings and FastEmbed BM25; OpenRouter for generation, rewriting, summarization and dedicated reranking; optional Gemini generation fallback; Docker Compose and Cloud Run.

## Getting started
Phase 1 adds a **local, mock-only scaffold**. Only health checks exist: no authentication, uploads, ingestion, retrieval, or chat yet. The stack above describes the final design, not features already implemented. No cloud resources, AI calls, or benchmarks are part of initialization. Read AGENTS.md first.

Prerequisites: Git, Docker Desktop with its Linux engine and Compose v2; for native development, Python 3.12, uv 0.13, Node.js 24 and working npm. Run commands from the project root in PowerShell. The first build downloads public images and packages and uses local disk/RAM.

```powershell
docker compose config --quiet
docker compose up --build --detach --wait --wait-timeout 120
Invoke-RestMethod http://localhost:8000/healthz
Invoke-RestMethod http://localhost:5173/healthz
docker compose exec -T worker python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8001/healthz').read().decode())"
docker compose ps
```

Open [the frontend](http://localhost:5173). API health and the frontend proxy return `status=ok`, `service=api`, `mode=mock`; the internal worker returns `service=worker`. The worker has no published host port. API/frontend ports bind to loopback only. `--wait` checks container health after the build; initial downloads can take several minutes.

```powershell
docker compose logs --tail 30
docker compose down
```

`down` stops/removes these local containers and their network; downloaded images remain. No cloud teardown is necessary. Do not publish these scaffold services.

## Layout and native development

| Path | Purpose |
|---|---|
| `backend/main.py` | FastAPI API factory and `/healthz` |
| `worker/main.py` | Independently runnable worker health scaffold; Docling comes in Phase 3 |
| `shared/config.py` | Small shared configuration boundary; no persistent in-memory state |
| `frontend/` | React/TypeScript, Vite, TanStack Router/Query, Tailwind; health page only |
| `pyproject.toml`, `uv.lock` | Shared Python dependencies and exact resolution; dev tools excluded from images |
| `frontend/package-lock.json` | Exact frontend dependency resolution; installed with `npm ci` |
| `compose.yaml`, service Dockerfiles | Three independently built local images; Nginx serves the static frontend |
| `tests/` | Deterministic health and configuration guard tests |

No `.env` or credentials are required for the Phase 1 scaffold. Native processes read an optional root `.env`; environment variables take precedence. The running API/worker consume only APP_ENV, AI_PROVIDER_MODE, ALLOW_PAID_MODELS, LLM_FALLBACK_ENABLED, and QUEUE_PROVIDER. Real providers, non-local environments/queues, paid models, and fallback are rejected at startup. Compose explicitly supplies safe values and does not pass the root environment file or credentials into containers. Phase 2 setup and bounded host-only smoke checks are complete; see [verified results and limitations](docs/PHASE_2_VERIFICATION.md). This does not connect the scaffold to real AI or implement product features.

Phase 2 project split: `GCP_PROJECT_ID` remains `rag-demo-516105` for infrastructure/ADC. The local Gemini key comes from separate unbilled project `gen-lang-client-0365403852`; no extra project-ID setting is needed to authenticate Gemini. Key/project association and dashboard quotas are recorded in the setup guide. This does not enable inference in the mock scaffold.

To create an optional local file without replacing an existing one:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
uv sync --locked
uv run --locked uvicorn backend.main:create_app --factory --host 127.0.0.1 --port 8000
```

In another root terminal, the optional worker health process is `uv run --locked uvicorn worker.main:create_app --factory --host 127.0.0.1 --port 8001`. In a third terminal:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Vite proxies `/healthz` to local API port 8000; container Nginx proxies it to the Compose API. Neither path needs CORS. Stop Compose before starting native processes on the same ports. Firebase integration, shadcn components, local queue behavior, and external adapters are deferred to their roadmap phases.

On the inspected Windows host, Python on PATH was an MSYS build incompatible with uv, but uv found a normal Python 3.12 installation. If needed, supply its path with `uv sync --locked --python 'path/to/python.exe'`. The npm PowerShell shim on PATH was broken; its installed CLI works directly:

```powershell
# After selecting Node.js 24 in your terminal, use this session-only workaround.
function npm { & node 'C:\Program Files\nodejs\node_modules\npm\bin\npm-cli.js' @args }
```

No global Node/npm/Python configuration was changed. Docker was initially stopped and was started for the local checks.

## Checks

From the root:

```powershell
uv sync --locked --group setup
uv run --locked --group setup pytest
uv run --locked --group setup ruff check backend worker shared scripts tests
uv run --locked --group setup ruff format --check backend worker shared scripts tests
uv run --locked --group setup mypy
```

From `frontend/`:

```powershell
npm ci
npm run lint
npm run typecheck
npm test
npm run build
npm audit
```

The component tests use mocked fetch responses, not AI services. Python tests also use mock HTTP transports; installing the setup group does not trigger inference. FastEmbed is a setup-only dependency, excluded from API/worker runtime images. Repeatable read-only checks use `uv run --locked --group setup python -m scripts.phase2_checks`; opt-in live checks and their limits are in the verification report. These checks do not establish RAG quality or isolation for future product routes. Phase review results and remaining deployment gates are recorded in [ROADMAP](docs/ROADMAP.md).

## Documentation
- [Phase 3 initial prompt](docs/PHASE_3_PROMPT.md) — copy when ready to authorize ingestion/lifecycle implementation
- [Phase 2 setup](docs/PHASE_2_SETUP.md) — guided setup and acceptance checklist
- [Phase 2 verification](docs/PHASE_2_VERIFICATION.md) — actual infrastructure/provider checks, cleanup, commands and limitations
- [GCP resource plan](docs/GCP_RESOURCE_PLAN.md) — user-created dev resources, costs, retention and teardown
- [PRD](docs/PRD.md) — scope, requirements, acceptance
- [Architecture](docs/ARCHITECTURE.md) — components and flows
- [Data model](docs/DATA_MODEL.md) — persistence and versioning
- [RAG pipeline](docs/RAG_PIPELINE.md) — ingestion, retrieval, generation
- [Memory](docs/MEMORY_MANAGEMENT.md) — context compaction
- [API contract](docs/API_CONTRACT.md) — REST and SSE
- [Security](docs/SECURITY.md) — isolation and quotas
- [Deployment](docs/DEPLOYMENT.md) — local/cloud setup and cost controls
- [Evaluation](docs/EVALUATION.md) — benchmark and scaling methodology
- [Roadmap](docs/ROADMAP.md) — phased delivery
- [Decisions](docs/DECISIONS.md) — trade-offs and verification gates

## Repository hygiene

Commit source, deterministic tests/curated synthetic fixtures, lockfiles, Docker/config files and documentation. Keep real credentials in ignored local `.env`/credential files. Put model downloads and temporary test output under `.cache/`; local documents, parsed artifacts and emulator exports belong in root `uploads/`, `private-documents/`, `data/`, `artifacts/` or `emulator-data/`, which are ignored. Firebase source configuration/rules and `.env.example` remain eligible for Git. Avoid blanket ignores for JSON, PDF/DOCX/PPTX or lockfiles: Phase 3 needs reviewable schemas and safe fixtures. `.gitignore` does not protect already tracked files; inspect the staged diff and scan for secrets before publishing.
