# API contract (v1 local implementation and target)

Base `/api/v1`; JSON except multipart uploads and SSE. Bearer Firebase ID token for all user routes. UID derived from verified token, never accepted as an authority in body. IDs opaque; unauthorized resource access consistently 404 or 403 as documented. UTC timestamps ISO 8601. Validate lengths/enum values. Paginate lists using opaque cursor and stable order. Consistent errors `{error:{code,message,retryable,request_id}}`; no stack or credentials. HTTP 400/401/403/404/409/413/422/429/503 as appropriate. Idempotency-Key or client_request_id scoped to authenticated user, operation, request hash; conflicting reuses reject.

| Method/path | Request | Response |
|---|---|---|
| GET /healthz | none | health only (no secrets) |
| GET /documents | cursor, limit | items + next_cursor |
| POST /documents | multipart file, optional ocr_mode, idempotency key | 202 doc/version/job IDs + status |
| GET /documents/{id} | none | metadata, active/pending status |
| GET /documents/{id}/versions/{version}/source | none | authorized short-lived URL or streamed file |
| PATCH /documents/{id} | display_name | metadata |
| POST /documents/{id}/versions | replacement file, optional ocr_mode | 202 version/job |
| POST /documents/{id}/reindex | optional OCR settings | 202 job/new index version |
| DELETE /documents/{id} | idempotency key | 202 cleanup job (hidden from retrieval immediately) |
| GET /jobs/{id} | none | status, attempt, safe error |
| POST /jobs/{id}/retry | idempotency key | 202 new/retry job |
| GET /sessions | cursor, limit | session list |
| POST /sessions | optional title and selected_document_ids | 201 session |
| PATCH /sessions/{id} | title or selected_document_ids | session |
| GET /sessions/{id}/messages | cursor, limit | messages, citations, statuses |
| POST /sessions/{id}/messages | content, client_request_id, optional retry_of | SSE for a new attempt, JSON for replay or preflight error |
| DELETE /sessions/{id} | none | 204 (session and message removal) |

Health is `GET /healthz` at the API/worker root, outside `/api/v1`, without user
authentication or provider calls. Phase 3 implements document/job routes and
Phase 4 implements local session/chat routes. Compose exposes the API only on
loopback and keeps the worker port internal. The worker discovers durable jobs
locally. Authenticated delivery through `/internal/jobs/run` is planned for Phase 9.

Phase 3 specifics: `Idempotency-Key` is required on upload/replacement/reindex/delete/retry. Replay returns the same operation IDs; changed request reuse returns 409. Retry never resets the four-attempt budget. Malformed/unsupported input is 422, size/page/archive expansion is 413, quota is 429. Lists use a stable opaque document-ID cursor, default 20/max 100. All owner mismatches return 404. Source is a no-store attachment available only for the exact current active version, revalidated after reading bytes. PATCH accepts only `display_name`. Reindex accepts optional `{ocr_mode}`. Document responses use UTC ISO timestamps; internal leases use epoch seconds. Status errors expose safe codes only. Upload hard body cap is 21 MiB including multipart framing; actual file cap is 20 MiB or the configured lower value. Force OCR is PDF-only; office bitmap OCR is not claimed.

### Session semantics

- Send JSON `{}` to create a default session, or supply a title and up to 20
  `selected_document_ids`. A missing or null selection searches all eligible
  documents. An empty list searches none. Selection IDs must belong to the
  caller at creation or patch time. Each accepted question snapshots selection
  and resolves current READY versions independently. Owner mismatch returns 404.
- Session and message lists default to 20 items, with a maximum of 100.
  Pass the returned `next_cursor` unchanged. Messages are ordered by sequence.
  A source snapshot contains application IDs, original file name, heading path,
  page numbers or null, and parser item references. Clients build the exact
  version URL using the document and version IDs.
- Session/chat JSON bodies are capped at 16 KiB. A question also has a 1,800-byte
  UTF-8 hard cap and must fit the effective input budget. Quota rejection is 429.
  Requests and responses use the existing authentication and safe error envelope.
- A matching `client_request_id` replay returns HTTP 200 JSON with the existing
  assistant message, status, answer and citations where available. IDs are scoped
  to the owner for this operation. Changed content, session or retry reference
  with the same ID returns 409. A different request during an active generation
  returns 409. For a failed or interrupted turn, send the same question with a
  new ID and `retry_of` set to its assistant message ID. Up to three retries
  reference the same user message. Session deletion removes its messages and
  request IDs and fences any stream still running.
- Phase 5 keeps original question text in message history. A bounded window of
  successful turns can resolve a follow-up for retrieval. An unresolved supported
  follow-up returns a clarification with empty `citations` and normal `done`.
  A replay returns persisted JSON without repeating rewrite or generation.

Internal worker `POST /internal/jobs/run` receives job_id/doc_id/version_id/owner_id only, authenticates Cloud Tasks OIDC via Cloud Run IAM. Fetch authoritative state rather than trusting body. 2xx after durable terminal state; retryable non-2xx for transient failure. Health endpoints should not call AI providers. No direct external worker invocation.

## SSE
Use fetch streaming POST with bearer token, not browser EventSource for POST. `Content-Type: text/event-stream`; disable buffering/caching; JSON payload per event. Keepalive comments optional. Example:
```
event: start
data: {"request_id":"r1","message_id":"m2"}

event: delta
data: {"text":"Cloud Run ..."}

event: citations
data: {"items":[{"source_id":"S1","document_id":"d1","version_id":"v1","chunk_id":"c1","page_numbers":[2]}]}

event: done
data: {"status":"complete","message_id":"m2"}
```
Phase 4 sends `start`, provisional `delta` events, `citations`, then `done`.
`done.rerank_degraded` is null on the normal path and carries a safe reason on
RRF fallback. A started stream that fails emits a terminal `error` with
`code`, `message`, `retryable`, request and message IDs when the connection
allows it. Discard provisional output unless completion is confirmed. The server
commits the final answer and citation snapshots before `citations` and `done`.
Interrupted attempts retain their status and error code, with no persisted partial
answer. The transport cancels on disconnect when observed. A 60-second lease
expires after a process crash and is recovered on the next message read or
admission for that session. Request replay resolves the case where the database
commit succeeded and the client missed `done`.

## Client
TanStack Query caches lists/status and invalidates on mutations. Poll job status with bounded backoff (stop terminal states); SSE only for chat. Firebase token refreshed as needed. Do not expose GCS/Qdrant/API keys. Citation viewer resolves exact version with authorization at click; unavailable state clear. Display active old version while replacement is processing, failed or deleted state honestly. FastAPI generates OpenAPI metadata for the documented inputs and SSE transport. Phase 6 checks that metadata and tests handwritten frontend response types against the actual API. Some Phase 5 responses and SSE event payloads lack OpenAPI schemas.
