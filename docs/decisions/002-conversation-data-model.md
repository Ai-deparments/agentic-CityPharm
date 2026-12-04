# 002 — The conversation data model

Status: accepted (2026-10). Migration `0002_conversations.sql`.

## Context

Messages were not kept: the audit log had the question and the first 2000 characters of the answer, with no person or
chat, no index and no retention. Agents had no memory of a conversation. We need messages for memory, analytics and
people's own control over their data, with relationships that keep the data consistent.

The first idea was a `telegram_users` table. But a Telegram account is not a person: the same member can write through
Telegram and through the company's app, a guest in a linked group is a person who is not a member, and an app calling
the API is neither.

## Decision

```
participants ──< participant_identities          person or app · their accounts per channel
chats ──< conversations ──< messages >── participants
                 └──< runs (self-referencing: parent, root) >── messages.run_id
inbox                                             journal of incoming updates (005)
```

- **participants / participant_identities** instead of `telegram_users`: one participant per human (or app), one
  identity per channel account (`UNIQUE (channel, external_id)`). Members link to company.yaml by name; a guest who
  joins, or a member who is renamed, keeps one participant because their account links them.
- **chats**: a place (a Telegram chat on a front, or an app's conversation). `UNIQUE (front, external_id)`.
- **conversations**: one chat with one agent (`UNIQUE (chat_id, agent)`): the unit of memory and of `/new`.
- **messages**: in and out, with `status`, `run_id`, `media` (jsonb) and a generated `tsvector` for search.
  `CHECK`s keep it honest: an incoming message has a sender and an outgoing one has none; each direction has only its
  own statuses.
- **runs**: the work behind each answer, with delegations as child runs (`parent_id`, `root_id`). Tokens and cost are
  summed from `usage` when the run ends (usage stays the ledger; the columns on runs are a deliberate rollup so reports
  need no join).
- Everything defined in `company.yaml` — agents, departments, fronts, people's permissions — is referred to by its id
  (text), not copied into tables. Two sources of truth drift; the configuration stays the only one.
- Foreign keys everywhere data is owned by the database, with the delete behaviour written down
  (`ON DELETE CASCADE` for a chat's conversations and messages; `SET NULL` for a message's run). The usage ledger and
  the audit log keep `run_id` **without** a foreign key on purpose: they are append-only records that must outlive the
  run's retention and must never be blocked or rewritten by it.
- New tables use `timestamptz` and `bigint GENERATED ALWAYS AS IDENTITY`.

## Indexes (and why each exists)

| Index | Serves |
|---|---|
| `messages (conversation_id, created_at DESC, id DESC)` | the history window, keyset pages, per-conversation search |
| `messages (participant_id, created_at DESC)` partial | a person's messages, forgetting a person |
| `messages USING gin (search)` | full-text search across chats |
| `messages (created_at)` | time ranges: the nightly retention, analytics by period (since 0005; a BRIN index before) |
| `messages (run_id)` partial | joining questions to answers (answer times), the foreign key from runs |
| `messages (created_at) WHERE status = 'received'` | questions still being answered (crash recovery): tiny |

A request refused because of whom it asked is kept as an incoming message with status `refused` (since 0006, decision 009).
| `runs (started_at)`, `(conversation_id, started_at)`, `(parent_id)`, `(root_id)`, `WHERE status = 'running'` | reports, cost per conversation, delegation trees, stale runs |
| `inbox (front, id) WHERE status IN ('pending', 'processing')` | unfinished updates after a restart |

## Alternatives considered

- **One wide table (messages with sender name, chat title, agent, department as text).** Simple, but every rename
  rewrites history, there is no place for an account's identity, and "forget this person" becomes a text search.
- **Copying agents, departments and people into tables** to have foreign keys on them. Rejected: the database would
  hold a second copy of the configuration that drifts the day someone edits company.yaml.
- **A document store or Redis for chat history.** Another system to run, back up and secure on every client server,
  for data PostgreSQL handles well at this size (see load-testing.md).

## Consequences

- People's permissions stay in company.yaml; moving them into the database (for a multi-process runtime, 007) is a
  separate decision.
- The old core tables (audit, usage, approvals …) still use epoch numbers and TEXT JSON. Converting them is a
  separate migration, planned, not urgent: they work, and changing types on live tables needs care.

## Revisit when

Search must understand Uzbek morphology beyond prefixes (`burger` finds `burgerlar` today), or semantic search
(embeddings) is wanted: then a `message_embeddings` table with pgvector, next to this model, not instead of it.
