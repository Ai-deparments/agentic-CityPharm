-- Messages become one plain table (docs/decisions/008, which replaces 003). Measured with 5 million messages: deleting
-- a busy company's month of messages row by row takes about a second, and every query filters through an index on
-- conversation and time, so monthly parts bought little and cost a lot: up to 16 extra tables in every database
-- viewer, a special path for restores, and a month whose part could not be made could not store messages at all.
-- Every row is kept, and new messages continue numbering after the old ids.
CREATE TEMP TABLE messages_hold ON COMMIT DROP AS SELECT * FROM messages;
CREATE TEMP TABLE messages_seq_hold ON COMMIT DROP AS SELECT last_value, is_called FROM messages_id_seq;
DROP TABLE messages CASCADE;                              -- the partitioned table and its monthly parts

CREATE TABLE messages (
  id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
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
  CHECK ((direction = 'in') = (participant_id IS NOT NULL)),
  CHECK ((direction = 'in' AND status IN ('received', 'answered', 'failed'))
      OR (direction = 'out' AND status IN ('sent', 'undelivered')))
);
INSERT INTO messages (id, created_at, conversation_id, participant_id, direction, status, body, media, external_id, run_id, error)
  OVERRIDING SYSTEM VALUE
  SELECT id, created_at, conversation_id, participant_id, direction, status, body, media, external_id, run_id, error
  FROM messages_hold;
SELECT setval(pg_get_serial_sequence('messages', 'id'),
              GREATEST((SELECT last_value FROM messages_seq_hold), COALESCE((SELECT max(id) FROM messages), 1)),
              (SELECT is_called FROM messages_seq_hold) OR EXISTS (SELECT 1 FROM messages));

CREATE INDEX messages_conversation ON messages (conversation_id, created_at DESC, id DESC);   -- history, pages, search
CREATE INDEX messages_participant ON messages (participant_id, created_at DESC) WHERE participant_id IS NOT NULL;
CREATE INDEX messages_run ON messages (run_id) WHERE run_id IS NOT NULL;      -- answer times; the foreign key from runs
CREATE INDEX messages_open ON messages (created_at) WHERE status = 'received'; -- questions being answered (restarts)
CREATE INDEX messages_created ON messages (created_at);                       -- time ranges: retention, analytics
CREATE INDEX messages_search ON messages USING gin (search);                   -- search across all chats

-- With a plain key, the inbox's answer for an API retry can be a real foreign key (it was a bare number before).
UPDATE inbox SET reply_id = NULL WHERE reply_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.id = inbox.reply_id);
ALTER TABLE inbox ADD CONSTRAINT inbox_reply_id_fkey FOREIGN KEY (reply_id) REFERENCES messages (id) ON DELETE SET NULL;
CREATE INDEX inbox_reply ON inbox (reply_id) WHERE reply_id IS NOT NULL;
