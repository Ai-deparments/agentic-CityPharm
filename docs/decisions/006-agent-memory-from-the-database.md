# 006 — Agents remember through the database

Status: accepted (2026-10).

## Context

Each question started from nothing: an agent could not continue yesterday's conversation. The model itself keeps no
memory between calls; whatever it should know must be sent with the question.

## Decision

1. **The database is the memory; the context window is a cache of it.** Before a question, the agent gets its
   conversation's recent messages as real turns (`context_messages` 20, `context_days` 7, `context_chars` 24,000 by
   default; company.yaml `conversations:`).
2. **A window that jumps, not slides.** It grows to 2 × `context_messages` (or `context_chars`), then moves its start
   forward to the newest `context_messages` at once (`conversations.context_from`). Between jumps, every request begins
   with the same messages, so Anthropic's prompt cache keeps the history (the question carries a cache breakpoint).
   A window sliding by one message would change the start of every request and never be read from the cache:
   the whole history would be paid in full on every step.
3. **Older messages through a tool.** The agent the person talks to gets `search_history` (words, days) over that
   conversation only — the database answers, at the moment it is needed, instead of the context carrying everything.
4. **Strict boundaries.** A conversation is one chat with one agent. Delegated agents get neither the history nor the
   tool; no agent reads another agent's conversation or another chat's. /new moves the start of the context;
   /forget deletes.

## Alternatives considered

- **Send the whole conversation every time.** Costs grow with every message (and every tool step re-sends it).
- **Summarise old messages with the model.** Costs a model call, loses detail, and a summary is a second copy of
  personal data that /forget must also find. A good later addition for very long conversations, as a cached summary
  per conversation.
- **Vector search (embeddings).** Useful for "find the conversation about X" across months; not needed for "what did we
  say yesterday". When wanted: pgvector in the same database (002).

## Consequences

- Each question reads one indexed range of its conversation (< 1 ms at 5 million messages, load-testing.md).
- With prompt caching, the history is mostly paid at the cache-read price (a tenth of the input price).
- In groups, the history includes what other members said to the agent in that group: they could all read it there.

## Revisit when

Conversations run for weeks with constant reference to old details: add a per-conversation summary.
