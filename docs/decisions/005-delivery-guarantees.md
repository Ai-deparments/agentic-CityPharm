# 005 — Delivery: journal before answering, never redo work with side effects

Status: accepted (2026-10).

## Context

Telegram long polling confirms updates on the next `getUpdates` call. The runtime confirmed each batch as soon as it
was queued, so a restart (an upgrade, a crash, the server rebooting) silently lost every message in the queue or being
answered. Answering again is not free either: a question may have generated an image (money) or prepared a change.
Apps calling the HTTP API retry after timeouts, and each retry was a new, paid question.

## Decision

1. **Journal first.** Every Telegram update is inserted into `inbox` (`UNIQUE (front, update_id)`) before the offset
   moves. If the insert fails (database away), the offset stays and Telegram sends the same updates again. A repeated
   update is skipped: answered once.
2. **At most once for work, at least once for telling.** After a restart:
   - journaled, never started (`pending`): answered now — nothing of it ran;
   - being answered (`processing`): closed as `interrupted`, not run again; the chat is told to send the question again
     (questions still `received` in `messages`, within the last hour);
   - an approved change that was running: marked `interrupted`, the owner is told to check it — never run twice.
3. **Idempotent API.** `Idempotency-Key` on `POST /v1/ask` (scoped to the user's conversation): a retry gets the stored
   answer; a different request with the same key gets 422; one still running gets 409; a 429 "busy" never spends a
   key. A failed request stays failed for its key (retry with a new one), as Stripe does.
4. **Retries only where nothing happened.** Telegram calls are retried on 429 (after `retry_after`) and on connections
   that never opened — never after a timeout or a 5xx, where the message may already have been delivered.
5. **Failures stay visible.** Undelivered answers, failed questions and failed journal entries keep their status and
   error (`agentco conversations` shows them): that is the dead-letter view.

## Alternatives considered

- **Re-run interrupted questions automatically.** Rejected: the question may have spent money or prepared changes; a
  person asked to resend decides with full knowledge.
- **A message broker (Redis streams, RabbitMQ).** Another service on every client server for a few messages a second;
  PostgreSQL's unique keys give the same guarantees here.
- **Confirming Telegram updates only after they are answered.** One slow chat would hold back every other chat's
  confirmation.

## Consequences

- One extra small write per update; the inbox is kept 7 days (its payload contains the message).
- A message being answered at the moment of a crash is answered zero times, and its sender is told.

## Revisit when

We move Telegram to webhooks (007): the webhook handler writes to the same inbox and answers 200 only after it did.
