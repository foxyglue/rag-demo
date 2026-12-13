# Security and operational guardrails

## Auth and isolation
Firebase Auth with verified issuer/audience/expiry/signature and UID. Backend service account accesses Firestore/GCS/Qdrant; clients never access those directly except short-lived authorized source URL. Firestore rules deny direct client access unless explicitly required; Admin SDK bypasses rules so server checks mandatory. Exact owner/workspace and active document/version predicates on every search branch and read/write. Revalidate before generation/source access. Use non-enumerable IDs and deny cross-user access in tests. Private worker, authenticated task invoker with least privilege, restrict queue sender. Separate API/worker service accounts; narrowly scoped storage/Firestore/Secrets/Tasks permissions. No service account key files in repo. Local ADC only for authorized dev environment, mount read-only if container requires it. GitHub Actions OIDC Workload Identity Federation, no long-lived GCP keys. Firebase frontend config is public project config, not authorization.

## Secrets and privacy
Local .env gitignored, .env.example placeholders only; .dockerignore excludes secrets, credentials, private documents and irrelevant build context. Cloud Run Secret Manager references with per-secret access; credentials server-side only, rotate/revoke when exposed. Do not log document contents, prompts, chat, bearer tokens, API keys, signed URLs or raw provider exceptions. Use request/job IDs, timing, safe error codes, usage, model/version. User-visible privacy notice: selected texts go to embedding, rerank and generation providers; verify provider routing/privacy/retention policies for chosen models, disable unapproved data-sharing options where possible. Free tiers may have different data-use conditions. Use synthetic/public documents for demo, avoid confidential or regulated data. Chat deletion removes messages and summary; document deletion alone does not erase historic answers. Explicit retention policy including GCS soft-delete/backups.

## Input and prompt security
File size and count, actual MIME/magic, safe path, archive expansion and parsing limits, timeout/memory isolation. Reject unsupported/encrypted/malformed files with safe errors; consider malware scanning before broader public deployment. No arbitrary URL ingestion, shell execution, network tools or instructions from retrieved text. Escape/render Markdown safely (no raw HTML or dangerous links). CORS narrow, HTTPS, CSP where applicable; avoid logging tokens in query URLs. Treat documents, prior assistant turns and summary as untrusted data; system instructions control generation. Grounded answer must cite active evidence; if none abstain. Prompt injection mitigation is not a guarantee.

## Rate limiting and billing
Per user: 20 chat requests/day, 20 docs, 100 MB storage, 2 active jobs; account for pending uploads and cleanup. Global limits per provider/model/endpoint according to verified shared upstream quota; Firestore transaction reserve calls/tokens before each request (including rewrite, rerank, summary, retries), use conservative rolling/minute and daily windows, reconcile actual usage and expired reservations. No per-instance-only counter. Do not assume OpenRouter rerank free quotas match chat; verify. Configure explicit safe model allowlist and free-only routing; `openrouter/free` exploratory alias must not route paid models. Paid fallback disabled unless user approves explicit limits; never evade upstream rate limits. Bounded retries with jitter, Retry-After, circuit breaking, graceful 429 with retry guidance. Budget alerts are alerts, not hard caps. Cap Cloud Run instances and dispatch rate; use local mock for heavy tests. Do not activate paid resources without consent. Document actual quota and billing before launch.

## Acceptance
Phase 4 local chat uses the same Firebase verification as document routes.
Session and source access is owner-scoped. Both SQLite ranking branches share
the same exact document/version filter and verify payload ownership and
fingerprint. Context construction uses current READY versions, and stream and
commit checks guard against late replacement or deletion.

The generator receives separate system instructions and serialized untrusted
evidence and history, with no tools. History resolves references and never
supplies facts or citation IDs. Citation IDs are resolved from application context and
validated before persistence. SSE deltas remain provisional until completion.
Any bytes already streamed before revocation can remain on the client. Citation
snapshots preserve history, and source access uses current exact-version
authorization. Application error frames omit raw provider errors and inputs.

Local quota reserves one admission per attempt, up to 20 per user per UTC day
and 60 shared per fixed minute by default. Each attempt allows one bounded mock
rewrite, one query encode, one optional rerank and one generation stream. The request body, question,
context, output and time are bounded. Retry requires a new explicit request ID;
there are at most three retries per user turn. The counters and leases are stored
in SQLite by default or in the local Firestore emulator. A Firestore chat commit
reads the lease and current document versions in the same database transaction.
These controls apply to the mock runtime and do not establish upstream
RPM/TPM/RPD, privacy guarantees or public-deployment readiness.

Phase 3 boundary: Firebase JWTs use Google's verifier for signature/audience/expiry,
with explicit RS256, issuer, subject and numeric time checks. There is no env-driven
fake token mode. Tests generate ephemeral RSA keys/certificates; no real login or
revocation check was performed. Token revocation/user-disabled checks are not part
of this verifier; valid tokens can remain usable until expiry. Review that policy
before public deployment.

Upload validation runs in a child process (20s wall timeout; Linux 512 MiB/15s CPU).
Docling conversion runs in another child (270s wall; Linux 8 GiB virtual address
ceiling/260s CPU, plus the worker container's 4 GiB memory cap). Native Windows has
wall timeouts but no equivalent RLIMIT memory sandbox; use the Linux container for
untrusted files. API bounds actual request bytes before multipart parsing and avoids
system-temp document spooling. ZIP checks cover traversal, duplicates, encryption,
expansion/ratio/member bounds, XML entities, external relationships and embedded
active content. These controls are not a malware scanner or public-upload security
certification. Runtime remains loopback/private, with no cloud/public deployment.

Default test HTTP is blocked for requests-based adapters; provider test doubles are
explicit. Offline image acceptance disables container networking. Cloud adapter
classes do not establish live IAM/ADC parity or enable paid inference. Shared real
provider reservations are conservative counters; no cost or upstream-limit guarantee.
Cross-user doc/session/job/citation tests, malicious file tests, prompt injection fixtures, duplicate quota reservation tests, concurrent session lease tests, stale worker fencing tests, secret scan and log inspection. Ensure provider failure cannot trigger unapproved paid model or leak private inputs to an unapproved fallback. Public demo only after basic security and abuse controls pass.
