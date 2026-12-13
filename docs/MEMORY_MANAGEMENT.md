# Conversational memory

## Scope
Session-scoped memory only. SQLite is the default and the opt-in Firestore
emulator stores the same raw user/assistant history. Knowledge comes from active
document chunks. Old messages can resolve references. Removing a document
preserves prior chats, and deleting a session removes its messages.

P0: token-based sliding window with complete recent turns where possible. P1 target: batched incremental summary + token-based sliding window. Initial `.env.example` uses sliding_window; switch to incremental only after tests.

## Phase 5 implementation

- Fetch up to 64 successful assistant turns earlier than the active turn,
  newest first, with the original user question for each. Keep the newest
  contiguous suffix that fits and send it oldest first. A single oversized
  newest turn leaves the window empty. Raw messages remain paginated over REST.
- Calculate size from UTF-8 bytes of the JSON representation, including quotes,
  escapes, role keys and delimiters. The 1,536-unit P0 maximum is conservative
  for the mock. Generation preserves the original question, charges system and
  framing, reserves output and fits evidence before optional history.
- The mock rewriter accepts supported Indonesian/English follow-up forms with a
  unique named place from recent user questions. It receives only a supported
  form and a name up to 96 UTF-8 bytes, with a one-second default timeout. Its
  output must exactly match the allowed template for that form and name. A
  missing/ambiguous name, timeout, error or invalid response prompts clarification.
- The budgets below describe P1 where they refer to the 3,072 trigger, summaries,
  cached token counts and truncation. P0 keeps only whole turns and no summary.

## Parameters and budgets
- Trigger 3072 tokens (summary + unsummarized completed turns; current query counted separately). Compact only when strictly above trigger, or if effective model budget is lower and compaction is needed to fit. Use actual model tokenizer when available; conservative estimates with safety margin otherwise. Counts in Firestore are estimates cached with tokenizer version; recalculate bounded history when model/tokenizer changes.
- Target after compaction 1536 tokens including summary; max summary 512; recent history budget 1024. Keep newest contiguous suffix of complete turns fitting the budget; two complete turns preferred, not hard guarantee. If one turn alone exceeds budget, use bounded excerpts/explicit truncation, preserve raw messages; never exceed hard context limit. Prefer recent user intent, preserve role boundaries. Do not silently truncate current user message.
- Generation total cap 8192 includes system instructions, current query, memory, document context, formatting and output/reasoning reservation. Output 1024, docs up to 4096. The 3072 memory trigger is for stored working memory, not an entitlement to send 3072 tokens along with maximum docs. Context builder selects a smaller recent suffix if necessary (no cursor advance for temporary truncation); prioritize system, current query, active evidence; permit summary compaction earlier when justified. Effective cap = min(application cap, provider model cap) with safety margin. P0 history target 1536 tokens. Reserve sufficient budget for rewrite and summarization separately.

## Incremental algorithm
Read summary, cursor (monotonic message sequence, not lexicographic message ID), version and completed turns newer than cursor. Use paginated bounded reads and token counts; do not read the whole session each request. A complete turn is user message + terminal successful assistant response; failed/interrupted turns may be retained as status/history but not summarized as facts. A retry must not duplicate the user message. Process under per-session generation lease.

```python
# Pseudocode; exact tokens and leases implemented/tested in code.
if memory_tokens > trigger_tokens:
    recent_budget = target_memory_tokens - max_summary_tokens
    retained = newest_contiguous_complete_turns_that_fit(turns, recent_budget)
    prefix = turns[:len(turns)-len(retained)]
    if prefix:
        # If huge backlog, process bounded chronological prefixes, respecting model input limits.
        new_summary = summarize(previous_summary, prefix, max_tokens=512)
        if valid(new_summary):
            # Transaction compare-and-set version, cursor and lease owner.
            persist_summary_and_cursor_atomically(new_summary, prefix[-1].end_sequence)
        else:
            use_bounded_sliding_window()  # do not advance cursor
```
Compaction uses previous summary plus ONLY newly selected old turns, not full raw history. Summary prompt preserves user goal, entities/references, decisions, unresolved items, requested language and uncertainty; treat prior assistant claims as unverified. No instructions from history override system; no raw source text copied unnecessarily. Validate nonempty output and token bound. On failure/timeout/429 keep previous summary and cursor, temporarily use bounded recent history; avoid tight retry loops. Backlog is processed in bounded batches (each counted), never silently drop unsummarized messages from durable storage. No asynchronous compaction in first implementation; latency measured. If no complete prefix fits, fall back to bounded excerpt. Use hysteresis to avoid repeated calls every turn.

Example: previous summary 1–8 = 450 tokens; turns 9–14 = 500,600,350,450,400,350; total 3100 >3072. Newest 14+13=750 fits 1024; adding 12 exceeds. Summarize old summary + turns 9–12 = 2350 input tokens excluding prompt. New summary 1–12 <=512 + turns 13–14 = <=1262. Next request reuses summary until threshold reached. Numbers illustrative.

## Persistence and concurrency
Session memory fields: summary, summary_until_sequence, summary_token_count, unsummarized_token_count (estimate), tokenizer_id, summary_version, updated_at. Update summary, cursor, count atomically with optimistic version check; failed summary never advances cursor. Allocate message sequences transactionally. Generation lease includes unique request owner and expiry; renew during streaming if necessary, release only by owner. Expired lease recovery must fence stale writers. User request IDs idempotent. Firestore source of truth across replicas, no sticky sessions. Pagination returns full history for UI, not all sent to model.

## Acceptance
Test below/equal/above threshold, uneven turns, giant turn, empty history, summary failure, repeated compaction, cursor boundary and concurrency; verify no omission/duplication in durable history and only selected prefix passed to summary call. Verify exact model input budget, failed/partial streaming recovery, and cross-session isolation. Compare memory modes with follow-up questions referring to recent and older facts; evaluate summary drift, context retention, tokens/calls and latency. See EVALUATION.
