# Phase 3 — ingestion and lifecycle

Review date: 2026-12-02. **Complete for local/mock acceptance; stopped before
Phase 4, pending user approval.** Cloud integration limitations below remain
explicit gates and are not inferred complete from local tests.

## Implemented boundary

Authenticated document upload/list/detail/source/rename/replacement/reindex/delete,
job status/retry; Firebase JWT verification with no configurable mock login;
transactional quota/version/job/idempotency metadata; immutable source/artifact
storage; isolated CPU Docling/HybridChunker parsing; deterministic mock vectors;
lease/fencing and exact-manifest activation; tombstone cleanup and recovery.
Default runtime is local-only, mock AI, one dispatcher, durable SQLite/filesystem
on one host. Test injection is Python-only. Frontend remains the health page.

Cloud adapter classes are not connected to runtime configuration. Their tests use
doubles; no live Firebase login, GCS/Firestore/Qdrant/Gemini product roundtrip or
Cloud Tasks OIDC delivery was claimed. Cloud queue remains paused. Real adapters
must be wired and live-verified under an approved bounded test before use. Provider
quota counters are conservative and do not guarantee upstream or billing limits.

## Reproduction

```powershell
uv sync --locked --all-groups
uv run --no-sync ruff check backend worker shared scripts tests
uv run --no-sync ruff format --check backend worker shared scripts tests
uv run --no-sync mypy
uv run --no-sync pytest
docker compose config --quiet
docker compose build api worker
```

Model downloads are explicit: `uv run --no-sync python -m scripts.prepare_docling`.
They fetch pinned public parser weights into ignored `.cache/`, with SHA-256
manifest; no inference provider is contacted. Native CPU tests require that cache
and Tesseract `eng`/`ind` on PATH: set `RUN_DOCLING_TESTS=1`, then run
`uv run --no-sync pytest tests/test_docling_integration.py`. Default tests skip
these five cases. API image excludes Docling/FastEmbed/Torch; worker installs only
the ingestion group plus base runtime. Optional cloud SDKs stay outside both.

Offline image acceptance, from PowerShell at this repository root:

```powershell
docker run --rm --network none --memory 4g --cpus 2 --pids-limit 128 `
  --mount "type=bind,source=$PWD/tests/fixtures,target=/fixtures,readonly" `
  --mount "type=bind,source=$PWD/scripts/phase3_smoke.py,target=/app/smoke.py,readonly" `
  rag-demo-worker python smoke.py
```

This creates only temporary synthetic state inside an ephemeral local container.
It performs five CPU conversions, mock encodes/indexes, checks READY/text/provenance,
and a document delete/cleanup. Networking is disabled. No cloud writes, AI-provider
requests, paid models, billing changes or public deployment occur. Fixture mounts
are read-only; cleanup cannot remove user documents or cloud resources.

## Final results

- Default regression suite: **97 passed, 5 skipped** (CPU opt-in cases), 3.67s.
- Ruff lint and format: passed, 34 files formatted. Strict mypy: passed, 33 files.
- Native real Docling PDF/DOCX/PPTX: **3 passed**, 2 OCR cases deselected,
  315.00s total on this Windows host. These use mock AI and do not measure provider
  throughput. Native Tesseract was absent, so OCR uses the Linux image path.
- Offline worker image: all five cases READY with one chunk each and expected
  synthetic Jakarta text. Final run: PDF off 17.54s; DOCX off 7.71s;
  PPTX off 7.88s; scanned PDF auto 15.53s; scanned PDF force 15.79s. Deletion passed.
  These are tiny fixture timings under 2 CPU/4 GiB, not a benchmark or SLA.
- API/worker images built; CPU Torch index avoids CUDA packages. Image inspection
  confirmed API excludes Docling/FastEmbed/Torch/pytest, worker has no CUDA or NVIDIA
  packages, both run as UID 10001, and private `.env`/Git/fixture/runtime inputs are
  excluded from images. API image 290,372,964 bytes; worker 3,546,049,699 bytes.
- Compose config passed; API, worker and existing frontend containers healthy.
  API and frontend proxy health checks returned mock/ok. API/frontend ports remain
  loopback-only; worker has no host port. Named volume keeps durable local state.
- Secret-value scan: **0 matches across 79 Git-eligible files**, without displaying
  values. Whitespace diff check passed. Frontend source was unchanged, so its build,
  lint/type/test suites were not repeated; the existing image's health was checked.
- The last 100 log lines per local Compose service contained no local secret values
  or synthetic document text; the check emitted counts only, not raw logs.

Tests cover crypto token verification (forged/expired/wrong audience/issuer),
cross-owner docs/jobs/source, strict request fields, duplicate upload/delivery,
concurrent pending quota, failed replacement, reindex replay, expired leases,
stale fencing, deletion during parsing, late index writes, upload commit-gap
recovery, bounded retry/queue, checksums, path traversal/long Windows paths,
ZIP bombs/entities/external relationships/active content, malformed/encrypted
PDF and page bounds, finite/nonzero vectors, and cloud adapter request contracts.
Artifact quota is reserved transactionally before storage writes; a quota failure
on replacement keeps the old version active. Source access rechecks SHA-256.

The first lifecycle runs exposed long Windows object paths; filesystem storage now
uses extended paths and tested immutable writes. Initial tests expecting a scaffold
404 were updated to expect 401 for protected product routes. No test failure was
resolved by deleting user data, changing the active embedding model or calling a
paid fallback.

## Limits and remaining gates

20 MiB/file, 50 PDF pages/PPTX slides, 2,000 chunks, 20 documents, 100 MiB retained
source and reserved parsed-artifact bytes/user including pending/failed versions,
two admitted ingestion jobs, four total attempts. Settings may lower PRD caps,
not raise them. Vector-index storage, caches and metadata are separate from the
object-storage quota; 100 MiB is not a total-disk guarantee. Metadata is bounded
at 800,000 bytes/workspace; accepted upload keys at 500. No
automatic pruning of tombstones/idempotency history. Failed source is retained
until replacement/delete; obsolete source is reclaimed on reconciliation. GCS's
existing soft-delete policy can retain removed bytes for seven days.

Local queue is non-durable, while jobs are durable. Run one local dispatcher;
Cloud Run needs Firestore/GCS and authenticated Cloud Tasks integration in Phase 9.
There is no live provider activation, UI login, chat/retrieval/memory, malware
scanner, public-upload security certification, image vulnerability assessment or
horizontal scaling benchmark. Native Windows parser memory limits differ from
Linux; use Docker for untrusted documents. Firebase revocation/disabled-user checks
remain a pre-public-deployment policy gate. Large heading/table context can fail
the chunk budget rather than silently truncate. OCR quality on real scans remains
evaluation work; no semantic image understanding is claimed.

Local containers are left running for review. `docker compose down` stops them
without deleting the named data volume; routine cleanup must not use `--volumes`.
Downloaded model/package caches and old local build images remain. No commit,
push, registry publication or cloud mutation was performed. Phase 4 requires
separate user approval according to AGENTS.md.
