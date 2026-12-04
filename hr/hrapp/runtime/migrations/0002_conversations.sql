-- Conversations: every message people exchange with the company's agents, the agents' work behind each answer, and
-- the journal of incoming updates. docs/conversations.md explains the model; docs/decisions/ says why it is this way.
--
--   participants ──< participant_identities          a person (or app) and their accounts on each channel
--   chats ──< conversations ──< messages >── participants
--                    │               │
--                    └──< runs >─────┘                the work behind an answer (delegations are child runs)
--   inbox                                            incoming updates, journaled before they are answered
--
-- Agents, departments, fronts and people's permissions are defined in company.yaml, not here: tables refer to them
-- by their ids (text), so the database never holds a second copy that could drift from the configuration.

-- People and apps on the other side of a conversation. `member_name` links a member to company.yaml `people:`;
-- guests (people in a linked Telegram group who are not members) and apps (an API front's own calls) have none.
CREATE TABLE participants (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  kind          text NOT NULL CHECK (kind IN ('member', 'guest', 'app')),
  member_name   text UNIQUE,
  display_name  text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 200),
  created_at    timestamptz NOT NULL DEFAULT now(),
  CHECK ((kind = 'member') = (member_name IS NOT NULL))
);

-- One account of a participant on one channel: a Telegram user id, or the user name an app sends to the API.
-- The same member talking through Telegram and through the company's app is one participant with two identities.
CREATE TABLE participant_identities (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  participant_id  bigint NOT NULL REFERENCES participants (id) ON DELETE CASCADE,
  channel         text NOT NULL CHECK (channel IN ('telegram', 'api')),
  external_id     text NOT NULL CHECK (length(external_id) BETWEEN 1 AND 200),
  username        text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (channel, external_id)
);
CREATE INDEX participant_identities_participant ON participant_identities (participant_id);

-- A place where messages are exchanged: a private Telegram chat or group on one front, or an app's conversation.
CREATE TABLE chats (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  front        text NOT NULL,                     -- company.yaml fronts: main, hr-bot, app, …
  external_id  text NOT NULL CHECK (length(external_id) BETWEEN 1 AND 200),
  kind         text NOT NULL CHECK (kind IN ('private', 'group', 'api')),
  title        text,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (front, external_id)
);

-- One chat's conversation with one agent: the unit an agent remembers. `context_from` is set by /new: the agent's
-- recent memory starts there (older messages stay searchable until they are deleted).
CREATE TABLE conversations (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  chat_id       bigint NOT NULL REFERENCES chats (id) ON DELETE CASCADE,
  agent         text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  context_from  timestamptz,
  UNIQUE (chat_id, agent)
);

-- The work an agent did: one row per question, delegation, schedule or follow-up. A delegation points to the run
-- that asked for it (parent) and to the question it serves (root). Tokens and cost are summed from `usage` when the
-- run ends (usage stays the ledger; these columns are its per-run rollup, so reports need no join).
CREATE TABLE runs (
  id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  parent_id        bigint REFERENCES runs (id) ON DELETE CASCADE,
  root_id          bigint REFERENCES runs (id) ON DELETE CASCADE,
  conversation_id  bigint REFERENCES conversations (id) ON DELETE SET NULL,
  agent            text NOT NULL,
  kind             text NOT NULL CHECK (kind IN ('question', 'delegation', 'schedule', 'followup', 'console')),
  status           text NOT NULL DEFAULT 'running'
                   CHECK (status IN ('running', 'done', 'refused', 'stopped', 'failed', 'interrupted')),
  task             text,                          -- what was asked (not for questions: that is their message)
  started_at       timestamptz NOT NULL DEFAULT now(),
  finished_at      timestamptz,
  steps            integer NOT NULL DEFAULT 0 CHECK (steps >= 0),
  tools            text[] NOT NULL DEFAULT '{}',
  input_tokens     bigint NOT NULL DEFAULT 0,
  output_tokens    bigint NOT NULL DEFAULT 0,
  cost_usd         numeric(14, 6) NOT NULL DEFAULT 0,
  error            text,
  CHECK (finished_at IS NULL OR finished_at >= started_at),
  CHECK ((parent_id IS NULL) = (root_id IS NULL))
);
CREATE INDEX runs_started ON runs (started_at);
CREATE INDEX runs_conversation ON runs (conversation_id, started_at) WHERE conversation_id IS NOT NULL;
CREATE INDEX runs_parent ON runs (parent_id) WHERE parent_id IS NOT NULL;
CREATE INDEX runs_root ON runs (root_id) WHERE root_id IS NOT NULL;
CREATE INDEX runs_running ON runs (started_at) WHERE status = 'running';

-- Every message in and out. Partitioned by month (created_at, UTC): old months are dropped whole by the retention
-- job instead of deleted row by row, and the current month stays small enough to live in memory. Partitions are
-- made ahead of time by the runtime (conversations.ensure_partitions), never by inserts.
CREATE TABLE messages (
  id               bigint GENERATED ALWAYS AS IDENTITY,
  created_at       timestamptz NOT NULL DEFAULT now(),
  conversation_id  bigint NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
  participant_id   bigint REFERENCES participants (id) ON DELETE CASCADE,   -- the sender of an incoming message
  direction        text NOT NULL CHECK (direction IN ('in', 'out')),
  status           text NOT NULL,
  body             text NOT NULL CHECK (length(body) <= 200000),
  media            jsonb,                        -- in: {"voice": true}; out: [{"kind": "photo", "url": …}]
  external_id      text,                         -- the Telegram message id
  run_id           bigint REFERENCES runs (id) ON DELETE SET NULL,
  error            text,
  search           tsvector GENERATED ALWAYS AS (to_tsvector('simple', left(body, 100000))) STORED,
  PRIMARY KEY (id, created_at),
  CHECK ((direction = 'in') = (participant_id IS NOT NULL)),
  CHECK ((direction = 'in' AND status IN ('received', 'answered', 'failed'))
      OR (direction = 'out' AND status IN ('sent', 'undelivered')))
) PARTITION BY RANGE (created_at);
CREATE INDEX messages_conversation ON messages (conversation_id, created_at DESC, id DESC);
CREATE INDEX messages_participant ON messages (participant_id, created_at DESC) WHERE participant_id IS NOT NULL;
CREATE INDEX messages_run ON messages (run_id) WHERE run_id IS NOT NULL;
CREATE INDEX messages_open ON messages (created_at) WHERE status = 'received';
CREATE INDEX messages_search ON messages USING gin (search);
CREATE INDEX messages_time ON messages USING brin (created_at);

-- Incoming updates, written before they are answered: a crash or restart loses none of them, a repeated delivery is
-- answered once, and an answer that failed stays visible (status failed) instead of vanishing. Telegram updates use
-- their update_id as the key; the HTTP API uses the caller's Idempotency-Key. Kept for a few days.
CREATE TABLE inbox (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  front        text NOT NULL,
  key          text NOT NULL CHECK (length(key) BETWEEN 1 AND 300),
  fingerprint  text,                             -- API: a hash of the request, so a reused key with another request is refused
  payload      jsonb,
  status       text NOT NULL DEFAULT 'pending'
               CHECK (status IN ('pending', 'processing', 'done', 'failed', 'interrupted')),
  attempts     smallint NOT NULL DEFAULT 0,
  received_at  timestamptz NOT NULL DEFAULT now(),
  started_at   timestamptz,
  finished_at  timestamptz,
  reply_id     bigint,                           -- messages.id of the answer (the API returns it again on a retry)
  error        text,
  UNIQUE (front, key)
);
CREATE INDEX inbox_open ON inbox (front, id) WHERE status IN ('pending', 'processing');
CREATE INDEX inbox_received ON inbox (received_at);

-- The usage ledger and the audit log name the run they belong to. No foreign key on purpose: both are append-only
-- records that must outlive the run's retention, so they keep its id as a plain number.
ALTER TABLE usage ADD COLUMN IF NOT EXISTS run_id bigint;
ALTER TABLE audit ADD COLUMN IF NOT EXISTS run_id bigint;
CREATE INDEX IF NOT EXISTS usage_run ON usage (run_id) WHERE run_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS audit_run ON audit (run_id) WHERE run_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS audit_ts ON audit USING brin (ts);   -- the retention job deletes by age
