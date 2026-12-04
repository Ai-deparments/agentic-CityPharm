-- Who has written to the company's Telegram bots in a private chat, with access or not (docs/permissions.md → Bot
-- users): the owner sees who is waiting and gives access on the web page, to the right account, besides invite links;
-- someone waiting is told so by the bot, at most once a day.
-- Only who they are on Telegram (the id, @username and the name Telegram shows), when and how often — never what they
-- wrote. Someone without access is forgotten 90 days after their last message (the nightly upkeep).
CREATE TABLE telegram_contacts (
  telegram_id  bigint PRIMARY KEY,
  username     text CHECK (username IS NULL OR length(username) BETWEEN 1 AND 64),
  first_name   text NOT NULL DEFAULT '' CHECK (length(first_name) <= 200),
  last_name    text NOT NULL DEFAULT '' CHECK (length(last_name) <= 200),
  language     text CHECK (language IS NULL OR length(language) <= 16),
  front        text NOT NULL CHECK (length(front) BETWEEN 1 AND 64),   -- the bot they wrote to last (company.yaml fronts)
  messages     integer NOT NULL DEFAULT 1 CHECK (messages >= 0),     -- private messages to the bots
  first_seen   timestamptz NOT NULL DEFAULT now(),
  last_seen    timestamptz NOT NULL DEFAULT now(),
  hidden_at    timestamptz,                                           -- "not ours": off the waiting list, no more replies
  hidden_by    text CHECK (hidden_by IS NULL OR length(hidden_by) <= 200),
  told_at      timestamptz                                            -- the bot last said their request is waiting (≤ once a day)
);
-- The Bot users page lists people newest first, and the nightly upkeep finds the ones gone quiet.
CREATE INDEX telegram_contacts_last_seen ON telegram_contacts (last_seen);
-- An account found by its @username, in any case, as the owner types it.
CREATE INDEX telegram_contacts_username ON telegram_contacts (lower(username));

-- Owners and admins decide who may use the bots (people.manage), as they decide the rest of the company.
INSERT INTO web_role_permissions (role_id, permission)
  SELECT id, 'people.manage' FROM web_roles WHERE key = 'admin'
  ON CONFLICT DO NOTHING;
