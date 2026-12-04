# rag-demo

A scalable, document-grounded conversational RAG portfolio PoC. Users upload and manage private documents, ask follow-up questions, receive streaming grounded answers and inspect citations. The architecture is designed to increase capacity through configuration and paid managed tiers, not a promise of proven scale or zero cost.

## Stack
React + TypeScript + Vite + TanStack Router/Query + Tailwind/shadcn; FastAPI; separate Docling CPU worker; Google Cloud Storage, Firestore, Firebase Auth, Cloud Tasks; Qdrant Cloud with dense Gemini embeddings and FastEmbed BM25; OpenRouter for generation, rewriting, summarization and dedicated reranking; optional Gemini generation fallback; Docker Compose and Cloud Run.

## Getting started
Phase 3 adds authenticated document/job endpoints, CPU Docling ingestion, version switching, delete and recovery. The default runtime uses **mock AI, SQLite metadata/index and private local files**, with no provider inference or cloud delivery. The frontend remains a health page; retrieval/chat/memory and public deployment are later phases. Read AGENTS.md and [Phase 3 implementation/verification](docs/PHASE_3_VERIFICATION.md) first. The first worker build downloads public CPU packages and pinned model weights and uses several GB of local disk.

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
| `worker/main.py`, `worker/run.py` | Worker health plus local dispatcher/reconciler; CLI can run one scan |
| `shared/config.py` | Small shared configuration boundary; no persistent in-memory state |
| `frontend/` | React/TypeScript, Vite, TanStack Router/Query, Tailwind; health page only |
| `pyproject.toml`, `uv.lock` | Shared Python dependencies and exact resolution; dev tools excluded from images |
| `frontend/package-lock.json` | Exact frontend dependency resolution; installed with `npm ci` |
| `compose.yaml`, service Dockerfiles | Three independently built local images; Nginx serves the static frontend |
| `shared/documents.py`, `shared/lifecycle.py` | Document lifecycle and durable metadata transactions |
| `shared/storage.py`, `shared/index.py` | Local adapters and opt-in cloud adapter classes; no cloud activation |
| `worker/parsing.py`, `worker/ingestion.py` | Isolated Docling CPU parsing, fencing, indexing and recovery |
| `tests/` | Mock lifecycle/security/adapter tests and curated synthetic fixtures |

Health checks require no credentials. Document endpoints require a Firebase ID token verified for `FIREBASE_PROJECT_ID`; no mock-token bypass is enabled by configuration. Native processes read optional root `.env`, with environment variables taking precedence. Settings enforce local/mock/no-paid/no-fallback, an ignored `RUNTIME_DIR`, and PRD limits (configurable downward). Compose passes only safe settings and the public Firebase project ID, with metadata/files on a named local volume shared by API/worker. It passes no keys or ADC. Real provider and cloud queue activation remain disabled. Phase 2 setup evidence is in [its verification report](docs/PHASE_2_VERIFICATION.md).

Phase 2 project split: `GCP_PROJECT_ID` remains `rag-demo-516105` for infrastructure/ADC. The local Gemini key comes from separate unbilled project `gen-lang-client-0365403852`; no extra project-ID setting is needed to authenticate Gemini. Key/project association and dashboard quotas are recorded in the setup guide. This does not enable inference in the mock scaffold.

To create an optional local file without replacing an existing one:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
uv sync --locked --all-groups
uv run --no-sync uvicorn backend.main:create_app --factory --host 127.0.0.1 --port 8000
```

For native ingestion, install the worker group with `uv sync --locked --all-groups`, prepare public model weights with `uv run --no-sync python -m scripts.prepare_docling`, and install Tesseract with `eng`/`ind` language data on PATH. Compose bundles these prerequisites and is the preferred OCR path. Then start `uv run --no-sync uvicorn worker.main:create_app --factory --host 127.0.0.1 --port 8001`. A one-shot recovery/dispatch command is `uv run --no-sync python -m worker.run`; `--loop` keeps polling. Run only one local dispatcher. In a third terminal:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Vite/Nginx currently proxy `/healthz` only; use API port 8000 directly for document REST calls. Stop Compose before using the same native ports. UI login/document screens remain Phase 6. Local queue hints are bounded and non-durable; authoritative jobs survive restarts and are rediscovered from SQLite. This single-host local volume is not a Cloud Run persistence strategy.

On the inspected Windows host, Python on PATH was an MSYS build incompatible with uv, but uv found a normal Python 3.12 installation. If needed, supply its path with `uv sync --locked --python 'path/to/python.exe'`. The npm PowerShell shim on PATH was broken; its installed CLI works directly:

```powershell
# After selecting Node.js 24 in your terminal, use this session-only workaround.
function npm { & node 'C:\Program Files\nodejs\node_modules\npm\bin\npm-cli.js' @args }
```

No global Node/npm/Python configuration was changed. Docker was initially stopped and was started for the local checks.

## Checks

From the root:

```powershell
uv sync --locked --all-groups
uv run --no-sync pytest
uv run --no-sync ruff check backend worker shared scripts tests
uv run --no-sync ruff format --check backend worker shared scripts tests
uv run --no-sync mypy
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

Default Python checks use mock AI/HTTP and skip five opt-in CPU parser cases. Set `RUN_DOCLING_TESTS=1` after preparing model/OCR prerequisites to run them; no provider calls occur. FastEmbed and Docling are worker-only dependencies in images. Cloud SDKs are in the optional `cloud` group and their adapters are tested with doubles. Offline container acceptance and actual results are in [Phase 3 verification](docs/PHASE_3_VERIFICATION.md); it uses `--network none` and read-only synthetic fixtures. No RAG quality, live product IAM or cloud task delivery is claimed. Phase 2 host setup scripts remain separate and are not part of default checks.

## Documentation
- [Phase 3 verification](docs/PHASE_3_VERIFICATION.md) — implemented lifecycle, commands, actual tests and limitations
- [Phase 3 initial prompt](docs/PHASE_3_PROMPT.md) — historical scope/authorization handoff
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
