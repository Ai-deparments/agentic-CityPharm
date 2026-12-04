-- Who may use the company's web pages, and what they may do there (docs/web-access.md, docs/decisions/011).
--
--   web_users ──< web_user_roles >── web_roles ──< web_role_permissions      staff accounts, and what they may do
--   web_sessions                                                              signed-in browsers (staff or members)
--
-- Two kinds of people sign in. Staff (the owner, managers, our team) have accounts of their own here, with a password,
-- and roles that say what they may do in the internal pages: monitoring, settings, agents, company data. The people
-- who talk to the agents are not staff accounts: they are `participants` (company.yaml people), known by their
-- Telegram account, and what they may ask stays their `can_ask`. A web page for talking to the agents will sign them in
-- through Telegram into the same session table (realm 'member'), never into web_users.
--
-- Authentication (who is this?) is web_users + web_sessions; authorization (may they?) is roles and permissions. A
-- permission is a key the code checks (agentco/auth/permissions.py lists them); '*' grants every permission, present
-- and future. New roles and new grants are rows, not schema changes.

CREATE TABLE web_users (
  id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  username              text NOT NULL CHECK (username ~ '^[a-z0-9][a-z0-9._-]{1,62}$'),
  email                 text CHECK (email IS NULL OR (length(email) <= 254 AND email ~ '^[^@[:space:]]+@[^@[:space:]]+$')),
  display_name          text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 200),
  password_hash         text CHECK (password_hash IS NULL OR password_hash ~ '^\$[a-z0-9-]+\$'),   -- a PHC string; never a password
  status                text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
  must_change_password  boolean NOT NULL DEFAULT false,
  failed_logins         integer NOT NULL DEFAULT 0 CHECK (failed_logins >= 0),
  locked_until          timestamptz,
  last_login_at         timestamptz,
  password_changed_at   timestamptz,
  created_at            timestamptz NOT NULL DEFAULT now(),
  updated_at            timestamptz NOT NULL DEFAULT now(),
  created_by            bigint REFERENCES web_users (id) ON DELETE SET NULL
);
CREATE UNIQUE INDEX web_users_username ON web_users (username);                              -- sign-in by user name
CREATE UNIQUE INDEX web_users_email ON web_users (lower(email)) WHERE email IS NOT NULL;      -- or by e-mail

CREATE TABLE web_roles (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  key          text NOT NULL UNIQUE CHECK (key ~ '^[a-z][a-z0-9_-]{1,40}$'),
  name         text NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
  description  text NOT NULL DEFAULT '',
  builtin      boolean NOT NULL DEFAULT false,            -- shipped with the platform; its grants change by migration
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE web_role_permissions (
  role_id     bigint NOT NULL REFERENCES web_roles (id) ON DELETE CASCADE,
  permission  text NOT NULL CHECK (permission = '*' OR permission ~ '^[a-z][a-z_]*\.([a-z_]+|\*)$'),   -- area.action, area.* or *
  PRIMARY KEY (role_id, permission)
);

CREATE TABLE web_user_roles (
  user_id     bigint NOT NULL REFERENCES web_users (id) ON DELETE CASCADE,
  role_id     bigint NOT NULL REFERENCES web_roles (id) ON DELETE RESTRICT,
  granted_at  timestamptz NOT NULL DEFAULT now(),
  granted_by  bigint REFERENCES web_users (id) ON DELETE SET NULL,
  PRIMARY KEY (user_id, role_id)
);
CREATE INDEX web_user_roles_role ON web_user_roles (role_id);                                 -- who has this role

-- A signed-in browser. The cookie carries a random token; only its SHA-256 is kept, so this table cannot be used to
-- sign in. A session ends at expires_at, after a quiet spell (checked against last_seen_at), or when revoked: sign-out,
-- a password change, a disabled account.
CREATE TABLE web_sessions (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  token_hash      bytea NOT NULL CHECK (length(token_hash) = 32),
  realm           text NOT NULL CHECK (realm IN ('staff', 'member')),
  user_id         bigint REFERENCES web_users (id) ON DELETE CASCADE,
  participant_id  bigint REFERENCES participants (id) ON DELETE CASCADE,
  created_at      timestamptz NOT NULL DEFAULT now(),
  last_seen_at    timestamptz NOT NULL DEFAULT now(),
  expires_at      timestamptz NOT NULL,
  revoked_at      timestamptz,
  ip              text CHECK (length(ip) <= 64),
  user_agent      text CHECK (length(user_agent) <= 400),
  CHECK ((realm = 'staff') = (user_id IS NOT NULL)),
  CHECK ((realm = 'member') = (participant_id IS NOT NULL)),
  CHECK (expires_at > created_at)
);
CREATE UNIQUE INDEX web_sessions_token ON web_sessions (token_hash);                          -- every request
CREATE INDEX web_sessions_user ON web_sessions (user_id) WHERE user_id IS NOT NULL;           -- sign out everywhere
CREATE INDEX web_sessions_participant ON web_sessions (participant_id) WHERE participant_id IS NOT NULL;
CREATE INDEX web_sessions_expires ON web_sessions (expires_at);                               -- the nightly clean-up

-- The roles every company starts with. The owner holds '*': every permission, also the ones added later.
INSERT INTO web_roles (key, name, description, builtin) VALUES
  ('owner', 'Owner', 'Everything, including web accounts and their roles', true),
  ('admin', 'Administrator', 'Runs the company: monitoring, test questions, agents, company data and settings', true),
  ('viewer', 'Viewer', 'Watches: the monitor only', true);
INSERT INTO web_role_permissions (role_id, permission) SELECT id, '*' FROM web_roles WHERE key = 'owner';
INSERT INTO web_role_permissions (role_id, permission)
  SELECT r.id, p FROM web_roles r,
         unnest(ARRAY['monitor.view', 'agents.ask', 'agents.manage', 'company.edit', 'settings.view', 'settings.manage']) AS p
   WHERE r.key = 'admin';
INSERT INTO web_role_permissions (role_id, permission) SELECT id, 'monitor.view' FROM web_roles WHERE key = 'viewer';
