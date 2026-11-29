# Phase 2 verification — 2026-11-29

Phase 2 infrastructure and bounded development smoke checks passed. Phase 3 has not started and requires the user's approval. This is setup compatibility evidence, not a production security review, RAG evaluation or throughput benchmark.

## Authorization and scope

The user completed the guided resource setup, reported a monthly IDR50,000 alert named `rag-50rb-alert`, populated local configuration, and explicitly requested review and execution of step 9 (the Phase 2 tests, not Phase 9 deployment). Only synthetic text/data was used. No billing activation, credit purchase, paid inference, public image publication or deployment occurred.

The agent enabled `iam.googleapis.com` to inspect service identities and `billingbudgets.googleapis.com` to read the existing alert. Existing user-created resources were reused. Budget amount/scope were not modified.

## Verified infrastructure

| Check | Result |
|---|---|
| Budget | `rag-50rb-alert` exists; monthly, IDR50,000; filter selects only RAG; three threshold rules. An alert is not an automatic stop. |
| GCS | Iowa, Standard, uniform access, enforced public access prevention, 7-day soft delete; versioning/Autoclass off, no retention lock. |
| Firestore | `(default)`, Standard Native, Iowa, PITR off; exact published rules deny all direct client reads/writes. |
| Firebase | Google sign-in enabled; localhost authorized; local web app/project/key/auth-domain configuration matches the registered web app. No user account or login session was created. |
| Cloud Tasks | `rag-ingestion-dev`, Iowa, PAUSED, 1 dispatch/s, concurrency 2, four total attempts, 5–60-second backoff. No task dispatched. |
| Service identities | API/worker/invoker exist, enabled, without runtime Owner/Editor grants. |
| IAM scopes | Storage Object User on the document bucket for API/worker; Datastore User on infrastructure project; API Enqueuer on the queue; API Service Account User on task-invoker identity only. |

Initially Storage, Enqueuer and Service Account User permissions had project-wide grants. Added and verified the intended bucket/identity grants before removing four redundant unconditional project grants for these new service accounts. Other principals, role bindings and resources were preserved. A subsequent full preflight returned true for every check.

## Live smoke results and cleanup

- **GCS:** uploaded a tiny `_phase2_smoke/<nonce>.txt` with create-only generation precondition, read identical bytes, deleted that generation conditionally, and confirmed the live object is absent. Seven-day soft delete can retain the deleted bytes; this was not a purge.
- **Firestore:** created one uniquely named `_phase2_smoke/<nonce>` document, read exact fields, deleted with update-time precondition, confirmed absent.
- **Gemini:** two requests, two synthetic retrieval-document embeddings plus one retrieval-query embedding; all 768-dimensional, finite, nonzero, consistently L2-normalized. The Gemini project was checked unbilled before inference. Only synthetic vectors are cached under gitignored `.cache/` to avoid repeating provider calls.
- **Qdrant/FastEmbed:** FastEmbed 0.9.1, `Qdrant/bm25`, Qdrant-side IDF exactly once. Tested dense search, sparse search and RRF with payload indexes. Final fixture includes another owner and an obsolete version; both are excluded. Only nonce-prefixed test collections were created, then deleted. The application collection was not created or altered.
- **Rerank:** one successful `nvidia/nemotron-3.5-rerank-8b:free` request with two short documents. Response indexes were unique/in range, relevant document ranked first, scores finite.
- **Chat:** `google/gemma-4-26b-a4b-it:free` and `google/gemma-4-31b-it:free` returned HTTP 429 during setup; one earlier chat attempt also failed before improved diagnostics. `nvidia/nemotron-3.5-super-vl:free` passed one complete SSE stream, one rewrite and one summary request. No automatic retry, model fallback or paid alternative. Request maximum 64 output tokens, reasoning disabled, provider fallback disabled, zero prompt/completion price cap, and catalog prices validated before requests.

The tested Nemotron chat ID is pinned for all three roles in local `.env` and `.env.example`; it is a compatibility baseline, not a quality ranking. Its larger advertised context does not change the PRD's application token budgets. The service supports multimodal inputs but this PoC sends text only. The free endpoint warns against confidential/personal inputs and describes NVIDIA logging/data use; continue using synthetic/public data.

Free-request metadata did not update synchronously around individual requests (rerank 0→0, chat 1→1 at immediate reads). Do not infer that reranking is unmetered or derive per-endpoint limits from these observations. Upstream rate limits and availability can change; reserve every call conservatively when application quotas are implemented. Maximum provider document counts/rate throughput were not stress-tested.

Later read-only metadata settled at **4/1,000 used, 996 remaining**, with key usage_daily **US$0**. Cleanup verification found zero live GCS smoke objects, zero Firestore smoke documents and zero Qdrant collections; only the tiny GCS soft-deleted fixture can remain under the configured retention. A secret scan of 52 Git-eligible files found zero matches to local key/endpoint values, without printing them.

## Local checks and reproducibility

Automated checks use HTTP MockTransport and deterministic fixtures, never real provider calls. Final check counts are recorded in ROADMAP.md. Initial Windows system-temp cleanup warnings were avoided in the final run by selecting a fresh workspace-local pytest base directory; no old user/system temp folders were deleted.

```powershell
uv sync --locked --group setup
uv run --locked --group setup ruff check backend worker shared scripts tests
uv run --locked --group setup ruff format --check backend worker shared scripts tests
uv run --locked --group setup mypy
uv run --locked --group setup pytest
uv run --locked --group setup python -m scripts.phase2_checks
```

The setup group contains FastEmbed; `uv tree --locked --no-dev` confirms it is not an application runtime dependency. Dockerfiles still install without dev/setup dependencies. API/worker application code remains mock-only; Compose still excludes local credentials.

The following are explicitly opt-in live checks and must not be placed in automated/load tests. They perform bounded cloud writes or inference and clean only their own newly created fixtures:

```powershell
uv run --locked --group setup python -m scripts.phase2_smoke --gcp
uv run --locked --group setup python -m scripts.phase2_smoke --embeddings
uv run --locked --group setup python -m scripts.phase2_smoke --qdrant
uv run --locked --group setup python -m scripts.phase2_smoke --rerank
uv run --locked --group setup python -m scripts.phase2_smoke --openrouter
```

Qdrant smoke requires the synthetic embedding cache from the embeddings step. A network interruption after an uncertain write may require reconciling nonce-prefixed test fixtures; never delete application collections or user documents as cleanup. No live calls are needed merely to run the unit suite.

## Deferred to product/deployment phases

Production storage/queue/provider adapters, shared quota enforcement, Docling ingestion, Firebase token verification/user-isolation flows, full RAG/chat, real conversation summaries and UI login are not implemented by these setup scripts. Approved development smoke tests are the selected Phase 2 acceptance path; full emulator parity was not claimed. ADC tests do not establish Cloud Run identity behavior. Authenticated task delivery, Cloud Run, cloud secrets, GHCR publication/WIF/CI deployment remain Phase 9 gates. Quality, malformed-document and load/security acceptance follow their roadmap phases.

## Official sources checked

[Gemini embedding API](https://aistudio.google.com/api-reference/embeddings), [OpenRouter rerank](https://openrouter.ai/docs/api/api-reference/rerank/submit-a-rerank-request), [Nemotron chat terms/capabilities](https://openrouter.ai/nvidia/nemotron-3.5-super-vl:free), [reasoning controls](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens), [FastEmbed BM25 source](https://github.com/qdrant/fastembed/blob/main/fastembed/sparse/bm25.py), [Qdrant IDF guidance](https://qdrant.tech/course/essentials/day-3/sparse-retrieval-demo/), [Query API](https://api.qdrant.tech/api-reference/search/query-points), [queue IAM](https://docs.cloud.google.com/tasks/docs/access-control), [queue getIamPolicy contract](https://docs.cloud.google.com/tasks/docs/reference/rest/v2/projects.locations.queues/getIamPolicy), [identity getIamPolicy contract](https://docs.cloud.google.com/iam/docs/reference/rest/v1/projects.serviceAccounts/getIamPolicy).
