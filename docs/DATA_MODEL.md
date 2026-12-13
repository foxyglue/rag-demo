# Data model and lifecycle

## Phase 5 conversational persistence — 2026-12-12

- SQLite adds a partial index on completed attempts by session and sequence.
  It selects at most 64 previous complete answers and joins their original user
  messages. Successful retries are ordered by assistant completion sequence and
  retain the original question. REST pagination still includes all raw messages.
- The opt-in Firestore emulator uses `chat_owners/{sha256(uid)}/sessions/{id}`,
  a `messages/{id}` subcollection, owner-scoped `requests/{sha256(request_id)}`
  pointers, owner daily quota and a shared minute quota. The session stores the
  next sequence and leased assistant ID/expiry. Only completed assistant records
  have `completed_sequence`, so a bounded ordered query skips other records.
- The same Firestore transaction reads the session lease and the
  `ingestion_workspaces/{sha256(uid)}` lifecycle record before completing a
  grounded attempt. A separate metadata backend would break that guarantee.
- Session deletion first removes visibility and fences writers. Firestore then
  removes messages and matching request pointers in batches of 32 messages.
  A repeated DELETE can resume a tombstoned session if cleanup was interrupted.

## Phase 4 local sessions — 2026-12-09

- `chat_sessions` in `metadata.sqlite` stores owner, title, selected document
  IDs, timestamps and the next message sequence.
- `chat_attempts` stores a unique owner/request ID and a hash of session, original
  question and retry reference. The initial attempt stores the user message and
  its sequence. Every attempt has a distinct assistant ID and sequence. Retries
  reference the existing user ID.
- The assistant ID fences the writer. Admission creates a 60-second lease in the
  same transaction that writes the attempt and reserves quotas. A partial unique
  index enforces one streaming attempt per session. Message reads and new
  admissions reconcile expired attempts. Terminal states are `complete`,
  `failed` and `interrupted`. Session deletion cascades to attempts.
- Finalization checks the live lease, owner and authoritative current
  document/version pairs in one SQLite write transaction. It stores the final
  answer and immutable citation snapshots before successful completion frames.
  Already delivered provisional deltas cannot be recalled. Snapshots remain
  visible in history after source revocation. The exact-version source endpoint
  independently checks current authorization.
- `chat_quota` stores the latest UTC day bucket per user and fixed-minute bucket
  shared across the API. An accepted attempt consumes one reservation. Replay,
  conflicts and rolled-back admissions do not increment counters. These are
  local gates.

## Phase 3 implementation boundary — 2026-12-02

Local defaults: `data/metadata.sqlite`, `data/objects/`, `data/index-mock.sqlite`.
Each mutation uses a fresh SQLite transaction with `BEGIN IMMEDIATE`; API instances
share durable state through the Compose volume, never an in-memory dictionary.
Run one local dispatcher on one host. SQLite on a local volume is not a Cloud Run
backend or a distributed filesystem database.

The small Firestore adapter stores an owner-scoped JSON metadata aggregate in
`ingestion_workspaces/{sha256(uid)}` with Firestore transaction retries. Both
repositories enforce an 800,000-byte metadata ceiling; upload request records are
also capped at 500 per workspace. This intentionally bounded PoC layout replaces
the suggested per-document subcollection layout below for Phase 3. Chunks, vectors,
parsed documents and source bytes are never placed in this aggregate. Revisit the
layout before sustained usage or cloud scaling; no unbounded metadata claim.

Source keys use a server-generated document/version ID and hashed UID, with a
fixed `source.{extension}` filename. Display names never control object paths.
GCS create uses generation preconditions; filesystem create is immutable/atomic
and supports Windows extended paths. Source checksum is verified before parsing.
Parsed JSON/manifests are per-fence artifacts; deterministic point identity remains
owner/document/version/fingerprint/chunk index. A READY switch requires the exact
expected point-ID set, a stored manifest, a live matching lease/fence, and the
current pending version. No cross-store transaction is claimed.

Retention: retain active source/artifacts; failed pending source remains private
and counts against storage until replaced or deleted. Obsolete versions are
cleaned on worker completion/reconciliation. Tombstone metadata/idempotency records
remain within the aggregate ceiling; source/point cleanup is idempotent and
revisited even after DELETED to remove late external writes. GCS soft delete may
retain removed bytes for the previously configured seven days. Delete closes
authorization transactionally before cleanup and may bypass admission quota to
allow revocation. No user resource/collection is deleted for test cleanup.

Reconciliation rediscovers queued jobs, verifies uploads whose source commit was
interrupted, fences expired leases on reclaim, bounds total attempts to four, and
retries obsolete/tombstone cleanup. Missing incomplete uploads fail after five
minutes; resending the same upload/key can restore its source without making a new
version. Reindex rebuilds from the active source into a fresh immutable version.
There is no separate full collection rebuild CLI in this phase.

## GCS
Private bucket. Paths `workspaces/{uid}/documents/{doc_id}/versions/{version_id}/original/{safe_filename}` and `.../parsed/docling.json` plus optional manifest. Store generation, SHA-256 and pipeline fingerprint. Do not use untrusted path fragments. Parsed JSON version tied to Docling version. No public bucket or permanent signed URL. Define retention and soft-delete settings explicitly; deletion may not immediately eliminate retained provider copies.

## Firestore
Use owner-scoped paths or mandatory owner check on every read/write. Server manages status and metadata. Suggested schemas:

- `workspaces/{uid}/documents/{doc_id}`: owner_id, display_name, active_version_id nullable, pending_version_id nullable, lifecycle_state (ACTIVE/DELETING/DELETED), latest_job_id, created_at, updated_at, deleted_at. Active version means ready for retrieval, not merely uploaded.
- `.../documents/{doc_id}/versions/{version_id}`: owner_id, original_name, mime, bytes, gcs_path, gcs_generation, sha256, parsed_path, ocr_mode, page_count nullable, chunk_count, pipeline_fingerprint, state (UPLOADING/QUEUED/PROCESSING/READY/FAILED/OBSOLETE), created_at/indexed_at, error_code. Keep metadata tombstones; retain old bytes only under explicit policy.
- `.../jobs/{job_id}`: doc/version/op, state (QUEUED/RUNNING/SUCCEEDED/FAILED/CANCELLED), attempts, task_name, lease_owner/expiry, last_error, retryable, started_at, finished_at. Deterministic job/task identity for retry and reconciler. No raw stack traces in UI.
- `.../chat_sessions/{session_id}`: owner_id, title, selected_document_ids (optional), created_at, updated_at, next_sequence, generation lease owner/expiry, memory summary/cursor/version/token count/unsummarized estimate. Session delete explicitly deletes subcollection messages; deleting parent alone is insufficient.
- `.../chat_sessions/{session_id}/messages/{message_id}`: sequence (monotonic, transaction-assigned), turn_id, role, content, status (COMPLETE/STREAMING/INTERRUPTED/FAILED), created_at, model/provider, token counts, citations array; client_request_id for idempotency. Use bounded message size and paginated reads. Citation: source_id, document_id, version_id, chunk_id, file_name, page_numbers nullable, heading, no permanent signed URL. No full chunk copy required.
- `quota_counters`: per user/day + provider/window counters, transaction reservations with expiry/reconciliation. Store UTC or provider-specific reset window explicitly. Rate limits are approximate enforcement against upstream limits, not guarantee.

## Qdrant
One collection per compatible embedding/chunking schema, named dense vector (768 float dims, cosine) and sparse vector (BM25). Payload: owner_id, document_id, version_id, chunk_index, raw_text, contextualized_text optional, heading_path, page_numbers nullable, content_type, token_count, source_item_refs, pipeline_fingerprint. Index owner_id, document_id, version_id or composite active key as needed. Deterministic UUIDv5 from owner/doc/version/chunk identity and pipeline fingerprint; same retry overwrites points. No unauthorized client access. Return payload, not vectors, for retrieval. Configure sparse IDF exactly once (Qdrant modifier if compatible with chosen FastEmbed model); verify tokenizer and corpus behavior.

## State transition rules
1. Reserve quota and write pending document/version/job transactionally; store upload; verify checksum; enqueue. If any external write fails, mark/reconcile; do not leave indefinitely queued jobs. Upload orphan cleanup with TTL.
2. Worker claims lease, confirms job/version not deleted or superseded, checks artifact compatibility, writes deterministic points. Recheck authoritative state before activation. Verify expected point count/manifest; compare-and-set active_version_id in Firestore transaction. Failed replacement leaves old version active. Cleanup old points asynchronously.
3. Retrieval uses allowed owner/doc/version pairs from Firestore (not independent lists that cross-match), prefilter both branches, recheck active state before context use. In-flight deletion cannot retract already transmitted answer; enforce revalidation before generation and citation access. Do not resurrect deleted docs on retries.
4. Delete marks DELETING/tombstone first and removes active authorization, then deletes points/artifacts idempotently, then marks DELETED. Retry partial failures. Chat history remains unless user deletes it; old answers can contain deleted text. Citation resolves exact version or unavailable, never silently points to new one.
5. Metadata-only change does not reembed unless text used for embedding changes. Reindex same file into new index version with same lifecycle. Embedding model/dimension change requires new collection and re-embedding all active docs; compatible parsed artifacts may be reused. Cutover only after verification; old collection cleanup approved.
6. Reconciler compares jobs, storage and index manifests. Provide recovery command for orphaned queued jobs, expired leases, incomplete cleanup and rebuild. No distributed transaction claim across GCS/Firestore/Qdrant.
