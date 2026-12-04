-- Indexes for what the runtime asks every half minute or every day, found missing in the v0.3 review:
-- the follow-ups due now (only open ones are ever asked for), and usage by time (cost reports, the budget window).
-- BRIN on usage.ts: rows are appended in time order, so a few kilobytes cover millions of rows.
CREATE INDEX IF NOT EXISTS followups_due ON followups (due) WHERE done = 0;
CREATE INDEX IF NOT EXISTS usage_ts ON usage USING brin (ts);
