# Evaluation and scalability plan

No benchmark has been run. Record environment, date, dataset/version, configuration, pinned model IDs, provider, code revision, random seeds where applicable, cost and raw metrics. Use public/synthetic Indonesian and English documents covering native and scanned PDF, headings, tables, PPTX and DOCX; include exact keywords, semantic paraphrase, follow-up questions, unanswerable and adversarial cases. Start with 20–30 labeled standalone queries and 10 multi-turn scenarios; expand if feasible. Label expected document/page/span, acceptable evidence and reference answer independently of chunks; map to each chunking configuration. Split development/held-out examples; tune policy on development only. Report sample sizes, missing judgments, uncertainty and limitations; no fabricated claims.

## Retrieval and answer experiments
| ID | Chunking | Search | Rerank |
|---|---|---|---|
| A | Fixed size | Dense | Off |
| B | Hybrid | Dense | Off |
| C | Hybrid | Dense + sparse RRF | Off |
| D | Hybrid | Dense + sparse RRF | Always |
| E | Hybrid | Dense + sparse RRF | Auto |

Keep corpus, embeddings, retrieval K, generation model, prompt and context limits constant except tested variable. Fixed-size baseline target 512 tokens with documented overlap; use same tokenizer. Report Recall@5/20 (relevant evidence coverage), MRR (first relevant rank), nDCG (graded relevance), citation precision and coverage, groundedness/faithfulness, correctness and abstention precision/recall. Use span/page mapping to avoid unfair chunk-ID comparisons. Manual evaluation or documented independent judge with human spot checks; never treat same generator as unquestioned ground truth. Distinguish candidate recall from final top-5 recall. Evaluate auto rerank policy using branch overlap, rank/score margins, etc.; log decision reason and fraction reranked, quality vs latency/API use. Select default only after held-out evaluation; if auto degrades unacceptable quality, retain measured baseline and document decision.

Memory: M1 no memory; M2 token-window; M3 batched incremental summary. Same retrieval/generation settings and scripted dialogue. Include references to old turns after compaction, summary failure, deleted documents, ambiguous pronouns and long history. Measure rewrite accuracy, follow-up answer correctness, context retention, stale evidence avoidance, tokens and calls per query, compaction frequency and latency. Verify no full history read or full resummarization; raw history preserved. Keep memory and evidence separate. Phase 5 exercises M2 mechanically using synthetic questions and mock providers. [Phase 5 verification](PHASE_5_VERIFICATION.md)

Ingestion: native vs scanned PDF, OCR modes where valid, parsing/chunk/embedding/index duration, peak RSS, artifact/image size, throughput and failure rate. Measure Docling CPU only; no Kaggle/GPU benchmark. Report quality effect of OCR, don't merely compare unrelated files. Validate version switch, retry, delete, recovery and consistency.

## Load and horizontal scaling
Use Locust with unique test users and sessions, realistic think time and scripted queries; SSE client measures time to first nonempty delta and complete response, not just headers. Use separate test project/namespace, safe data and bounded duration/concurrency. First local/mock, then approved cloud runs. Mock LLM/embedding/reranker with deterministic, configurable delays and fixture vectors compatible with test index; do not mix mock and real embedding collections. Mock parsing only when isolating orchestration; CPU ingestion test uses actual Docling. Measure queue wait and processing time separately.

- Chat: compare max 1 vs max 3 API instances, same concurrency per instance, 1/5/10/20 concurrent users; controlled ramp, warm-up, repeated steady-state runs (e.g. 2–5 min only if quota permits), same workload and configuration. Observe actual active instance counts; max instances alone does not prove scaling. If no additional instances start, tune workload/limits with approval or report inconclusive.
- Ingestion: compare 1 vs 2 workers/dispatches with same CPU/RAM, fixed representative 1/5/10/20-document batches subject to quotas; measure wall clock, queue delay, docs/min, p95 job latency, resource consumption. No linear speedup assumption.
- Separate cold vs warm startup where measurable. Check persistent memory across instances, concurrent same-session rejection, cross-user isolation, duplicate delivery, deletion while indexing, partial failures, retries and quotas. No public stress or endurance testing.
- Report throughput, p50/p95 end-to-end latency, TTFT, error rates by category including 429, CPU/RAM, instance count, queue backlog, provider calls/tokens, cost estimates. Capture total successful requests, test duration and actual settings. Real-provider smoke tests limited to approved verified free quotas, enough for end-to-end correctness/latency sample, not a proof of provider capacity. Stop on unexpected charges/errors or quota limits.

Acceptance: reproducible scripts and result table, zero observed isolation violations or duplicate active points in test scenarios, no lost completed messages, identify first observed bottleneck and whether adding workers/instances improves throughput or p95 at fixed load. No arbitrary performance guarantee; set numeric targets after baseline and user review. Record any inconclusive experiments; only claim measured outcomes.
