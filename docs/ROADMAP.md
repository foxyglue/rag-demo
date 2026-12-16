# Implementation roadmap

Phases 1 and 2 are complete as of 2026-11-29. Phase 3 passed local/mock
acceptance on 2026-12-02. Phase 4 passed local/mock acceptance on 2026-12-09.
Phase 5 passed local/mock and local Firestore emulator acceptance on 2026-12-12.
Phase 6 passed local/mock frontend acceptance on 2026-12-13. Phases 7–10 are
pending. Earlier dated progress notes below are historical.
Never activate billing or purchase credits without approval.
[Phase 3 verification](PHASE_3_VERIFICATION.md),
[Phase 4 verification](PHASE_4_VERIFICATION.md),
[Phase 5 verification](PHASE_5_VERIFICATION.md),
[Phase 6 verification](PHASE_6_VERIFICATION.md)

| Phase | Deliverables | Acceptance / stop gate |
|---|---|---|
| 1 — Project initialization | Inspect folder, Git scaffold, frontend/backend/worker structure, dependency locks, Compose skeleton, env validation, .gitignore/.dockerignore, test/lint tooling | Local mock health checks, frontend builds, tests/lint pass, no credentials committed; user understands layout and commands. |
| 2 — Infrastructure setup | Walk through GCP/Firebase/GCS/Firestore/Cloud Tasks/Qdrant/Gemini/OpenRouter setup, cost/region/terms check, least privilege, mock/emulator adapters | Explicit approval before external provisioning; verified provider capabilities and quotas recorded; local integration or approved dev smoke tests pass. |
| 3 — Ingestion and lifecycle | Upload validation, jobs, Docling/OCR, parsed artifacts, chunks, embedding and sparse encoding, Qdrant upsert, versioning, delete/reindex, reconciliation | Valid fixtures READY, malformed failure, duplicate delivery idempotent, failed update leaves old active, deletion hides points, retry recovery. |
| 4 — Core RAG | Auth and owner filters, hybrid RRF, query rewriting interface, reranker off/always, context builder, streaming, citations | Labeled fixtures retrieve evidence; no unauthorized chunks; rerank request uses text; fallback RRF; no fabricated citations; SSE persistence/interruption tests. |
| 5 — Conversational baseline | Firestore session/turn persistence and fencing parity, token-based sliding window, conditional rewrite | Follow-ups resolve; bounded history, race and isolation tests; durable chat across backend restarts; deleted documents not evidence. |
| 6 — Frontend integration | Connect Firebase sign-in and chat/document screens to the existing API. Add status polling, SSE via fetch, citation viewing, errors and retries. | Playwright or equivalent tests cover login, isolation, upload-to-chat, replacement, deletion and unavailable citations with the local/mock baseline. Verify UI accessibility. |
| 7 — Enhanced memory, reranking and AI integration | Wire opt-in Gemini/FastEmbed/Qdrant hybrid retrieval and OpenRouter rewrite, streaming generation, text reranking and batched summaries. Add token and quota controls, auto rerank, retrieval inspector and rebuild utility. | Verify provider wiring with doubles and synthetic fixtures, including owner/version filtering, SSE and citations, memory cursor and fallback behavior. Test rerank modes on a development set. Keep mock defaults and paid fallback disabled. |
| 8 — Evaluation | Measure rewrite, retrieval, reranking, answer grounding, memory, OCR and CPU use. Run mock local load tests and small real-provider smoke tests with separate approval. | Report reproducible datasets and scripts, measured quality, latency and usage, and limitations. Use the evidence to choose final modes. |
| 9 — Cloud deployment | Wire Firestore cloud, GCS and Cloud Tasks with service identities and a private OIDC-authenticated worker. Configure approved AI and Qdrant settings. Build images, verify registry, deploy worker/API/frontend, and set up logs, CI/CD with WIF, and budget and teardown controls. | Obtain resource cost and deployment approval. Verify pinned digests, rollback, IAM, end-to-end cloud behavior, SSE and secret scanning. Public launch requires security acceptance and separate approval. |
| 10 — Scalability & portfolio | Approved bounded cloud load/scaling runs, README architecture/benchmark results/demo and cleanup docs | Compare 1/2 workers and max 1/3 API instances with observed counts, report bottlenecks and limits; user approves release and teardown. |

## Runtime component integration

SQLite is a working local database and remains the default. Phase 5 added an
opt-in Firestore emulator path for chat and document metadata. File storage,
the local dispatcher and the SQLite search index also provide working local
behavior. Mock AI providers let the application exercise that behavior with
deterministic inputs and outputs.

| Component | Current application path | Existing evidence | Planned integration and evaluation |
|---|---|---|---|
| Query rewriting | `MockRewriter` resolves supported follow-ups via `FOLLOW_UP` and `TOPIC`. | Phase 5 fixtures verify resolution, clarification and replay. Phase 2 ran a synthetic OpenRouter rewrite. | **Phase 7** — Add an opt-in `LLMRewriter` that takes the original question and bounded session history and returns pass-through, rewrite or clarification. Keep the two rules in the mock path. **Phase 8** — Evaluate references to leave policies, ambiguous references and standalone questions. |
| Answer generation | `MockGenerator` extracts matching chunk text. SSE and citation validation are wired. | Phase 4/5 tests cover durable answers and citations before the completion frames. Phase 2 ran a synthetic OpenRouter stream. | **Phase 7** — Wire an opt-in OpenRouter streaming generator with provider context limits, citation validation and commit-before-`done`. Keep provider fallback disabled until separately approved. **Phase 8** — Evaluate answers and citation grounding. |
| Reranking | `MockReranker` scores text by term overlap. `off` and `always` are available. | Phase 4 tests cover rank validation and fallback to RRF order. Phase 2 tested the dedicated rerank endpoint. | **Phase 7** — Wire opt-in OpenRouter text reranking, add a testable `auto` policy and preserve RRF order on rerank failure. **Phase 8** — Compare quality and latency across `off`, `always` and `auto`. |
| Embedding and search | `MockEncoder` makes hash-based dense vectors and sparse term counts. `SQLiteIndex` stores and searches those points on disk. `GeminiBM25Encoder` implements document encoding and `QdrantIndex` implements write, ID lookup and delete. | Phase 3/4 exercised the local index. Phase 2 smoke tests covered Gemini document/query embeddings and FastEmbed BM25 with Qdrant dense/sparse search and RRF. | **Phase 7** — Wire Gemini document and query encoding with their respective task types, FastEmbed BM25, and Qdrant hybrid search filtered by owner and active document/version pairs. Keep real and mock fingerprints and collections separate. **Phase 8** — Measure retrieval with labeled fixtures. **Phase 9** — Configure the approved cloud collection for deployment. |
| Memory and quotas | Sliding window, lease, replay and durable app quotas are implemented. The mock context budget uses a UTF-8 byte estimate. | Phase 5 verified bounded history, restart, replay and lease recovery. Phase 2 ran a synthetic OpenRouter summary request. | **Phase 7** — Add batched summaries with a durable cursor, provider-appropriate token accounting and per-call quota reservations. Preserve raw history and ground citations in active documents. **Phase 8** — Measure context retention, follow-up quality, usage and call cost. |
| Sessions, document metadata and files | SQLite and `FileStorage` serve the local application. Firestore chat and metadata share the opt-in emulator database. `GCSStorage` is available as an adapter. | Phase 3 verified local storage. Phase 5 verified Firestore chat through a double and SDK emulator. Phase 2 ran separate GCS and Firestore cloud round-trips via setup scripts. | **Phase 9** — Wire cloud Firestore and GCS using service identities. In Firestore, check the lease and active document versions in the same transaction as the final answer. Keep local data separate. |
| Parsing and task delivery | The worker uses CPU Docling/Tesseract. `SyntheticParser` is a test double. The local dispatcher recovers durable jobs from metadata. | Phase 3 exercised production parser code with native PDF/DOCX/PPTX and offline image OCR fixtures. Phase 2 checked the Cloud Tasks queue and IAM during setup. | **Phase 8** — Measure OCR and CPU usage. **Phase 9** — Wire Cloud Tasks to the private worker with OIDC, bounded retries and recovery. |
| Auth and frontend | Firebase Google sign-in, Chat and Dokumen share the REST and SSE proxy. The backend verifies Firebase ID tokens and workspace ownership. | Phase 6 verified browser workflows and keyboard access with auth doubles, SQLite and mock AI. Phase 3 verified JWT signatures with synthetic certificates. | **Phase 9** — Verify deployed auth configuration and isolation. |

Keep test doubles, synthetic fixtures and HTTP stubs in automated suites. Use
mock AI for automated and large load tests. Phase 2 smoke checks establish
individual service compatibility. Phase 5 emulator checks establish local SDK
behavior. End-to-end real-provider smoke tests require separate approval in
Phase 8. Recheck provider contracts, models and quotas against official sources
before integration and live use, and record the evidence in DECISIONS.md.
Cloud provisioning, deployment and paid inference require separate approval.
[Phase 2 smoke results](PHASE_2_VERIFICATION.md#live-smoke-results-and-cleanup)
[Phase 3 implementation and checks](PHASE_3_VERIFICATION.md)
[Phase 4 verification](PHASE_4_VERIFICATION.md)
[Phase 5 emulator and mock verification](PHASE_5_VERIFICATION.md)

Phase 2 setup evidence and configuration are recorded in its guide. P0
completion requires an approved minimal cloud deployment. P1 target modes
require later validation and configuration. [Phase 2 setup](PHASE_2_SETUP.md)

## Review Phase 6 — 2026-12-13

**Acceptance frontend lokal/mock lulus.** Playwright dengan auth double
mencakup login/logout, sesi kedaluwarsa, isolasi dua pengguna, unggah hingga
READY, chat dengan delta bertahap, replay, retry, replacement, delete,
sitasi versi yang tidak tersedia, dan navigasi keyboard. Proxy Nginx terbukti
meneruskan delta sebelum upstream mengirim `done`. Pengujian akun Firebase
nyata tetap memerlukan persetujuan terpisah. Tunggu persetujuan sebelum
Phase 7. [Verifikasi dan batas pengujian](PHASE_6_VERIFICATION.md)

Redesign ruang baca menambahkan shadcn/ui Base UI. Alur browser, fokus
keyboard, dan layout desktop/mobile diverifikasi ulang.
[Verifikasi redesign](PHASE_6_VERIFICATION.md#redesign-ruang-baca)

## Phase 5 review — 2026-12-12

**COMPLETE for SQLite/mock, Firestore double and local emulator acceptance.**
The backend reads a bounded sliding window and conditionally rewrites supported
follow-ups. Both stores pass mock contract and version-fencing cases. The
Firestore SDK smoke passed against the local emulator. Compose and offline API
and worker image checks passed. Live provider and cloud verification remain
open. Await explicit approval before Phase 6. [Verification](PHASE_5_VERIFICATION.md)

## Phase 4 review — 2026-12-09

**COMPLETE for local/mock acceptance.** Added authenticated session and message
routes, SQLite dense/sparse retrieval with RRF, text rerank off/always with a safe
fallback, bounded evidence, streaming generation and citation validation.
Local session persistence, leases, idempotency and quotas cover the SSE boundary.
Final checks yielded 125 passing tests, five opt-in CPU skips, passing Ruff and
mypy, valid Compose, successful API/worker builds and offline image checks.
Conversation history as prompt input and Firestore session parity are Phase 5.
Real provider inference and semantic evaluation remain open. Await explicit
approval before starting Phase 5. [Verification and limitations](PHASE_4_VERIFICATION.md)

Pre-Phase 3 handoff: [PHASE_3_PROMPT](PHASE_3_PROMPT.md) records the next-phase scope, prerequisites, guardrails and acceptance. Repository hygiene excludes local credentials/caches/runtime data while retaining source, lockfiles, documentation and curated synthetic fixtures. Preparing this prompt does not start Phase 3.

## Phase 3 review — 2026-12-02

**COMPLETE for local/mock acceptance; stopped before Phase 4.** Added authenticated
document/job REST routes, isolated upload validation, immutable objects, transactional
quota/version/idempotency state, CPU Docling/Tesseract/HybridChunker parsing, manifests,
mock encoding/indexing, lease/fencing, atomic activation, delete/reindex/recovery,
small cloud adapter classes with doubles, synthetic fixtures and CPU-only worker
dependencies. Updated contracts, architecture, lifecycle/security notes and ADR 26–30.

Final checks: **97 passed, 5 CPU opt-in cases skipped** in the default suite; Ruff
lint/format passed (34 files), strict mypy passed (33 files). Native Docling three
formats passed. All five offline image cases (including auto/force scanned OCR)
passed again on the final image, as did delete/cleanup. Both images built; Compose
config valid and all three containers healthy. API has no Docling/FastEmbed/Torch;
worker is CPU-only; both run as UID 10001. Secret-value scan: zero matches across
79 Git-eligible files. No secret values were printed. Git diff whitespace passed.

Limits: one-host SQLite/filesystem runtime, bounded metadata history, no live cloud
adapter/product IAM verification, no frontend login, no retrieval/chat/memory,
no image vulnerability or scale benchmark. API/worker image sizes are respectively
290,372,964 and 3,546,049,699 bytes; caches/images consume local disk. Local services
remain running for review; `docker compose down` stops them while retaining the
document volume. Do not use `down --volumes` for routine stopping. No cloud resource,
queue state, paid inference, billing, registry publication, commit or push changed.
See [full evidence, commands and remaining gates](PHASE_3_VERIFICATION.md).

**Final Phase 2 review — 2026-11-29:** 53 mocked Python tests passed, Ruff lint/format and mypy (14 files) passed, Compose configuration valid and all three existing local containers healthy. Setup-only dependencies are absent from the runtime dependency tree. Secret scan across 52 Git-eligible files found zero matches to local key/endpoint values; no values printed. Live GCS test objects, Firestore test documents and Qdrant test collections are absent after cleanup; GCS soft-deleted bytes may remain for seven days. Budget verified IDR50,000/month, RAG-only scope. OpenRouter metadata after settling showed usage_daily=US$0 and 4/1,000 free requests used, 996 remaining; no per-endpoint quota guarantee inferred. Gemini, BM25/IDF/hybrid filters, rerank and Nemotron chat smoke checks passed. No frontend source changed, so frontend suites/image rebuilds were not repeated. Production identity invocation, UI auth, real pipeline security/quality and deployment are later-phase gates. Do not start Phase 3 without explicit user approval.

**Gemini project split update — 2026-11-29:** user replaced the local key for separate project `gen-lang-client-0365403852`. CLI confirms ACTIVE and billingEnabled=false; user reports Free tier, 100 RPM / 30,000 TPM / 1,000 RPD. Current-key model metadata GET passed (HTTP 200, expected model/embedContent/input limit 2048); key-project association is user-reported. Assertions confirm infrastructure ID unchanged and runtime mock-only; local quota fields match the new report and `.env` is ignored. Updated ADR 24, architecture and setup guidance. No source/dependency changes, inference, provisioning or billing mutation; application suites were not repeated. Dimensions/normalization, provider smoke tests, Qdrant schema, GCP IAM/resource approval and integration gates remain open; Phase 2 stays IN PROGRESS.

**Registry documentation correction — 2026-11-29:** official [Cloud Run deployment docs](https://docs.cloud.google.com/run/docs/deploying#supported_container_registries_and_images) explicitly support public GHCR images directly. Corrected ADR 14 and DEPLOYMENT.md: Artifact Registry is not mandatory for that path; private GHCR uses an AR remote repository. GHCR remains the desired portfolio distribution registry; final visibility/path and deployment verification stay in Phase 9. Current Compose only builds local images. No publishing, billing change, resource provisioning, architecture migration or phase advancement occurred. Documentation-only correction; checked references and whitespace, without rerunning application tests.

## Phase review template
- Status and implemented files
- Commands run and actual outcomes; failed/skipped tests and reason
- Acceptance criteria passed/not passed
- Decisions changed and cost/security implications
- Next phase prerequisites; user approval required

## Phase 1 review — 2026-11-29

**Status: COMPLETE; stopped before Phase 2.** Added API/worker health factories, shared safe configuration, frontend health page, Python/npm lockfiles, lint/type/test tooling, three Dockerfiles, Compose, and Git/build-context exclusions. Updated README commands, environment-template comments, operational API health path and implementation decisions. Existing Git history and local documentation were preserved; no reset, staging, commit, push, or deployment was performed.

| Acceptance / check | Actual result |
|---|---|
| Inspect folder and Git | Existing `main`, initial commit, modified README and untracked design files; reused repository |
| Locked dependencies | `uv sync --locked --link-mode copy` passed; Docker `npm ci` passed from frontend lockfile |
| Python tests | 16 passed, no warnings after using Starlette's preferred httpx2 test dependency |
| Python lint/format/types | Ruff check passed; scoped format check passed (7 files); strict mypy passed (7 source files) |
| Frontend tests | 4 passed: mock health, network failure, HTTP failure, invalid response |
| Frontend lint/types/build | ESLint with zero warnings, TypeScript, Vite production build passed on Node 24.22.3 |
| Dependency advisory check | Final npm install/clean image install audit reported zero vulnerabilities after Vitest/ESLint update |
| Compose | Configuration validation passed; all three images built; `up --build --detach --wait --wait-timeout 120` passed |
| Running HTTP checks | API `/healthz`, frontend proxied `/healthz`, frontend HTML/assets reference, and internal worker `/healthz` passed |
| Network boundary | Host published API `127.0.0.1:8000`, frontend `127.0.0.1:5173`; no worker host port |
| Configuration guard | Both factories reject real AI, paid inference, fallback, non-local queue/environment; safe errors do not echo test input |
| Secret/file exclusions | Git ignore checks passed for .env, credentials, documents and generated outputs; targeted secret pattern scan found no matches; API runtime contains no `.env`, `.git`, docs or pytest |
| Runtime user | API verified non-root; frontend UID 101; worker Dockerfile also specifies UID 10001 |

The initial broad formatter command also inspected Markdown pseudocode and reported its formatting. Documentation pseudocode was left intact; the actual Python format gate scopes application/test directories. The first frontend dependency audit found advisories; they were resolved and locked before final validation. No failures remain in the Phase 1 gates above.

**Local state:** three healthy Compose containers were left running for review. Open `http://localhost:5173`; stop with `docker compose down`. Local images/dependency caches consume disk space. No .env or credentials were created, and no cloud resources, paid services, provider inference, or public deployment were used.

**Remaining prerequisites:** native npm/Python PATH selection needs the documented workaround or a user-managed toolchain repair; gcloud was not found on PATH and is unnecessary for Phase 1. Cloud identities, emulators/local adapters, model/endpoint availability, quotas/privacy/costs and registry support remain Phase 2/9 gates. Authentication, ingestion, memory, retrieval, SSE and security tests for product behavior are not implemented. No browser end-to-end, image vulnerability, real-provider, load or cloud tests were run; these are later-phase work. Current checks do not establish application security or RAG quality.

**Next approval:** Phase 2 starts with official capability/quota/cost verification and guided infrastructure planning. User approval to enter Phase 2 does not authorize billing, credit purchases, chargeable provisioning, or public deployment; those require explicit separate consent with costs and teardown explained.

## Phase 2 progress — 2026-11-29

**Status: IN PROGRESS, not accepted/complete.** User approved Phase 2, reported OpenRouter US$10 top-up, confirmed GCP project `rag-demo-516105` without active billing, Gemini key in that project, and no Qdrant Cloud cluster. These are user reports; no authenticated cloud inventory was inspected.

Added `scripts/check_openrouter.py`, a read-only metadata checker using existing httpx2, plus deterministic MockTransport tests. Created gitignored local .env from placeholders and saved only the supplied project ID; no keys were populated by the agent. Ignored generated code-graph cache. Runtime mock/paid/fallback guards remain active. Added setup guide and dated provider evidence in DECISIONS.

Checks: **25 Python tests passed**, Ruff lint passed, scoped formatting passed (10 files), strict mypy passed (10 source files). Initial new tests had a double-opened test-client fixture; fixed before final validation. Final pytest emitted two Windows temporary-folder cleanup warnings, unrelated to test assertions; no manual cleanup/destructive operation was performed. Frontend/container checks were not repeated because their implementation did not change.

**Pending:** user must enter keys locally; actual OpenRouter metadata/quota check, Gemini quota/tier, model pinning and approved synthetic smoke tests, Qdrant setup/integration, GCP access or emulator decision, least-privilege/retention confirmation and remaining Phase 2 acceptance tests. No billing, chargeable resources, public deploy, or provider inference was performed. See the setup guide's unchecked acceptance gates. Do not proceed to Phase 3.

**Metadata verification update — 2026-11-29:** user populated both keys locally. OpenRouter checker exited 0; actual daily free quota was 1,000 with 1,000 remaining. Local quota configuration updated to match; generic template remains conservative. Gemini embedding model metadata returned HTTP 200, confirmed `embedContent` and input limit 2,048. OpenRouter account catalog returned HTTP 200 and listed proposed free chat/rerank candidates. No inference or cloud provisioning occurred. No application source changed in this update, so unit/frontend/container checks were not repeated. Gemini tier/quotas, model execution/pinning, Qdrant, GCP/IAM or emulators and integration gates remain pending. Phase 2 remains IN PROGRESS.

**Gemini quota update — 2026-11-29:** user reports AI Studio **Free** tier with **100 RPM / 30,000 TPM / 1,000 RPD** for `gemini-embedding-001`. Local .env values saved and verified by read-back; mock/paid/fallback guard assertions passed. This is user-supplied dashboard evidence, distinct from the earlier authenticated model metadata GET. No inference or unit/frontend/container test rerun was needed for this configuration/documentation update. Qdrant setup is the next guided step; model execution/pinning and GCP/local integration gates remain open.

**Qdrant connection update — 2026-11-29:** user reports creating `rag-demo-dev` on GCP Sydney and saving endpoint/key locally. Read-only authenticated `/`, `/healthz` and `/collections` returned HTTP 200; server version **1.20.2**, collection count **0**. Checks used bounded HTTPS requests and assertions, without displaying keys/endpoint or creating/deleting data. Provider/region/name/Free plan are not independently established by these database GETs. Schema/BM25 integration remains pending. Recorded Sydney versus proposed GCP `us-central1` as an open region/cost decision before provisioning. No application source changed; unit/frontend/container suites were not repeated. Phase 2 remains IN PROGRESS.

**GCP access update — 2026-11-29:** SDK **594.0.1** found via explicit installation path; CLI authentication and project read succeeded. Project ACTIVE, billingEnabled=false. Enabled-service inventory read without mutation. ADC refresh failed; sanitized diagnosis confirms absent application-default credentials and no credentials-file environment override. User must complete the separate ADC login before application GCP access can be accepted. No tokens/credential bodies were printed, APIs enabled, IAM modified, billing linked or resources provisioned. Qdrant-US recommendation is conditional on available Free regions; no cluster migration/deletion was authorized or performed.

**Iowa/ADC readiness update — 2026-11-29:** user supplied new Iowa endpoint/key and completed ADC login. Qdrant hostname indicates GCP us-central1; authenticated root/health/collection GETs passed, version 1.20.2, zero collections. Runtime mock-only guard assertions passed. ADC refresh passed, local file exists, quota project matches `rag-demo-516105`; CLI project ACTIVE, billingEnabled=false. No credential output, resource/data mutation, inference or deployment occurred. Static [GCP_RESOURCE_PLAN](GCP_RESOURCE_PLAN.md) prepared for review, including exact resource names/configuration, conditional US$0 usage estimate, proposed US$5/month alert (not a spending cap), IAM/retention and teardown. Billing/provisioning consent and remaining Phase 2 model/schema/integration gates are still pending; Phase 2 is not complete. No application source changed, so unit/frontend/container tests were not repeated.

**Existing-account read update — 2026-11-29:** user's existing billing account is open; its two billing-enabled project associations now include RAG, superseding the earlier non-billed snapshot. The agent inspected metadata only and performed no account/payment/link/provisioning action. Other project/account/payment identifiers are omitted. Resource/IAM provisioning and project-filtered budget creation remain pending explicit approval; Gemini tier must be rechecked before inference. This discussion of reusing/renaming an account is not permission to pay the screenshot's prepayment or execute the resource plan.
