# Phase 2 — guided infrastructure setup

Status: COMPLETE for the approved development smoke-test path, 2026-11-29; Phase 3 requires user approval and has not started. Runtime API/worker remain mock-only. See [PHASE_2_VERIFICATION](PHASE_2_VERIFICATION.md) for actual resource/provider checks, IAM corrections, cleanup and limitations. Historical observations below are retained with their original scope.

## Confirmed starting state

| Item | Evidence / status |
|---|---|
| OpenRouter | Authenticated `GET /key` passed; free-model daily limit 1,000, with 1,000 remaining at check time |
| GCP | User-created resources verified; GCS/Firestore roundtrips and cleanup passed; IAM scopes corrected; monthly IDR50,000 project-only alert verified |
| Gemini | Separate unbilled project; metadata and 768-dimensional retrieval document/query embedding smoke passed; reported Free quotas 100 RPM / 30,000 TPM / 1,000 RPD |
| Qdrant Cloud | Iowa; dense, BM25/IDF, RRF, owner and obsolete-version exclusion passed; test collections deleted, zero collections remain |
| Local .env | User populated OpenRouter/Gemini keys locally; project ID and verified OpenRouter 1,000 RPD saved |
| Local tools | uv/Python/Docker available; Google Cloud SDK 594.0.1 installed (used explicit SDK path); Firebase CLI not yet verified |

Keys must be entered locally, not in chat. No billing activation, resource creation, deployment or inference follows automatically from the reported top-up. Never print complete .env files, credential headers, raw provider errors or document data.

## 1. OpenRouter account verification — passed

1. Open [API keys](https://openrouter.ai/settings/keys), create a dedicated `rag-demo-dev` key if needed, and keep it private. No additional credit purchase is needed for this step.
2. Fill `OPENROUTER_API_KEY` in the existing root `.env`. Fill `GEMINI_API_KEY` locally as well. Do not replace/commit .env. Keep `AI_PROVIDER_MODE=mock`, `ALLOW_PAID_MODELS=false`, `LLM_FALLBACK_ENABLED=false`, and `RERANK_MODE=off`.
3. From the repository root, run:

   ```powershell
   uv run --locked python -m scripts.check_openrouter
   ```

   The helper performs only `GET https://openrouter.ai/api/v1/key`. It does no inference or provisioning. It validates the official base URL, disables redirects/proxy inheritance, uses a 15-second timeout and no retry, and prints only selected metadata fields. It uses the existing development HTTP dependency; no new dependency was added.

4. Read `free_model_daily_requests.limit`. Current published policy lists 20 RPM and 1,000 free-variant requests/day after a qualifying US$10 purchase. Do not infer entitlement solely from `is_free_tier=false`; an absent daily counter remains unknown. The deprecated `rate_limit` object is ignored. `limit`/`limit_remaining` concern the key spending cap, not necessarily account balance; `usage_daily` is spending, not request count.
5. Local `.env` now records the verified 1,000 RPD. The shared template keeps 50 RPD for an unverified new account. Application-wide provider counters are not implemented yet. Verify rerank accounting independently; a quota is a ceiling, not a test target.

Acceptance: successful authenticated metadata GET with safe output and actual account quota recorded. Synthetic tests do not prove account entitlement.

Observed on 2026-11-29: command exited 0, authenticated metadata succeeded, free daily counter was 0 used / 1,000 allowed / 1,000 remaining. Key spending-cap fields are not account balance. No inference was made, and raw key/account-label data was not stored in documentation.

## 2. Provider configuration and Gemini

- Live catalog and bounded smoke tests selected `nvidia/nemotron-3.5-super-vl:free` for generation/rewrite/summary. Streaming, rewrite and summary passed; local `.env` and template use this explicit ID. Reasoning is disabled in the test requests, application token budgets are unchanged, paid/fallback guards stay off. The two Gemma candidates returned 429 and were not pinned. This is compatibility evidence, not a quality comparison.
- `POST /api/v1/rerank` with `nvidia/nemotron-3.5-rerank-8b:free` passed a bounded two-document smoke check with valid response indexes/scores. The provider warns against confidential/personal inputs and describes logging/data use. Per-endpoint throughput/document maxima were not stress-tested, and immediate quota counters lagged. Keep application reranking off until its product adapter/quotas are implemented; use synthetic/public inputs only.
- In [AI Studio rate limits](https://aistudio.google.com/rate-limit), select Gemini project `gen-lang-client-0365403852` and record embedding RPM/TPM/RPD and tier. Keep baseline `gemini-embedding-001`, 768 dimensions, RETRIEVAL_DOCUMENT/RETRIEVAL_QUERY; normalize non-3072-dimensional vectors consistently. Validate contextualized chunks against the model's 2,048-token input limit. No embedding-space upgrade is needed merely because a newer model exists.
- Published earliest shutdown for `gemini-embedding-001`: 2028-05-14. Recheck before product rollout. Free-tier pricing/data-use terms differ from paid use; tests use public/synthetic inputs. Keep the Gemini project unbilled; any future billing linkage requires tier/cost reassessment. Infrastructure remains in `rag-demo-516105`. A bounded document/query embedding smoke check has now passed; see the verification report.

Authenticated metadata observations (2026-11-29):

- Gemini `GET /v1beta/models/gemini-embedding-001`: HTTP 200, expected model name and `embedContent` method confirmed; input token limit 2,048. The metadata output-token field is not embedding dimensionality. No embedding vector was requested. This check does not expose the project ID or establish quota/billing tier; project association remains user-reported.
- OpenRouter `GET /api/v1/models/user?output_modalities=all`: HTTP 200. Account catalog includes the proposed Nemotron reranker (32,768 context, zero prompt/completion metadata pricing) and text candidates `google/gemma-4-26b-a4b-it:free` / `google/gemma-4-31b-it:free` (262,144 context, max_tokens/response_format listed, zero prompt/completion metadata pricing). Candidates are not pinned or quality-ranked; actual streaming/rerank execution is still untested. Decisions/speech/embedding models in the all-modalities catalog must not be treated as chat models.

Only allowlisted public model fields were inspected; no catalog response or private model preferences were saved. Official contracts: [Gemini model metadata](https://aistudio.google.com/api-reference/models), [OpenRouter model catalog](https://openrouter.ai/docs/api_reference/models).

Historical AI Studio quota report from the user, 2026-11-29: the original `rag-demo-516105` key initially used **Free** tier with **100 RPM, 30,000 TPM, 1,000 RPD**. After billing linkage, the user's screenshot showed Paid 1 / Prepay / zero balance; the original Free report no longer established that project's current tier.

**Separate Gemini project accepted and checked — 2026-11-29:** the user created/reported `gen-lang-client-0365403852`, replaced only the local `GEMINI_API_KEY`, and reports **Free** tier with **100 RPM, 30,000 TPM, 1,000 RPD** for `gemini-embedding-001`. Read-only CLI checks independently confirm this project ACTIVE and billingEnabled=false. A fresh GET using the key now in `.env` returned HTTP 200, the expected model, `embedContent` support and inputTokenLimit=2048. The GET does not reveal which project owns the key; that association and the dashboard tier/quotas are user-reported. Local quota values match the new report; no `.env` rewrite was needed. `GCP_PROJECT_ID` remains `rag-demo-516105`; runtime mock/paid/fallback guards passed and `.env` remains gitignored. No embedding vector, provider inference, project creation or billing mutation was performed by the agent.

The split uses the same application: ADC/service identities address infrastructure in `rag-demo-516105`; the Gemini key belongs to the separate unbilled project. No additional runtime setting or service is required merely to record that project ID. Rechecked official [key/project association](https://aistudio.google.com/docs/api-key#google-cloud-projects), [billing rules](https://aistudio.google.com/docs/billing) and [model specification](https://aistudio.google.com/docs/models/gemini-embedding-001). Quotas are shared at project scope, not multiplied by keys; actual embedding dimensions/normalization, enforcement and bounded synthetic inference remain pending.

## 3. Qdrant Cloud — connection verified, schema test pending

Follow the [create-cluster guide](https://qdrant.tech/documentation/cloud/create-cluster/): Clusters → Create → **Free**, choose an available provider/region, review zero pricing, then create only after the user-guided external-resource step is approved. Do not select Standard/paid resources.

Published Free configuration: 1 GB RAM, 0.5 vCPU, 4 GB disk, one node; region choices are limited. Unused clusters suspend after one week and may be deleted after four inactive weeks if not reactivated. It is a prototyping index, not authoritative storage or an SLA.

Save the cluster HTTPS URL and scoped database API key in local `QDRANT_URL`/`QDRANT_API_KEY`. A cloud-management key is not the application database key. The existing `http://qdrant:6333` template value is a reserved Compose hostname; current Compose does not run Qdrant.

In the cluster detail page, use **API Keys → Create**, name it `rag-demo-dev`, and choose a database key with manage/write permission for the selected development cluster so the later isolated schema test can create its test collection. Keep the default finite expiry unless another expiry is deliberately chosen. Narrow access to the application collections once they exist. Save the secret locally when displayed; it is shown only once. See [database authentication](https://qdrant.tech/documentation/cloud/authentication/). Do not create collections or insert documents yet; first verify connection/version and BM25/IDF schema compatibility.

Observed on 2026-11-29: user reports cluster `rag-demo-dev`, GCP Sydney (`australia-southeast1`), with endpoint/key saved locally. Three authenticated read-only GETs passed: `/` HTTP 200 with server version **1.20.2**, `/healthz` HTTP 200, `/collections` HTTP 200 with **0 collections**. The checker required HTTPS on a Qdrant Cloud hostname and rejected embedded credentials, paths/query strings and unexpected ports; redirects/proxy inheritance were disabled and no key/endpoint/collection names were logged. These database APIs do not independently establish the cluster's display name, provider/region or Free billing plan. Confirm Free in the dashboard before a later write test.

Acceptance is partial: authentication, health, version and collection metadata read passed; isolated synthetic dense/sparse schema test and FastEmbed BM25/IDF compatibility are still pending. No collection, vector or document was created, altered or deleted.

**Region decision to resolve before GCP provisioning:** Qdrant's user-selected Sydney region differs from the proposed `us-central1` application/storage region. Keep existing `GCP_REGION=us-central1` for now; no automatic region migration. GCS Free Tier eligibility is restricted to specified US regions, so moving GCS to Sydney changes the allowance/cost assumptions. Retaining US services with Sydney Qdrant introduces a cross-region path whose latency and egress must be reviewed/measured. Firestore location must be decided before creation. See [GCP region mapping](https://docs.cloud.google.com/run/docs/locations) and the existing free-allowance source.

The user reported Free GCP options North Virginia and Iowa, selected Iowa, and replaced the local endpoint/key. Recheck on 2026-11-29: hostname indicates GCP `us-central1`; root, health and collections GETs all returned HTTP 200, server **1.20.2**, **0 collections**. This resolves the current endpoint's Sydney-versus-US placement mismatch; `GCP_REGION` was already `us-central1`. User-created cluster name/Free plan and old Sydney cluster cleanup are not independently attested by these database GETs. No agent migration, cluster deletion or data write occurred. No zero-egress or performance guarantee follows from the location match.

## 4. GCP access and service plan

Install [Google Cloud CLI for Windows](https://docs.cloud.google.com/sdk/docs/install-sdk#windows) when ready. Local installation does not authorize the quickstart's billing or cloud provisioning steps. Then authenticate with local user credentials/ADC, never a repository service-account JSON key:

```powershell
gcloud version
gcloud auth login
gcloud auth application-default login
gcloud projects describe rag-demo-516105 --format="value(projectId)"
gcloud billing projects describe rag-demo-516105 --format="value(billingEnabled)"
```

These commands create no cloud resources; login saves credentials outside this repository. CLI login and ADC are separate. Quota-project/service permissions still need verification. Do not print tokens or credential files.

Read-only checks on 2026-11-29: SDK **594.0.1** installed; active CLI login can read project **ACTIVE** and **billingEnabled=false**. Enabled-service inventory was read without enabling any API: Storage and Generative Language are present; required Firestore/Firebase Auth/Cloud Tasks/Cloud Run/Artifact Registry/Secret Manager setup remains pending. The SDK is installed under `%LOCALAPPDATA%\Google\Cloud SDK\google-cloud-sdk\bin`; the agent's inherited PATH did not find it, so checks used its explicit path without editing global PATH.

**Resolved access blocker:** initial ADC check found no local application-default credentials. The user completed the separate login below. Recheck on 2026-11-29: ADC file present, token refresh passed with credential output suppressed, and quota project matches `rag-demo-516105`. CLI project read still reports ACTIVE and billingEnabled=false. Service-specific IAM and service-account runtime access are not established by these checks.

```powershell
gcloud auth application-default login --project=rag-demo-516105
```

If that terminal cannot find gcloud, use:

```powershell
& "$env:LOCALAPPDATA\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd" auth application-default login --project=rag-demo-516105
```

This historical local auth step did not activate billing or create cloud resources. The user later completed [GCP_RESOURCE_PLAN.md](GCP_RESOURCE_PLAN.md); authenticated resource configuration and GCS/Firestore ADC roundtrips now pass. See the verification report for actual IAM scope corrections and retention. Further provisioning and paid/public actions still require separate approval.

Proposed service configuration remains `us-central1`, private GCS originals/artifacts, Firestore Native metadata/jobs/chat, Firebase Auth and Cloud Tasks. GCS allowances apply only in eligible US regions and within usage caps. Decide Firestore location before creation; review GCS retention/soft delete explicitly. API/worker/task-invoker identities need scoped service roles, never runtime Owner/Editor. Worker target/OIDC delivery verification depends on Phase 9's private deployment; do not deploy early just to complete setup.

## 5. Cost and teardown gate before GCP provisioning

| Component | Costs to review | Teardown to explain before approval |
|---|---|---|
| GCS | Storage, operations, transfer, retained deleted bytes | Remove approved test objects/bucket; retention may delay removal |
| Firestore | Operations, storage and egress beyond allowances | Remove approved test data/subcollections; review backups |
| Cloud Tasks | Operations beyond allowances | Pause dispatch, reconcile jobs, remove test queue |
| Cloud Run / registry / secrets | Compute, image storage/transfer, secret access | Phase 9: stop services and clean approved revisions/images/secrets |
| Gemini in billed project | API tier/model charges and limits | Stop inference, revoke unused keys and verify billing/tier |

The user has completed the documented resource setup and approved the bounded development smoke-test path. Their actual IDR50,000/month project-only alert was verified; alerts are not spending caps. No emulator parity is claimed. New chargeable provisioning, billing changes and deployment still require approval with concrete costs and teardown.

## Remaining acceptance gates

- [x] OpenRouter real metadata check and effective quota recorded.
- [x] Pinned free chat model; bounded streaming/rewrite/summary and rerank smoke checks passed. Quota counter lag and unstress-tested endpoint limits documented.
- [x] Gemini availability via metadata GET; tier and quotas supplied from AI Studio by the user (no inference test yet).
- [x] Qdrant dense/BM25/IDF/RRF compatibility and synthetic owner/version filters.
- [x] User-created GCP resources, ADC roundtrips, least-privilege scope correction and retention verified.
- [x] Local/mock integration tests and safety checks passed; production identity/deployment behavior explicitly deferred.
- [x] Phase 2 verification report prepared; await user approval before Phase 3.

## Official evidence checked on 2026-11-29

- [OpenRouter free models](https://openrouter.ai/collections/free-models/), [key metadata/limits](https://openrouter.ai/docs/api_reference/limits), [rerank contract](https://openrouter.ai/docs/api/api-reference/rerank/submit-a-rerank-request), [reranker price/provider notice](https://openrouter.ai/nvidia/nemotron-3.5-rerank-8b:free).
- [Gemini embeddings](https://aistudio.google.com/docs/embeddings), [lifecycle](https://aistudio.google.com/docs/deprecations), [rate limits](https://aistudio.google.com/docs/rate-limits), [pricing](https://aistudio.google.com/docs/pricing).
- [Qdrant cluster configuration/inactivity](https://qdrant.tech/documentation/cloud/create-cluster/).
- [GCP allowances](https://docs.cloud.google.com/free/docs/free-cloud-features), [ADC](https://docs.cloud.google.com/docs/authentication/set-up-adc-local-dev-environment), [bucket creation](https://docs.cloud.google.com/storage/docs/creating-buckets), [soft delete](https://docs.cloud.google.com/storage/docs/soft-delete), [Firestore setup](https://firebase.google.com/docs/firestore/quickstart), [queue settings](https://docs.cloud.google.com/tasks/docs/configuring-queues).

Published documentation is not proof of this account's live access or measured performance.

## Historical existing billing account update — 2026-11-29

During the user's question about reusing/renaming an existing Cloud Billing account, read-only checks found that account open, with two linked billing-enabled projects including `rag-demo-516105`. This supersedes the earlier billingEnabled=false snapshot. No billing ID, other project name or payment details are recorded here. The agent did not create/rename/link an account, make a prepayment or provision resources. Resource/IAM provisioning and budget creation remain unapproved.

Reuse of an existing account is supported; changing its display name does not remove linked projects or their usage. A RAG budget must be scoped to the RAG project rather than assume the account is dedicated. Current project billing linkage also means AI Studio tier/pricing needs reassessment before any inference; runtime remains mock-only. See [account rename/link semantics](https://docs.cloud.google.com/billing/docs/how-to/modify-billing-account) and [prepayment policy](https://docs.cloud.google.com/billing/docs/how-to/payment-methods). The screenshot's one-time IDR500,000 prepayment pertains to the new-account flow, not a monthly US$5 budget. Unused prepayment is refundable at closure under the documented terms; no payment was made by the agent.
