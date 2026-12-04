# API contract (proposed v1)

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
| POST /sessions/{id}/messages | content, client_request_id | SSE (or structured preflight error) |
| DELETE /sessions/{id} | none | 202 or 204 depending cleanup |

Operational exception to the base prefix: health is `GET /healthz` at the API/worker root, outside `/api/v1`, without user authentication or provider calls. Phase 3 implements the document/job routes above; session/chat/SSE routes remain planned. Compose does not publish the worker port. The local worker discovers durable jobs itself; `/internal/jobs/run` is deliberately absent until authenticated delivery is implemented in Phase 9.

Phase 3 specifics: `Idempotency-Key` is required on upload/replacement/reindex/delete/retry. Replay returns the same operation IDs; changed request reuse returns 409. Retry never resets the four-attempt budget. Malformed/unsupported input is 422, size/page/archive expansion is 413, quota is 429. Lists use a stable opaque document-ID cursor, default 20/max 100. All owner mismatches return 404. Source is a no-store attachment available only for the exact current active version, revalidated after reading bytes. PATCH accepts only `display_name`. Reindex accepts optional `{ocr_mode}`. Document responses use UTC ISO timestamps; internal leases use epoch seconds. Status errors expose safe codes only. Upload hard body cap is 21 MiB including multipart framing; actual file cap is 20 MiB or the configured lower value. Force OCR is PDF-only; office bitmap OCR is not claimed.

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
Optional safe stage event (retrieving, generating), error event with code/message/retryable after headers committed. Final citations are validated, not arbitrary LLM-generated URLs. Persist final message and citations before done. If interrupted, mark state and expose retry UI. On disconnect attempt cancellation and cleanup; process crash recovered by expired lease/reconciler. Client checks persisted message status before retrying; duplicate request ID returns existing status/result rather than generating twice. One active generation per session; 409 on concurrent request. Explicit user retry uses new attempt ID linked to original user message; do not duplicate visible user turn. Set timeouts and maximum output size. No indefinite streaming.

## Client
TanStack Query caches lists/status and invalidates on mutations. Poll job status with bounded backoff (stop terminal states); SSE only for chat. Firebase token refreshed as needed. Do not expose GCS/Qdrant/API keys. Citation viewer resolves exact version with authorization at click; unavailable state clear. Display active old version while replacement is processing, failed or deleted state honestly. API schema generated from FastAPI OpenAPI and tested against frontend types.
