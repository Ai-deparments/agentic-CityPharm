-- Today's spending (the budget check) read from the index alone (an index-only scan), without visiting the table's
-- rows: found by the load test (docs/load-testing.md), where 100 000 model calls a day made each check cost 6-14 ms.
-- (The runtime also keeps a running total now, so the check reaches the database at most every few seconds.)
CREATE INDEX IF NOT EXISTS usage_day_cost ON usage (day) INCLUDE (cost_usd);
DROP INDEX IF EXISTS usage_day;
