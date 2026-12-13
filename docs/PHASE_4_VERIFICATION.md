# Phase 4 — Core RAG

**Complete for local/mock acceptance on 2026-12-09.** The starting point was
clean branch `dev` at `2cd4e08`. Fresh baseline execution yielded 97 passing
tests and five opt-in CPU skips. Phase 4 adds the minimum local session and
turn state needed by SSE, as authorized in the handoff. Phase 5 awaits approval.

## Running architecture

```mermaid
flowchart LR
    C[Authenticated API client] <-->|Session REST and SSE| A[FastAPI]
    F[Frontend health page] -->|Health only| A
    A --> R[Core RAG orchestrator]
    R --> P[Mock query encoder, reranker and generator]
    A --> M[(SQLite metadata, sessions and quotas)]
    R --> M
    R --> I[(SQLite mock dense and sparse index)]
    A --> O[(Private local files)]
    W[CPU ingestion worker] --> O
    W --> I
    W --> M
```

## Chat activity

```mermaid
flowchart TD
    A[Verify Firebase token and parse bounded request] --> B[Check session, replay, quota and lease]
    B -->|Matching replay| J[Return persisted JSON]
    B -->|New attempt| S[Emit start]
    B -->|Ownership, conflict or quota error| H[Return structured HTTP error]
    S --> C[Pass through query and resolve selected READY versions]
    C --> D[Encode query and search both exact-pair branches]
    D --> E[RRF and optional text rerank]
    E -->|Rerank failure| F[RRF order with degradation code]
    F --> G[Revalidate versions and build bounded context]
    E -->|Off or success| G
    G --> K[Generate provisional deltas or abstain]
    K --> L[Validate source IDs and fence against current versions]
    L --> M[Commit complete answer and citation snapshots]
    M --> N[Emit citations and done]
    K -->|Disconnect or provider failure| X[Record interrupted or failed]
    L -->|Revoked evidence or invalid citations| X
```

## Main implementation

| Code | Role |
|---|---|
| `backend/main.py:create_app`, `backend/chat_api.py:register_chat` | Wire the ingestion-compatible mock path under the existing bearer-token dependency. Expose session REST, bounded JSON and the JSON/SSE response variants. |
| `backend/chat_api.py:ChatStream` | Watch disconnects, close the generator and attempt durable interruption cleanup. |
| `backend/chat_store.py:ChatStore.begin`, `eligible`, `finish` | Atomically admit and reserve a turn, re-read live source metadata and fence the final answer transaction. Expired leases are recovered on session activity. |
| `shared/index.py:SQLiteIndex.search`, `reciprocal_rank_fusion` | Search exact owner/version pairs and merge independently ranked lists. Point IDs break ties. |
| `backend/rag.py:Rag.events`, `build_context`, `citations_for` | Run query encoding and reranking, bound the structured evidence, validate the terminal marker and persist application-owned provenance. |
| `shared/documents.py:Documents.source` | Serve a private, checksum-verified attachment only for the requested READY active version. |

## Pytest

```powershell
uv run --locked --no-sync pytest --basetemp=.cache/pytest-phase4-accepted --tb=short
```

**125 passed, 5 skipped** in 13.09s on the Windows host. The 28 new cases cover
controlled dense/sparse/RRF ranking and ties, fingerprint and exact-pair
isolation, session selection, text-only reranking and safe fallback,
whole-chunk budget, near-duplicate evidence and prompt data boundaries, DOCX null pages, citations and
exact-version access, lifecycle races, SSE ordering and commit-before-done,
partial output, timeout, disconnect, quota, concurrent claims, lease recovery,
replay and restart. Ingestion and lifecycle regression tests passed. Tests use
synthetic inputs and block real provider HTTP.

## Ruff lint and format

```powershell
ruff check backend worker shared scripts tests
ruff format --check backend worker shared scripts tests
```

Both passed. The format check covered 38 Python files.

## mypy

```powershell
uv run --locked --no-sync mypy
```

Strict mypy passed for 37 source files.

## Compose and image checks

```powershell
docker compose config --quiet
docker compose build api worker
docker run --rm --network none rag-demo-api python -c "import os; from backend.main import create_app; assert os.getuid() == 10001; route = create_app().openapi()['paths']['/api/v1/sessions/{session_id}/messages']['post']; assert 'text/event-stream' in route['responses']['200']['content']"
docker run --rm --network none rag-demo-worker python -m worker.run
```

Compose configuration and both builds passed. The temporary offline API
container started the factory as UID 10001 and exposed the SSE response schema.
The worker completed a scan with empty local state. Neither run mounted the
existing data volume. The worker build reused the parser dependency and model
layers. Existing Compose services were not recreated for this check.

## Boundaries and follow-up

- Ranking fixtures establish orchestration correctness. The hash vectors, term
  counts and lexical mock answer do not measure semantic retrieval, BM25 quality,
  or LLM grounding. The index scans the bounded corpus on one host. SQLite
  serializes writes; no multi-host or load test was run.
- Five opt-in Docling/OCR tests were skipped in the default suite. The Phase 3
  heavyweight CPU/OCR smoke and the unchanged frontend checks were not rerun.
  Firebase verification in the chat integration test uses an injected double.
- Conversation history is stored for API readback. History-based rewrite,
  sliding-window memory, summaries, Firestore sessions and the UI are future
  work. The retry cap and lazy lease recovery are deliberately local.
- For a real-provider integration, revalidate official model and endpoint
  capabilities, account quotas, privacy, tokenizers, and free-only routing.
  Match Gemini `RETRIEVAL_DOCUMENT` to `RETRIEVAL_QUERY` in the same dense
  space, use the same local FastEmbed BM25 configuration and apply Qdrant IDF
  once. The SQLite mock index cannot be reused for those vectors. Review
  provider terms and obtain separate authorization before a bounded live
  smoke test. No real inference, cloud mutation, deployment, commit or push
  occurred during Phase 4.

[Run the local example](../README.md#try-conversational-rag) and
[review the REST/SSE contract](API_CONTRACT.md).
