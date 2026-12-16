# rag-demo

A scalable, document-grounded conversational RAG portfolio PoC. Users upload and manage private documents, ask follow-up questions, receive streaming grounded answers and inspect citations. The architecture is designed to increase capacity through configuration and paid managed tiers, not a promise of proven scale or zero cost.

## Stack
React + TypeScript + Vite + TanStack Router/Query + Tailwind/shadcn; FastAPI; separate Docling CPU worker; Google Cloud Storage, Firestore, Firebase Auth, Cloud Tasks; Qdrant Cloud with dense Gemini embeddings and FastEmbed BM25; OpenRouter for generation, rewriting, summarization and dedicated reranking; optional Gemini generation fallback; Docker Compose and Cloud Run.

## Getting started
Phase 6 menghubungkan layar Chat dan Dokumen ke API terautentikasi. Runtime
default memakai **AI mock, SQLite, dan file privat lokal**. Build worker
pertama mengunduh paket CPU dan bobot model publik yang dipin, serta memakai
beberapa GB disk lokal. [Verifikasi Phase 6](docs/PHASE_6_VERIFICATION.md)

Prerequisites: Git, Docker Desktop with its Linux engine and Compose v2; for native development, Python 3.12, uv 0.13, Node.js 24 and working npm. Run commands from the project root in PowerShell. The first build downloads public images and packages and uses local disk/RAM.

Untuk login interaktif, gunakan project Firebase dengan Google sign-in dan
hostname frontend lokal yang sudah diizinkan. Isi `FIREBASE_PROJECT_ID` dan
empat nilai publik `VITE_FIREBASE_*` di `.env` root. Kedua project ID Firebase
harus sama. Vite membaca pengaturan saat mulai. Compose meneruskan nilai
publik sebagai argumen build, jadi build ulang image frontend setelah nilainya
berubah. Health check tetap berjalan tanpa konfigurasi Firebase.

```powershell
docker compose config --quiet
docker compose up --build --detach --wait --wait-timeout 120
Invoke-RestMethod http://localhost:8000/healthz
Invoke-RestMethod http://localhost:5173/healthz
docker compose exec -T worker python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8001/healthz').read().decode())"
docker compose ps
```

Open [the frontend](http://localhost:5173). API health and the frontend proxy return `status=ok`, `service=api`, `mode=mock`; the internal worker returns `service=worker`. The worker has no published host port. API/frontend ports bind to loopback only. `--wait` checks container health after the build; initial downloads can take several minutes.

### Alur UI lokal

1. Pilih **Masuk dengan Google**.
2. Buka **Dokumen**, pilih **Tambah dokumen**, unggah PDF, DOCX, atau PPTX
   sintetis, lalu tunggu status **Siap**.
3. Buka **Chat**, buat sesi, simpan cakupan dokumen bila perlu, dan kirim
   pertanyaan yang menyebut istilah dalam dokumen. Default mock mencari
   kecocokan teks.
4. Tunggu jawaban terkonfirmasi, lalu pilih sitasi untuk membuka panel sumber,
   melihat halaman yang tersedia, dan membuka PDF atau mengunduh file. Sitasi lama tetap ada di
   riwayat dan menampilkan **Sumber tidak tersedia** setelah versi diganti
   atau dokumen dihapus.
5. Pilih **Keluar** untuk mengakhiri sesi dan membersihkan cache privat.

```powershell
docker compose logs --tail 30
docker compose down
```

`down` stops/removes these local containers and their network; downloaded images remain. No cloud teardown is necessary. Do not publish these scaffold services.

## Layout and native development

| Path | Purpose |
|---|---|
| `backend/main.py` | FastAPI API factory and `/healthz` |
| `backend/chat_api.py` | Session REST, authenticated SSE and disconnect cleanup |
| `backend/chat_store.py` | Durable sessions, attempt reservations, leases and final citation snapshots |
| `backend/firestore_chat.py` | Opt-in emulator chat with durable lease, quota and document checks |
| `backend/memory.py` | Recent complete turns and deterministic mock reference resolution |
| `backend/rag.py` | Retrieval orchestration, text reranking, evidence budget and stream validation |
| `worker/main.py`, `worker/run.py` | Worker health plus local dispatcher/reconciler; CLI can run one scan |
| `shared/config.py` | Small shared configuration boundary; no persistent in-memory state |
| `frontend/` | Firebase sign-in, Chat, Dokumen, viewer sitasi, serta tes Vitest dan Playwright |
| `pyproject.toml`, `uv.lock` | Shared Python dependencies and exact resolution; dev tools excluded from images |
| `frontend/package-lock.json` | Exact frontend dependency resolution; installed with `npm ci` |
| `compose.yaml`, service Dockerfiles | Three independently built local images; Nginx serves the static frontend |
| `shared/documents.py`, `shared/lifecycle.py` | Document lifecycle and durable metadata transactions |
| `shared/storage.py`, `shared/index.py` | Local adapters and opt-in cloud adapter classes; no cloud activation |
| `worker/parsing.py`, `worker/ingestion.py` | Isolated Docling CPU parsing, fencing, indexing and recovery |
| `tests/` | Mock lifecycle/security/adapter tests and curated synthetic fixtures |

Health checks require no credentials. Document and chat endpoints require a Firebase
ID token verified for `FIREBASE_PROJECT_ID`. Automated tests use a verifier double
through the Python app factory. Native processes read optional root `.env`, with
environment variables taking precedence. Settings enforce local/mock mode with
paid inference and generation fallback disabled. Compose shares metadata, index
and files through a local named volume and accepts `RERANK_MODE=off` (default) or
`always`. It passes only safe settings and the public Firebase project ID.
[Phase 2 verification](docs/PHASE_2_VERIFICATION.md)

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

Vite dan Nginx meneruskan `/healthz` dan `/api/v1/` ke FastAPI dari origin
frontend yang sama. Jalur POST chat meneruskan SSE secara bertahap. Hentikan
Compose sebelum menggunakan port yang sama untuk proses native. Job disimpan
di SQLite dan ditemukan ulang oleh worker setelah proses dimulai kembali.

On the inspected Windows host, Python on PATH was an MSYS build incompatible with uv, but uv found a normal Python 3.12 installation. If needed, supply its path with `uv sync --locked --python 'path/to/python.exe'`. The npm PowerShell shim on PATH was broken; its installed CLI works directly:

```powershell
# After selecting Node.js 24 in your terminal, use this session-only workaround.
function npm { & node 'C:\Program Files\nodejs\node_modules\npm\bin\npm-cli.js' @args }
```

The Phase 1 checks used this workaround without changing the global toolchain.

## Try conversational RAG

The synthetic test runs a standalone question about Museum Aruna and then
rewrites `Kapan tutupnya?` for retrieval. It checks citations, replay and
session isolation with both SQLite and a Firestore double.

```powershell
uv run --locked --no-sync pytest tests/test_conversation.py -k conditional_rewrite
```

The following test exercises worker indexing, authenticated SSE, a persisted
answer, and exact-version source access with synthetic documents. It needs
neither credentials nor the opt-in Docling/OCR tests.

```powershell
uv run --locked --no-sync pytest tests/test_core_rag.py -k worker_points_to_default_api
```

For the running API, configure `FIREBASE_PROJECT_ID`, obtain your Firebase ID
token locally and index a demo document until it is READY. Ask about a literal
term that occurs in it because the mock generation step extracts matching text.
This PowerShell example collects the SSE response as text. A streaming client
reads the same events incrementally.

```powershell
$api = 'http://127.0.0.1:8000/api/v1'
$token = Read-Host 'Firebase ID token' -MaskInput
$headers = @{ Authorization = "Bearer $token" }
$session = Invoke-RestMethod -Method Post -Uri "$api/sessions" -Headers $headers `
  -ContentType 'application/json' -Body '{"title":"Demo Core RAG"}'
$body = @{ content = 'Apa informasi tentang Jakarta?'
           client_request_id = [guid]::NewGuid().ToString('N') } | ConvertTo-Json -Compress
(Invoke-WebRequest -Method Post -Uri "$api/sessions/$($session.id)/messages" `
  -Headers $headers -ContentType 'application/json' -Body $body).Content
Invoke-RestMethod -Uri "$api/sessions/$($session.id)/messages" -Headers $headers
Remove-Variable token, headers
```

The fetch contract describes replay, retry and the citation source path.
[API contract](docs/API_CONTRACT.md)

## Optional local Firestore emulator

Start the Firestore emulator separately on `127.0.0.1:8080`. Use the existing
optional `cloud` dependency group and set these values in the shell. The API
and native worker must use the same metadata settings and runtime directory.

```powershell
uv sync --locked --all-groups
$env:METADATA_PROVIDER = 'firestore_emulator'
$env:FIRESTORE_EMULATOR_HOST = '127.0.0.1:8080'
$env:RUNTIME_DIR = '.cache/emulator-runtime'
$env:RUN_FIRESTORE_EMULATOR_TESTS = '1'
uv run --locked --no-sync pytest tests/test_conversation.py -k firestore_emulator_sdk_roundtrip
```

After the smoke test, unset `RUN_FIRESTORE_EMULATOR_TESTS` before running the
default suite. For an interactive run, keep the first three settings and start
the native API and worker as described above. Use synthetic data. Compose still
selects SQLite by default. [Emulator setup](https://docs.cloud.google.com/firestore/native/docs/emulator)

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

Untuk pengujian browser, siapkan dependensi Python dengan `uv sync --locked
--all-groups` dari root lalu jalankan dari `frontend/`:

```powershell
npx playwright install chromium
npm run test:browser
```

Playwright menyalakan API uji pada 8016 dan Vite pada 5174, keduanya di
loopback. Tes memakai berkas sintetis, worker lokal, SQLite, dan double auth.
Untuk menggunakan Edge lokal, set `PLAYWRIGHT_CHANNEL=msedge` di shell.

Default Python checks use mock AI/HTTP and skip five opt-in CPU parser cases and
one opt-in Firestore emulator test. Set
`RUN_DOCLING_TESTS=1` after preparing model/OCR prerequisites to run them. FastEmbed
and Docling are worker-only dependencies in images. Cloud SDKs are in the
optional `cloud` group and existing adapters use doubles in tests. The Core RAG
suite checks orchestration and isolation on controlled fixtures. Semantic
retrieval quality, product IAM and cloud task delivery require separate
verification. [Phase 4 verification](docs/PHASE_4_VERIFICATION.md)

## Documentation
- [Phase 6 verification](docs/PHASE_6_VERIFICATION.md) — frontend, alur pengujian dan batas acceptance
- [Phase 5 verification](docs/PHASE_5_VERIFICATION.md) — Conversational baseline, mock and emulator checks, remaining gates
- [Phase 4 verification](docs/PHASE_4_VERIFICATION.md) — Core RAG workflow, commands, checks and open gates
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
