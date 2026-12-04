-- The operational tables every company has had since v0.1 (audit, approvals, usage, memory, follow-ups, schedule
-- slots, invites). Written with IF NOT EXISTS so that a database made before versioned migrations is adopted as it
-- is: on such a database this file only adds the columns newer versions need.
CREATE TABLE IF NOT EXISTS audit (id BIGSERIAL PRIMARY KEY, ts DOUBLE PRECISION, agent TEXT, kind TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS approvals (id BIGSERIAL PRIMARY KEY, ts DOUBLE PRECISION, agent TEXT, approver TEXT, action TEXT,
  amount_uzs BIGINT, reason TEXT, status TEXT DEFAULT 'pending', decided_by TEXT, decided_ts DOUBLE PRECISION, payload TEXT);
CREATE TABLE IF NOT EXISTS usage (id BIGSERIAL PRIMARY KEY, ts DOUBLE PRECISION, day TEXT, agent TEXT, model TEXT,
  input_tokens BIGINT, output_tokens BIGINT, cache_read BIGINT, cache_write BIGINT, cost_usd DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS memory (id BIGSERIAL PRIMARY KEY, ts DOUBLE PRECISION, agent TEXT, department TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS followups (id BIGSERIAL PRIMARY KEY, ts DOUBLE PRECISION, agent TEXT, due TEXT, task TEXT,
  done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS schedule_runs (key TEXT PRIMARY KEY, last_run TEXT);
CREATE TABLE IF NOT EXISTS invites (code TEXT PRIMARY KEY, name TEXT, role TEXT, approver_for TEXT, created DOUBLE PRECISION,
  expires DOUBLE PRECISION, used_by BIGINT, used_at DOUBLE PRECISION);

ALTER TABLE invites ADD COLUMN IF NOT EXISTS fronts TEXT;
ALTER TABLE invites ADD COLUMN IF NOT EXISTS can_ask TEXT;
ALTER TABLE approvals ADD COLUMN IF NOT EXISTS payload TEXT;
ALTER TABLE followups ADD COLUMN IF NOT EXISTS allowed TEXT;   -- whom the person it was scheduled for may reach (JSON)

CREATE INDEX IF NOT EXISTS usage_day ON usage (day);
CREATE INDEX IF NOT EXISTS approvals_status ON approvals (status);
