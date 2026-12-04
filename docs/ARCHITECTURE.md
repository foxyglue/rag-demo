# System architecture

Implementation status (2026-12-02): Phase 3 implements authenticated document/job APIs and local CPU ingestion/lifecycle/reconciliation. API/worker use a shared local volume with SQLite metadata, filesystem objects and a SQLite mock vector index; AI remains mock-only. Cloud adapter classes exist but are not selected by runtime configuration. Cloud Tasks/OIDC delivery and Cloud Run remain Phase 9. The frontend is still a health page. Diagrams below show the target cloud topology; see PHASE_3_VERIFICATION.md for the implemented boundary.

```mermaid
flowchart TD
 U[User browser] --> F[React static bundle / Nginx]
 F -->|REST + SSE / Firebase ID token| A[Stateless FastAPI API]
 A --> S[(GCS originals + parsed artifacts)]
 A --> D[(Firestore metadata, jobs, sessions)]
 A --> T[Cloud Tasks]
 T -->|Authenticated HTTP| W[Private Docling CPU worker]
 W --> S
 W --> D
 W --> E[Gemini embedding API]
 W --> Q[(Qdrant dense + sparse index)]
 A --> E
 A --> Q
 A --> L[OpenRouter chat and rerank APIs]
 A -. approved fallback .-> G[Gemini generation]
```

Frontend builds Vite dist in Node stage; final image Nginx only, SPA fallback and Cloud Run port handling. API orchestrates upload, auth, metadata, retrieval, memory, provider calls and SSE. Worker processes jobs independently with no public endpoint. GCS is authoritative for original bytes/artifacts; Firestore for ownership, active version, jobs, session history and quota state; Qdrant is a rebuildable derived search index. Cloud Tasks is delivery, not authoritative state. FastAPI never relies on instance RAM for persistent data or global counters.

Project boundary (ADR 24, 2026-11-29): infrastructure stays in billed project `rag-demo-516105`; the Gemini API key uses separate unbilled project `gen-lang-client-0365403852` to retain its Free-tier setup. ADC and future runtime identities address the infrastructure project; Gemini requests use the configured key's project. This changes billing/configuration ownership, not the service topology or embedding model. See PHASE_2_SETUP.md for observed versus user-reported evidence and pending inference gates.

```mermaid
flowchart LR
 U[Upload] --> M[Create pending version/job]
 M --> G[Store and verify original]
 G --> T[Enqueue job]
 T --> P[Parse / OCR]
 P --> C[Contextualize and chunk]
 C --> E[Dense + sparse encode]
 E --> Q[Idempotent upsert]
 Q --> V[Verify and switch active version]
 V --> X[Asynchronous obsolete point cleanup]
```

```mermaid
flowchart TD
 Q[Question] --> A[Auth + quota + session lease]
 A --> M[Load memory / compact if needed]
 M --> R[Conditional rewrite]
 R --> B[Dense + sparse query encoding]
 B --> D[Filtered search + RRF]
 D --> K{Rerank mode and heuristic}
 K -->|Yes| N[Dedicated text reranker]
 K -->|No or failure| C[Context assembly]
 N --> C
 C --> L[Generate grounded SSE answer]
 L --> P[Persist answer and citations]
```

Interfaces: EmbeddingProvider, SparseEncoder, RerankerProvider, LLMProvider, VectorStore, ObjectStorage, TaskQueue, ChatRepository, MemoryManager. OpenAI-compatible chat interface is useful but providers differ; rerank has separate HTTP contract. No extra abstraction implementation merely for theoretical portability.

Local: Docker Compose API, worker, frontend, optionally Qdrant; mock providers and local queue adapter bounded and explicitly non-durable (integration path uses Cloud Tasks). Use Firestore emulator or approved dev project; no assumption of identical cloud/emulator behavior. Durable cloud jobs use task IDs and Firestore reconciliation. Keep frontend and API independently deployable, configure CORS or same-origin proxy explicitly.

Scaling path: API concurrency and max instances, worker concurrency/dispatch limits, managed Qdrant tier, provider RPM/TPM/RPD and storage quotas. Scaling CPU instances alone cannot remove provider bottlenecks. Cloud Tasks buffers bursts; Firestore transactional state prevents conflicting active versions and session generations. See SECURITY and DEPLOYMENT.
