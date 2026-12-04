-- Ready for Django (docs/decisions/015-django.md): the application framework reads and writes these tables through its
-- models (agentco/apps/*/models.py), so the runtime and Django must agree on these things. This is the last schema
-- change written as SQL here: the next ones are Django migrations (agentco/apps/<app>/migrations/), once the runtime
-- starts through Django and applies them itself (decisions/015, phase 2).
--
-- 1. Password hashes in Django's format: the scheme's name, then the PHC string ("argon2$argon2id$v=19$m=…"), which
--    Django's Argon2 hasher and agentco/auth/passwords.py both read. The old form had no name ("$argon2id$…");
--    the rare scrypt hashes (a server whose cryptography had no Argon2id) become "phc_scrypt$scrypt$…" and move to
--    Argon2id at the next sign-in.
ALTER TABLE web_users DROP CONSTRAINT web_users_password_hash_check;
UPDATE web_users SET password_hash = 'argon2' || password_hash WHERE password_hash LIKE '$argon2id$%';
UPDATE web_users SET password_hash = 'phc_scrypt' || password_hash WHERE password_hash LIKE '$scrypt$%';
ALTER TABLE web_users ADD CONSTRAINT web_users_password_hash_check
  CHECK (password_hash IS NULL OR password_hash ~ '^[a-z][a-z0-9_]*\$[a-z0-9-]+\$');   -- a hash; never a password

-- 2. A session keeps Django's session data next to its row (who signed in, through which backend, the CSRF secret).
--    Still only the SHA-256 of its key is stored, never the key: a copy of this table cannot be used to sign in.
ALTER TABLE web_sessions ADD COLUMN data jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (length(data::text) <= 16384);

-- 3. A user name and a session's token are unique fields: their unique indexes become unique constraints (the same
--    index under the same name), as Django expects of a unique field.
ALTER TABLE web_users ADD CONSTRAINT web_users_username UNIQUE USING INDEX web_users_username;
ALTER TABLE web_sessions ADD CONSTRAINT web_sessions_token UNIQUE USING INDEX web_sessions_token;

-- 4. Index names within Django's 30 characters (the one longer name).
ALTER INDEX participant_identities_participant RENAME TO identities_participant;
