# Architecture decisions — baseline v1.0

Status: design decisions from planning conversation, not implementation results. Verify external service claims at Phase 2/9 and record dated official references. Proposed values are tunable; do not silently change scope.

Current implementation evidence is recorded in the dated sections below; earlier
Phase 2 "pending" notes are historical, superseded by ADR 25 and the final review.

## Keputusan Phase 6 — 2026-12-13

- **ADR 37 — Sesi Firebase dan cache privat per akun.** Login Google memakai
  Firebase Web SDK dengan persistensi per tab. API tetap memverifikasi token
  yang dikirim lewat header Bearer. Klien mencoba refresh token sekali untuk
  HTTP 401. Logout atau pergantian UID membatalkan request dan membuang query,
  mutation, serta state layar akun sebelumnya. Jalur Playwright memakai double
  melalui konfigurasi Vite khusus tes. [Firebase Auth API](https://firebase.google.com/docs/reference/js/auth), [persistensi Firebase](https://firebase.google.com/docs/auth/web/auth-state-persistence)
- **ADR 38 — API satu origin dan commit jawaban dari SSE.** Vite dan Nginx
  meneruskan REST/SSE tanpa response buffering. Nginx menonaktifkan buffering
  request pada jalur API dan membatasi body ke 21 MiB. Delta bersifat
  sementara sampai `done`. Setelah koneksi putus, pengguna dapat memeriksa
  replay dengan payload dan ID yang sama sebelum membuat retry baru. Viewer
  mengambil attachment versi persis melalui request berautentikasi dan
  membuang object URL saat modal ditutup. Jawaban ditampilkan sebagai teks.
  [Dokumentasi proxy Nginx](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)
- **ADR 39 — shadcn/ui Base UI untuk ruang baca Phase 6.** Primitif registry
  ada di `frontend/src/components/ui/` dan komponen aplikasi di
  `frontend/src/component/`. Chat memakai primitif transkrip dengan data dari
  API Phase 6. Viewer sitasi memakai panel dengan fokus terkelola, dan langkah
  hapus memakai dialog konfirmasi. Typeface IBM Plex Sans dikirim dari bundle
  lokal. CSS global memetakan token ruang baca, dan Docker memasukkan folder
  komponen secara eksplisit. [Panduan shadcn untuk Vite](https://ui.shadcn.com/docs/installation/vite)

## Phase 7 integration plan — 2026-12-12

- **ADR 36 — Wire opt-in AI adapters in Phase 7.** Connect Gemini document/query
  encoding, FastEmbed BM25 and Qdrant hybrid retrieval in the same phase as
  OpenRouter rewriting, reranking, streaming generation and batched summaries.
  `LLMRewriter` uses the original question and bounded history to choose
  pass-through, rewrite or clarification. The rule-based rewriter and local
  mock runtime remain available for deterministic testing. Keep separate
  fingerprints and collections for mock and provider vectors. Validate the
  application wiring with doubles and synthetic fixtures in Phase 7, then
  measure quality and run separately approved real-provider smoke tests in
  Phase 8. Phase 9 handles cloud runtime integration and deployment approvals.
  Paid routing and provider fallback stay disabled by default.
  [Roadmap and integration matrix](ROADMAP.md#runtime-component-integration)

## Phase 5 decisions — 2026-12-12

- **ADR 34 — Complete-turn sliding window and rule-based mock rewriting.**
  Read up to 64 successful assistant turns, join each to its original user
  question and retain the newest complete suffix up to 1,536 UTF-8 bytes of
  serialized history. Reserve generation evidence and output before adding
  optional history. For the supported follow-up forms, require one named place
  from user questions. A failed resolution yields clarification with empty
  citations. This avoids retrieving a guessed subject after a rewrite failure.
- **ADR 35 — Co-locate chat and authoritative document metadata.** SQLite
  remains the default. The opt-in native Firestore emulator uses per-message
  documents and a session lease. Commit reads current versions from the same
  Firestore database transaction that stores the answer and citation snapshots.
  Session deletion hides the parent and purges children in bounded batches.
  An interrupted purge can resume on DELETE. SDK behavior checked on 2026-12-12.
  [Firestore transactions](https://docs.cloud.google.com/firestore/native/docs/transaction-data-contention)
  [Emulator behavior](https://docs.cloud.google.com/firestore/native/docs/emulator)
- Real provider routing and cloud activation stay gated. No model ID, provider
  version, quota configuration or dependency lock changed in Phase 5.

## Phase 4 decisions — 2026-12-09

- **ADR 31 — Local mock retrieval pairs with the ingestion fingerprint.** Search
  the existing SQLite index with exact owner and active-pair filters. Fuse two
  deterministic rank lists and rerank text only in `always` mode. Controlled
  vectors validate ranking without implying semantic quality. The existing
  Gemini document and Qdrant ingestion adapters remain opt-in classes.
- **ADR 32 — Persist the SSE baseline on the local metadata transaction.** Add
  sessions, attempts and quota tables to SQLite so commit can fence on the lease
  and on authoritative document state. Successful answers and source snapshots
  commit before SSE completion. Replays return persisted JSON. Hold no SQL
  transaction across retrieval or streaming. SQLite serializes local writes;
  Firestore session parity and conversational memory remain Phase 5.
- **ADR 33 — Provisional text, validated snapshots and explicit local budgets.**
  Pass untrusted evidence in structured JSON, use application source IDs and
  require a provider completion marker. Count UTF-8 bytes with a framing
  allowance as a conservative mock budget and preserve whole questions and
  evidence chunks. The mock budget and quotas apply only to the mock runtime.
  No real provider contract changed. Before any real implementation or activation,
  recheck official model IDs, tokenizer, task types, quotas, routing, query/IDF
  compatibility and privacy, then record the sources/date and obtain approval
  for inference.

## Phase 3 decisions — 2026-12-01/02

- **ADR 26 — Durable local acceptance, cloud activation stays gated.** Implement
  small repository/storage/vector/encoder boundaries. SQLite and filesystem are
  the default single-host path, shared through one Compose volume; no additional
  database service is required. Firestore/GCS/Qdrant/Gemini adapter classes are
  checked with doubles and never selected by default settings. Cloud Tasks remains
  PAUSED; authenticated OIDC delivery is Phase 9. This does not repeat Phase 2 cloud
  smoke tests or imply live adapter IAM parity. No billing, paid inference,
  provisioning, collection creation or deployment was performed.
- **ADR 27 — Bounded metadata aggregate.** For the 20-document PoC, serialize one
  owner workspace's lifecycle metadata per SQLite row/Firestore document, with an
  800,000-byte ceiling and 500 upload idempotency records. Transactions reserve
  pending quota and fence activation. Store text/artifacts/vectors separately.
  This is simpler than multiple transactional subcollections but limits sustained
  history and causes per-workspace contention. Split the aggregate before scale;
  do not advertise this local path as horizontally scalable Cloud Run storage.
- **ADR 28 — Explicit parser/token budget and offline models.** Lock Docling
  2.155.0/core 2.109.0, PyTorch CPU wheels from its explicit CPU index, HybridChunker
  with a custom byte-count tokenizer (512-byte conservative target), max 2,000
  chunks and max 1,800 bytes per contextualized text. Byte counts are estimates,
  not provider tokens. The real adapter also requires Gemini countTokens <=1,800
  before a 768-dimensional RETRIEVAL_DOCUMENT embedding. Baseline model/space is
  unchanged; real countTokens integration was not live-tested in this phase.
  Large contextual metadata fails safely instead of truncating. Mock dense/sparse
  and real Gemini/BM25 fingerprints differ; Qdrant requires the real fingerprint
  in the collection name and payload and checks cosine/768/IDF schema.
- **ADR 29 — Native Office parsing, PDF OCR only.** PDF auto/off/force uses CPU
  Tesseract CLI with English/Indonesian data. DOCX/PPTX extract native Office text;
  force is rejected for Office files. DOCX has null pages; PDF/PPTX provenance is
  copied only when supplied. No image descriptions/VLM or semantic OCR claims.
  Validation and conversion are timed child processes, with Linux resource limits;
  use Docker for untrusted input because native Windows lacks RLIMIT memory caps.
- **ADR 30 — Recover external IO without distributed transactions.** Immutable
  versions and fence-specific artifacts; deterministic vector IDs; exact point
  manifest before transactional active-pointer switch. Failed replacement retains
  active source. Delete revokes first; repeated tombstone cleanup covers late
  writes. Reconciliation recovers upload commit gaps, queued/expired jobs and
  obsolete cleanup. Four total attempts, bounded exponential delay; no paid/model
  fallback. Reindex rebuilds a version from authoritative active source.

Official sources checked 2026-12-01: [Docling formats](https://docling-project.github.io/docling/usage/supported_formats/),
[HybridChunker API/example](https://docling-project.github.io/docling/_generated/examples/hybrid_chunking/),
[full-page OCR](https://docling-project.github.io/docling/_generated/examples/full_page_ocr/),
[Docling MIT code and separate model terms](https://github.com/docling-project/docling),
[Heron Apache-2.0 model card](https://huggingface.co/docling-project/docling-layout-heron),
[TableFormer CDLA-Permissive-2.0/Apache-2.0 model card](https://huggingface.co/docling-project/docling-models),
[Tesseract license](https://github.com/tesseract-ocr/tesseract/blob/main/LICENSE),
[traineddata license](https://github.com/tesseract-ocr/tessdata_fast/blob/main/LICENSE),
[Firebase token verification requirements](https://firebase.google.com/docs/auth/admin/verify-id-tokens),
[Google verifier API](https://google-auth.readthedocs.io/en/latest/reference/google.oauth2.id_token.html),
[Gemini embeddings](https://aistudio.google.com/docs/embeddings).

Pinned HF revisions were read from public model metadata, then downloaded without
authentication: Heron `8f39ad3c0b4c58e9c2d2c84a38465abf757272d8`; TableFormer
v2.3.0 `fc0f2d45e2218ea24bce5045f58a389aed16dc23`. Cache manifests retain file
SHA-256 and runtime PDF parsing verifies them. Worker builds include only these
parser weights, not a generation model. Retain model cards/notices; public image
redistribution and vulnerability review remain Phase 9 gates.

Final local evidence (2026-12-02): 97 automated tests passed, lint/format/mypy
passed, all five offline CPU fixtures reached READY including scanned auto/force
OCR, and Compose services are healthy. Tesseract 5.5.0 and actual `eng`/`ind`
traineddata SHA-256 are in the pipeline fingerprint and verified before OCR;
changed binaries/weights fail closed. Source plus parsed-artifact reservations
share the per-user storage quota; index/cache/metadata space is separate.
Read-only metadata callbacks do not emit writes when state is unchanged.
No real provider/cloud product call was made. Full evidence and limitations:
[PHASE_3_VERIFICATION](PHASE_3_VERIFICATION.md).

| ADR | Decision | Rationale / trade-off |
|---|---|---|
| 01 | Production-oriented PoC, P0 then P1 | Demonstrate end-to-end design and measured scale; avoid enterprise complexity. |
| 02 | React/Vite/TanStack + FastAPI custom orchestration | Familiar frontend, Python Docling ecosystem; transparent RAG pipeline without unnecessary framework. |
| 03 | Separate CPU Docling worker | Isolate heavy ingestion from chat; async queue scales independently; no GPU dependency. |
| 04 | Cloud Tasks over Pub/Sub | Explicit HTTP job dispatch, throttling/retry and OIDC; delivery at least once, needs idempotency/reconciliation. |
| 05 | GCS + Firestore + Qdrant | Source bytes, durable app state, derived search index separated; no cross-service atomic transaction. |
| 06 | HybridChunker with contextualized text | Preserve structure; compare fixed-size baseline, retain raw text/provenance. |
| 07 | Gemini 768-d dense + FastEmbed BM25 + RRF | Semantic and lexical retrieval; verify embedding task types/IDF/tokenization; full reindex for embedding space change. |
| 08 | Dedicated OpenRouter Nemotron rerank; off/always/auto | Scores text pairs, no vector inputs or generation prompt; verify endpoint and free model; RRF fallback. Auto only after evaluation. |
| 09 | OpenRouter primary, Gemini fallback optional | One-time credit option vs subscription, model flexibility and paid upgrade; quota/provider instability, explicit free allowlist. No 9Router/LiteLLM/self-hosted model dependency. Cloudflare/Groq not required. |
| 10 | Session-scoped Firestore memory, bounded history then batched compaction | No full-history prompts or per-turn resummary; summary drift and additional calls measured. No Redis/vector chat/cross-session. |
| 11 | Immutable version + active pointer and tombstone | Zero-downtime replacement, idempotent cleanup; authoritative state prevents stale evidence, not distributed transaction. |
| 12 | Citation snapshots independent of vectors | Historical provenance without stale URLs; deleted source unavailable, history retained until separate deletion. |
| 13 | Docker Compose + Cloud Run | Local portability, scale-to-zero and managed runtime; local queue not production durable. |
| 14 | GHCR desired; public GHCR direct Cloud Run support verified; final deployment path pending Phase 9 review | Official docs checked 2026-11-29 explicitly support public GHCR images directly. AR is optional for that path; private GHCR requires an AR remote repository. This supersedes the prior AR-default compatibility assumption; no publication/deployment has been performed. |
| 15 | ADC locally, IAM/Secret Manager cloud, WIF CI | No long-lived credentials in images/repo; verify permissions and provider data handling. |
| 16 | Mock load + bounded real provider tests | Isolate infrastructure scaling without exhausting free quotas; do not infer upstream capacity from mock. |
| 17 | No Kaggle/GPU benchmark | Premature optimization; measure actual CPU Docling bottleneck first. GPU future only with evidence and consent. |
| 18 | Basic abuse controls from P0 | Shared counters, private worker, quota reservations, strict ownership, free-only routing. |

## Verification gates (open)
- OpenRouter free credit eligibility, RPM/RPD, fees/expiry, rerank quota accounting, exact model ID and endpoint schema, routing/privacy/terms; validate pinned rewrite/generation/summary model streaming and output constraints.
- Gemini model, embedding dimensionality/task types, normalization, free/paid quotas and data policies. Verify fallback before enabling; no automatic paid fallback.
- Qdrant free tier, sparse encoder/IDF compatibility, API and filter performance; Docling CPU image RAM, OCR language/format support, HybridChunker tokenizer and page provenance.
- Cloud Run registry path, supported region/location, costs including AR storage and egress, Cloud Tasks deadlines/retry policy, Firebase/Firestore setup, GCS retention/soft-delete. No zero-cost guarantees.
- Tune auto reranking and memory thresholds after held-out evaluation; initial values not benchmark-derived. Verify total token budgets incl. formatting/reasoning.

When a gate closes, append date, official source, tested configuration, evidence, outcome and impact. If unsupported, retain safe baseline and request approval for materially different alternatives.

## Phase 1 implementation decisions — 2026-11-29

- **ADR 19 — Small initialization boundary.** One root Python 3.12 uv project/lock, separate `backend` and `worker` modules/images, and a shared settings module. This avoids three Python package manifests before there are different dependencies. Worker-only Docling dependencies will be scoped when ingestion is implemented; no parser/model downloads now. Node 24 is used for frontend checks/builds. No changes to the final service topology or P0/P1 scope.
- **ADR 20 — Fail closed while infrastructure is absent.** Phase 1 accepts only local environment/queue, mock AI, paid models disabled and fallback disabled. Five active settings are validated; reserved provider/quota/token settings are not yet consumed. Invalid configuration fails startup with a safe message. Real provider SDKs, credentials, job queue/adapters and persistent data are absent. Compose injects safe values explicitly, not the root `.env`. This is a temporary initialization boundary, not a completed free-model allowlist or quota implementation.
- **ADR 21 — Operational health and same-origin frontend.** API and internal worker expose `/healthz` outside `/api/v1`; this resolves the API table's ambiguous base-prefix wording. Vite and Nginx proxy only `/healthz` in this phase; no CORS or Vite environment loading from the server root is needed. API/frontend bind to loopback; worker has no host port. Future REST/SSE proxying and approved cloud origin configuration remain Phase 6/9 work.
- **Tooling verification.** uv 0.13.0 resolved dependencies; images install with `uv sync --locked --no-dev --no-install-project`, and frontend uses `npm ci`. [uv lock/sync](https://docs.astral.sh/uv/concepts/projects/sync/) and [Docker guide](https://docs.astral.sh/uv/guides/integration/docker/) checked on 2026-11-29. Tests use FastAPI TestClient and installed Starlette 1.10.0's preferred `httpx2` dependency; its deprecated `httpx` compatibility path was removed from our dev requirements.
- **Dependency correction.** The first frontend install selected an older Vitest 3 range and ESLint 9. npm audit reported Vitest/mocker/tinypool advisories and ESLint 9 was deprecated. Updated to Vitest 5.1.2 and ESLint 10.16.0, with compatible peer dependencies. Final install audit: zero reported vulnerabilities; no `audit fix --force` or broad dependency upgrade. Official [Vitest migration guide](https://vitest.dev/guide/migration/) and [ESLint 10 migration guide](https://eslint.org/docs/latest/use/migrate-to-10.0.0) checked on 2026-11-29. This audit is not a full security review.
- **Local prerequisite findings.** Git already existed on `main` with an initial commit and local documentation changes; reused without reset/staging/commit. PATH npm shim was broken; the installed npm CLI worked directly. PATH Python was MSYS and incompatible with uv; selected installed CPython 3.12.4. Docker's engine initially was stopped and subsequently responded; all validation remained local. No global Node/npm/Python settings were changed.
- **External gates stay open.** Model IDs, capabilities, quotas, pricing/privacy/terms, Qdrant/BM25, Docling/OCR and Cloud Run registry compatibility remain unverified proposals. No inference or provisioning was performed. Verify and date official evidence during approved Phase 2/9 setup before enabling them. Base image tags are suitable for a local skeleton; deployment digest pinning and image/security review remain Phase 9.

## Phase 2 evidence and setup boundary — 2026-11-29

- **ADR 25 — Bounded host-side verification and tested free-model baseline.** The user completed resource setup and authorized step 9's synthetic smoke tests. All resource/Firebase checks, scoped IAM, GCS/Firestore roundtrips, Gemini 768-dimensional document/query embeddings, FastEmbed BM25/Qdrant IDF/RRF/owner-version filters, Nemotron rerank, and Nemotron chat streaming/rewrite/summary passed. Selected `nvidia/nemotron-3.5-super-vl:free` for the three chat roles after Gemma candidates returned 429; no quality ranking or permanent availability claim. Chat requests disable reasoning, cap output at 64 during tests, disallow provider fallback and cap token prices at zero. Pinned IDs do not enable the mock-only application. FastEmbed 0.9.1 is isolated in dependency group `setup`, not runtime images; BM25 stemming/stopwords disabled for both languages, Qdrant supplies IDF once. User's IDR50,000 monthly alert is project-scoped, not a cap. Existing project-wide Storage/Enqueuer/actAs permissions for the new service accounts were narrowed only after verifying scoped replacements. IAM and Budget APIs enabled for checks; no billing links, purchases, public deployment or paid inference. Full results, official sources, delayed request-counter observations, synthetic cleanup and deferred production gates: [PHASE_2_VERIFICATION](PHASE_2_VERIFICATION.md).

- **ADR 24 — Separate unbilled Gemini project from billed infrastructure.** User accepted this split and replaced the local key. Infrastructure/ADC remain in `rag-demo-516105`; Gemini uses user-reported project `gen-lang-client-0365403852`. Read-only CLI confirms the latter ACTIVE with billingEnabled=false. User reports Free tier and 100 RPM / 30,000 TPM / 1,000 RPD. Fresh model metadata GET with the current local key passed (HTTP 200, expected model, embedContent, 2,048 input tokens); metadata cannot independently establish key ownership, dashboard tier, quotas or inference access. Local quota values match the new report, infrastructure ID is unchanged, and mock-only guards passed. Original single-project Free-tier evidence below is historical, superseded after the screenshot showed Paid 1 on that project. The split adds one project to manage but no runtime service, dependency or unused project-ID setting. Sources checked 2026-11-29: [Gemini keys/projects](https://aistudio.google.com/docs/api-key#google-cloud-projects), [billing](https://aistudio.google.com/docs/billing), [embedding model](https://aistudio.google.com/docs/models/gemini-embedding-001). No inference, billing mutation or cloud provisioning by the agent; Phase 2 remains incomplete.

- User authorized Phase 2 and reported the already-completed OpenRouter top-up. This does not authorize paid inference, another purchase, GCP billing activation, chargeable provisioning, or public deploy. GCP project `rag-demo-516105` and Gemini project association are user-provided, not authenticated inventory results.
- **ADR 22 — Verify account metadata before enabling providers.** Added a local GET-only OpenRouter checker, separate from API/worker. It accepts the official origin only, disables redirects/proxy inheritance, has a finite timeout/no retries, and projects a validated metadata allowlist. Errors omit provider bodies, keys and account labels. Unknown quota remains unknown; no quota increase is inferred from synthetic fixtures or top-up alone. Existing application mode remains mock with paid models/fallback disabled. No new dependency/service was added.
- Official documentation supports the proposed OpenRouter rerank endpoint/model and Gemini embedding configuration. Recorded dated sources, dimensions/task types, input limit, lifecycle, provider data-use notices and Qdrant Free/inactivity terms in [PHASE_2_SETUP](PHASE_2_SETUP.md). The old OpenRouter `create-rerank` documentation URL returned 404; the current index points to `submit-a-rerank-request`. This changes the reference URL, not the API path. No model ID, embedding space, or service topology was changed.
- Published contracts are distinct from live account verification: pinned chat model, actual provider/model access, Gemini quotas, rerank quota accounting/document limits, BM25/IDF compatibility, GCP IAM and registry/deploy checks remain open. Free-provider smoke tests must use synthetic/public text after bounded scope/terms are confirmed.
- The same GCP project holds the Gemini key. Before future billing linkage, reassess API tier/cost rather than assume free API behavior is unchanged. Cloud service creation needs a concrete approved plan; while pending, local mock/emulator integration remains a possible path, not an already-implemented adapter.
- Verification: 25 mocked Python tests and lint/format/type checks passed. Two pytest Windows temporary-directory cleanup warnings were observed. No real provider inference or cloud resource operation was run.

### Authenticated metadata results — 2026-11-29

- OpenRouter `GET /api/v1/key` succeeded through the checked helper. Effective daily free limit was 1,000; local RPD configuration now matches this observed account value. Retained 50 RPD in the generic template for new unverified accounts. Key spending-cap metadata is not account balance. No application quota enforcement is claimed yet.
- Gemini model metadata GET succeeded with the locally supplied key; model name, `embedContent` support and 2,048 input-token limit confirmed. No dimensions/vector output, RPM/TPM/RPD or billing tier were established by this GET. Current 768-dimensional design remains unchanged; actual quota/tier must still be read in AI Studio.
- OpenRouter authenticated all-modalities catalog succeeded and included the proposed reranker and free text candidates. No chat model was pinned, no privacy preference was changed, and no inference/streaming/rerank request was made. Candidate metadata and official API sources are recorded in [PHASE_2_SETUP](PHASE_2_SETUP.md).
- Gemini quota evidence added on 2026-11-29: user reports AI Studio Free tier, 100 RPM, 30,000 TPM and 1,000 RPD for the selected embedding model. Recorded in local .env with read-back verification. Treat these as project-level upstream limits, not measured performance or per-key allocations; application enforcement remains future work. No inference or billing change was made.
- Qdrant metadata check on 2026-11-29: authenticated root/health/collection-list GETs passed (HTTP 200), version 1.20.2, zero collections. User reports cluster `rag-demo-dev` on GCP Sydney. The database APIs did not independently verify its name, plan or region; no collection/vector/document writes were made. Refer to [Qdrant collection metadata](https://api.qdrant.tech/api-reference/collections/get-collections) and [health endpoint](https://api.qdrant.tech/api-reference/service/healthz). BM25/IDF/schema compatibility remains open.
- **Region variance — pending decision, no configuration change:** Qdrant Sydney differs from the initial `us-central1` GCP plan. Do not silently move GCS/Firestore/Cloud Run to Sydney: first review US-only GCS Free Tier eligibility against cross-region latency/egress, then obtain the provisioning/cost decision. Kept local `GCP_REGION=us-central1`; no region-dependent resource has been provisioned by the agent.
- GCP access evidence, 2026-11-29: Cloud SDK 594.0.1 and CLI project read verified ACTIVE with billingEnabled=false. ADC refresh failed because application-default credentials were absent; CLI login does not establish application ADC readiness. Enabled APIs were inspected only. No billing/service/IAM mutation occurred. Added separate local ADC login instructions to the Phase 2 guide.
- Region recommendation remains conditional: a Free GCP US Qdrant placement, preferably matching `us-central1`, fits the current US application/storage plan; Free package region availability is not proven by generic documentation. User was asked for dashboard choices. No paid upgrade, cluster deletion/recreation or region change has been performed. Same-region placement alone is not a claim of zero egress or measured performance.
- **ADR 23 — Align current Qdrant endpoint with Iowa plan.** User reported selecting Iowa and replaced endpoint/key. Authenticated recheck shows a GCP us-central1 hostname, Qdrant 1.20.2, healthy responses and zero collections. The user performed the external cluster change; the agent did no migration/deletion or writes. Existing `GCP_REGION=us-central1` remains appropriate for the proposed application/storage region. Old Sydney cluster state/Free billing plan is outside database-API verification.
- ADC readiness rechecked after user login: refresh passed, credential file present and quota project matches `rag-demo-516105`; project ACTIVE and billingEnabled=false. Secrets/tokens were not printed. This closes the missing-login blocker, not service-specific IAM or end-to-end access tests.
- Prepared [GCP_RESOURCE_PLAN](GCP_RESOURCE_PLAN.md) with concrete resource names/configuration, retention, intended IAM, official command contracts, conditional cost assumptions and teardown. Proposed US$5/month alert is not a hard cap. Approval is still required before linking billing or provisioning; paid Gemini inference stays outside that consent and must be reassessed if project tier changes.
- Billing clarification checked 2026-11-29: the proposed US$5 budget is alerts-only. Official [spend-cap documentation](https://docs.cloud.google.com/billing/docs/how-to/budgets-spend-caps) now lists eligible individual services (Gemini API, Agent Platform, Cloud Run/functions), with delayed enforcement and possible overage/fixed costs. It does not list GCS/Firestore/Tasks and cannot guarantee a US$5 maximum for this entire stack. No blanket claim that GCP has no spend-cap feature is intended; no cap or billing configuration was applied.
- Latest billing-account association check on 2026-11-29 found an existing open user account with RAG and another billing-enabled project attached. This supersedes earlier billingEnabled=false observations; the agent performed only reads. Reuse/optional display-name rename is supported by the official [account modification guide](https://docs.cloud.google.com/billing/docs/how-to/modify-billing-account); it does not detach old projects or erase their charges. Project-specific budget scoping and actual Gemini tier must be reviewed. No new-account payment, rename, linkage or provisioning was performed or inferred as approved from this question.
