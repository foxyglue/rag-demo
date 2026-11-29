# Phase 2 GCP resource plan — user setup verified

Prepared 2026-11-29 for `rag-demo-516105`. The initial plan below was not executed wholesale by the agent. The user subsequently completed resource setup and authorized bounded development tests. Current configuration, IAM scope corrections, API enablement and synthetic-fixture cleanup are verified in [PHASE_2_VERIFICATION](PHASE_2_VERIFICATION.md). This does not authorize further provisioning, paid inference or public deployment.

## Verified prerequisites

- Project ACTIVE; initial CLI snapshot had billingEnabled=false. A subsequent read-only billing-association check found it linked to the user's existing open billing account with billing enabled. The agent did not perform that linkage.
- Cloud SDK 594.0.1; CLI project access and ADC refresh passed; ADC quota project matches `rag-demo-516105`. Tokens were suppressed, not logged or saved in this repository.
- User supplied a new Qdrant endpoint after creating an Iowa cluster. Hostname indicates GCP `us-central1`; authenticated root/health/collection GETs passed, version 1.20.2, zero collections. The database API does not attest to the Free billing plan or status of the old Sydney cluster.
- OpenRouter/Gemini metadata and quota evidence is in PHASE_2_SETUP.md. All application processes remain mock-only, paid inference/fallback disabled.

## Exact proposed resources

| Resource | Proposed configuration | Purpose |
|---|---|---|
| GCS | `rag-demo-516105-documents-dev`, `us-central1`, STANDARD, uniform access, public access prevention | Private originals and parsed artifacts |
| Firestore | `(default)`, Standard edition, Native mode, regional `us-central1` | Document/job/session/quota state |
| Firebase Auth | Add Firebase to this same project; development web app; Google sign-in only initially | User login; no phone/SMS setup or Identity Platform upgrade |
| Cloud Tasks | `rag-ingestion-dev`, `us-central1`, 1 dispatch/s, max concurrent 2, max attempts 4, backoff 5–60 s; pause after creation | Prepare bounded queue; no tasks dispatched until authenticated worker exists |
| API identity | `rag-api-dev` service account | Future API runtime permissions |
| Worker identity | `rag-worker-dev` service account | Future CPU ingestion permissions |
| Task invoker | `rag-tasks-invoker-dev` service account | Future OIDC identity for private worker invocation |

Before creation, inspect names and existing project resources. Reuse only after checking compatibility and user authorization; never replace an existing bucket/database/queue or silently change its location/security. Bucket names are globally unique; a collision requires selecting a new name, not taking over an existing resource. Firestore location cannot be changed after creation and may already be constrained by another default-resource location.

Enable only missing APIs needed now: `storage.googleapis.com`, `firestore.googleapis.com`, `firebase.googleapis.com`, `identitytoolkit.googleapis.com`, `cloudtasks.googleapis.com`, `iam.googleapis.com`. Read existing service state first. Cloud Run, Artifact Registry, Secret Manager, build/publish and CI/CD resources remain Phase 9 work; no deployments or public endpoints are in this approval scope.

## Storage/privacy and retention decisions to approve

- Private GCS access through server identities; no public principals or object ACL sharing. Use immutable document/version paths from DATA_MODEL.md. Do not enable bucket object versioning merely to duplicate application versioning, Autoclass, retention locks or extra storage tiers.
- Explicit **7-day soft delete** for accidental-deletion recovery. Deleted objects may retain storage charges during that window. No automatic generic object-age deletion rule: it could destroy active versions. Application-aware obsolete/orphan cleanup belongs to the lifecycle implementation; exact retention for parsed/obsolete artifacts must be recorded there before real user documents.
- Firestore direct client rules deny access; backend checks ownership because Admin SDK bypasses rules. No PITR/backups/TTL billing features in this setup; no production data. Chat deletion must delete message subcollections and summary explicitly.
- Synthetic/public fixtures only. No secrets or private documents in logs, images, frontend or test outputs.

## Intended least-privilege grants

| Identity | Grant/scope |
|---|---|
| API + worker | `roles/storage.objectUser` on this bucket only; `roles/datastore.user` for required Firestore data access |
| API | `roles/cloudtasks.enqueuer` at narrowest supported queue scope; `roles/iam.serviceAccountUser` on the task-invoker identity for OIDC task creation |
| Task invoker | Phase 9 only: `roles/run.invoker` on the private worker service |

Verify exact operation requirements and IAM grant support before applying. No runtime Owner/Editor, downloaded service-account keys, or grant to public users. The local user ADC is for approved development; it does not validate future service-account isolation or Cloud Run invocation.

## Representative commands — reference only, user setup is complete

These examples show the original proposed flags. Resources now exist: do not paste these commands to recreate them. Future provisioning must check for existing resources and stop on errors; this is not an idempotent shell script.

```powershell
gcloud storage buckets create gs://rag-demo-516105-documents-dev --project=rag-demo-516105 --location=us-central1 --default-storage-class=STANDARD --uniform-bucket-level-access --public-access-prevention --soft-delete-duration=7d

gcloud firestore databases create --project=rag-demo-516105 --database='(default)' --edition=standard --type=firestore-native --location=us-central1

gcloud tasks queues create rag-ingestion-dev --project=rag-demo-516105 --location=us-central1 --max-concurrent-dispatches=2 --max-dispatches-per-second=1 --max-attempts=4 --min-backoff=5s --max-backoff=60s
gcloud tasks queues pause rag-ingestion-dev --project=rag-demo-516105 --location=us-central1
```

OIDC audience/target and 300-second task deadline are configured and verified when the private worker is available; no fake target URL or unauthenticated worker is used to pass a setup test.

## Cost assumptions and consent boundary

Planning workload: 100 MB synthetic storage, fewer than 1,000 GCS Class A and 5,000 Class B operations/month, at most 10,000 Firestore reads and 5,000 writes/deletes/day, and fewer than 1,000 Cloud Tasks billable operations/month. These are test-planning assumptions, not implemented metering or promises about future user activity.

Published allowances checked 2026-11-29:

- GCS: 5 GB-month regional storage in specified US regions, 5,000 Class A and 50,000 Class B operations/month; eligible network allowances have exclusions. Retained/deleted bytes and other usage sharing the allowance count too.
- Firestore: 1 GiB storage, 50,000 reads, 20,000 writes and 20,000 deletes/day, with outbound transfer allowance; confirm eligibility of the chosen database and shared project usage.
- Cloud Tasks: first 1 million billable operations/month free, then US$0.40/million. Attempts and 32-KB chunks count; the configured retry limit is not an overall monthly cap.
- With unused eligible allowances and this workload, **estimated resource usage charges are US$0**. This is conditional, not a guarantee or hard spending limit. Egress, excess operations/storage, logging, shared account/project usage and retention can cause charges. No paid compute/images/secrets are proposed in this step.

Actual user-selected budget: **IDR50,000/month**, named `rag-50rb-alert`, verified through the Budget API with scope restricted to the RAG project and three threshold rules. This supersedes the earlier US$5 proposal. It is a notification, not an automatic stop or maximum bill. Do not claim ALLOW_PAID_MODELS=false caps GCP costs: it is an application inference guard, not a cloud spending control.

**Clarification checked 2026-11-29:** enable billing by linking the project to an active Cloud Billing account; create a billing account only if the user does not already have a suitable one. An alerts-only budget can notify at chosen thresholds (for example 50%, 80%, 100%) but does not stop services. Current [spend cap budgets](https://docs.cloud.google.com/billing/docs/how-to/budgets-spend-caps) are a separate feature limited to one project and one eligible service: Gemini API, Agent Platform, Cloud Run or Cloud Run functions. GCS, Firestore and Cloud Tasks are not listed as eligible. Enforcement is not instant, in-flight usage/fixed costs can continue, and overages are billed. Therefore neither the proposed alert nor a service-specific cap guarantees a US$5 maximum for this whole project. No budget/cap/billing configuration has been created. Sources: [billing-account linkage](https://docs.cloud.google.com/billing/docs/how-to/manage-billing-account), [alerts-only budgets](https://docs.cloud.google.com/billing/docs/how-to/budgets).

**Gemini billing interaction (ADR 24, updated 2026-11-29):** the original single-project arrangement has been replaced by a separate Gemini project, `gen-lang-client-0365403852`. CLI confirms it ACTIVE with billingEnabled=false; user reports Free tier and has replaced the local key. Infrastructure remains in `rag-demo-516105` with its existing billing association. Keep Gemini unbilled for this setup and reassess tier/cost before any future linkage. Approval to provision GCS/Firestore/Tasks does **not** authorize paid Gemini inference. Metadata passed with the current key, but actual embedding inference and vector validation remain pending; see PHASE_2_SETUP.md.

The initial alternative was local mock/emulator integration while provisioning was pending. The user subsequently chose resource setup and authorized the bounded cloud development smoke path; emulator parity is not claimed.

## Teardown to review before creation

1. Pause task dispatch and stop clients; reconcile/cancel any test jobs before deleting the queue.
2. Identify only the approved development namespace/resources; preserve anything pre-existing. Export/backup anything the user wants to keep.
3. Delete approved synthetic Firestore data including subcollections; delete the development database only with explicit consent if it has no other consumers.
4. Remove approved GCS test objects/bucket; account for the seven-day retained soft-deleted bytes and any resulting residual cost. No force-delete command is run automatically.
5. Delete unused queue/identities and revoke unused keys only after checking dependencies. Qdrant cleanup is separate; do not assume the old Sydney cluster was deleted by the user.
6. Recheck billing for residual resources/usage. Do not delete the shared infrastructure project or unlink billing as a shortcut because existing services may depend on it. Gemini project/key cleanup is separate under ADR 24. Destructive cleanup needs separate explicit permission.

## Official references

[GCP allowances](https://docs.cloud.google.com/free/docs/free-cloud-features), [storage pricing](https://cloud.google.com/storage/pricing), [soft delete](https://docs.cloud.google.com/storage/docs/soft-delete), [Firestore location](https://docs.cloud.google.com/firestore/native/docs/locations), [Cloud Tasks pricing](https://cloud.google.com/tasks/pricing), [Firebase pricing](https://firebase.google.com/pricing), [Gemini tiers](https://aistudio.google.com/docs/rate-limits).

Command contracts checked against official [bucket create](https://docs.cloud.google.com/sdk/gcloud/reference/storage/buckets/create), [Firestore create](https://docs.cloud.google.com/sdk/gcloud/reference/firestore/databases/create), and [queue create](https://docs.cloud.google.com/sdk/gcloud/reference/tasks/queues/create) references. No provisioning command above has been executed.

## Approval-status clarification — 2026-11-29

Latest update: the user completed the resource/IAM configuration and explicitly authorized step 9's bounded smoke checks. The agent enabled IAM/Budget APIs for verification, narrowed the new runtime identities' existing project-wide permissions to the documented bucket/queue/invoker scopes, and created/cleaned synthetic test fixtures only. The existing budget amount and billing links were unchanged. Earlier pending-approval statements describe the initial plan, not a current request to repeat setup. Public deployment, purchases, paid inference and destructive cleanup of user data remain outside this approval.

Latest read-only inspection found an existing open user billing account already linked to RAG and another project; no new account/payment is required merely to change a display name. Billing linkage is observed external state, not an agent-performed activation or blanket authorization for this resource plan. Provisioning, IAM grants and budget creation still await explicit user approval. Scope the proposed alert to RAG only and recheck Gemini tier before inference. Account names/IDs, payment details and other project identifiers are intentionally omitted from this portfolio plan.
