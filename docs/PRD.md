# Product requirements — v1.0
Status: finalized design baseline; Phase 1/2 complete. Phase 3 local/mock ingestion and lifecycle acceptance passed. Remaining product features and live integration gates follow ROADMAP.md; this document defines final scope, not a claim that every requirement is already implemented.

## Objective
Build a low-cost, production-oriented RAG PoC demonstrating document ingestion, hybrid retrieval, conditional reranking, conversational context engineering, source-grounded streaming answers, and horizontal scaling. A user should be able to upload a document, see its processing state, ask a question or follow-up, inspect sources, replace/reindex/delete the document, and retain chat history. Indonesian and English are primary evaluation languages.

## Scope and user experience
Two main screens: Chat (session list, new/delete chat, optional document selection, streamed answer, citation links, retry/interrupted state) and Documents (upload, list, preview/download, status, errors/retry, update, reindex, delete). Authentication required. User-owned workspace; no collaboration, administrator dashboard or public anonymous uploads in initial release. Show understandable state and failure messages. Support PDF, DOCX and PPTX initially; validate parsers and format-specific limits. Scanned PDF OCR modes auto/off/force when supported. No claim that OCR understands diagrams or images semantically.

## Functional requirements
| ID | Requirement | Acceptance |
|---|---|---|
| FR-01 | Firebase Auth and user isolation | Invalid/expired token rejected; UID cannot be supplied as authority by client; two users cannot read or retrieve each other's data. |
| FR-02 | Async upload and indexing | Accepted upload returns job/status; valid file eventually READY or visible FAILED; duplicate delivery does not duplicate chunks. |
| FR-03 | Document lifecycle | Incremental add/update/delete/reindex; active version switches only after complete indexing; failed replacement preserves old active version; deleting/deleted docs excluded. |
| FR-04 | Structured parsing | Store source and parsed artifacts; preserve headings, supported page provenance, and OCR metadata; chunk using HybridChunker and contextualized text. |
| FR-05 | Hybrid retrieval | Consistent Gemini dense space + BM25 sparse, owner/active-version filtering on both branches, RRF fusion, configurable top-K. |
| FR-06 | Dedicated reranking | Text-based rerank modes off/always/auto; auto uses evaluated deterministic heuristic; RRF fallback on failure. |
| FR-07 | Conversational retrieval | Conditional query rewriting; persisted session-scoped messages; no old answer as document evidence. |
| FR-08 | Memory | Token-limited history; target batched incremental compaction with durable cursor; failure falls back without losing history. |
| FR-09 | Grounded generation | SSE, source IDs, validated citations, insufficient-evidence response; never fabricate page or source. |
| FR-10 | Source access | Citation snapshots identify exact version, resolve authorization on access, show unavailable for deleted/superseded sources. |
| FR-11 | Quotas & resilience | User and shared provider limits, bounded retries, idempotent jobs, one active generation per chat, free-only routing by default. |
| FR-12 | Portability and deployment | Docker Compose development and independent Cloud Run frontend/API/worker deploy; authenticated worker endpoint; no required local GPU. |
| FR-13 | Evaluation | Controlled experiments and small real-provider smoke test, mock load/scaling test, measured results with assumptions. |
| FR-14 | Recovery | Document/job reconciliation; rebuild affected index from authoritative storage with version compatibility. |

## Non-functional requirements
- Initial guardrails (configurable): 20 MB/file, 50 pages/slides where applicable (DOCX no stable page count; apply size/chunk limit), 20 documents/user, 100 MB active storage/user, 20 chat requests/user/day, 2 active ingestion jobs/user; 2 concurrent worker dispatches; max 3 retries after initial attempt. Enforce server-side and account for pending uploads and versions; define cleanup retention.
- Starting resource profile: API 1 vCPU, 512 MiB–1 GiB, concurrency 10, max 3; worker 2 vCPU/4 GiB, concurrency 1, max 2; frontend 1 vCPU/256 MiB, max 2; min 0 for all. Measure before claiming throughput. Per-job target timeout 5 minutes initially; coordinate with Cloud Tasks and Cloud Run deadlines. Tune if measured data warrants it.
- Initial dense/sparse K=20 each, RRF candidate K=20, final N=5, 512-token chunk target, 4096 document context cap, 8192 total generation budget including output reserve 1024. Memory compaction trigger 3072, target 1536, max summary 512, retain two complete turns if feasible. Combined caps are not additive entitlements. See MEMORY_MANAGEMENT.
- Keep source files private; no sensitive logs. Use least privilege and ownership checks throughout. External AI inference transmits selected text; disclose to demo users and use non-sensitive fixtures.
- No SLA or zero-cost guarantee. Record current quota, billing and provider terms before enabling real services. A scaling design is not a benchmark result.

## Priorities
P0 core: setup, auth, document management, asynchronous ingestion, lifecycle, hybrid retrieval, conditional rewriting, sliding-window memory, dedicated reranking off/always, SSE/citations, basic shared quotas, recovery essentials, Compose and minimal cloud deploy with consent.
P1 completion (in final PoC scope, implemented after baseline): measured auto rerank, batched compaction, approved provider fallback, retrieval inspector (owner-only debug), rebuild utility, evaluations, load/scaling tests, CI/CD and observability. Both P0 and P1 are intended deliverables.
P2 excluded: Kaggle integration/CPU-vs-GPU benchmark, GPU deployment, multimodal/agentic RAG, cross-session/vector chat memory, Redis, Kubernetes, collaboration, multi-region, self-hosted gateway, Terraform. Revisit only after measured bottleneck or explicit approval.

## Definition of done
All P0/P1 acceptance tests pass or limitations are documented; user approves cloud spending; demo uses safe non-sensitive fixtures; README has verified commands, architecture, reproducible evaluation and actual measured results. No fabricated metrics. No unnecessary technology added.
