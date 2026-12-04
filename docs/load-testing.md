# Load testing

`scripts/loadtest.py` measures the conversation system the way a company uses it: the database after a year of busy
use, and the runtime answering people while the model takes seconds per answer. Run it before a release that touches
the runtime or the data layer, and on a client's server before a large company goes live.

```bash
.venv/bin/python scripts/loadtest.py                            # everything: 5 million messages (≈ 3 min to seed), ≈ 25 min
.venv/bin/python scripts/loadtest.py --only db --reuse          # the database scenarios again, on the data already there
.venv/bin/python scripts/loadtest.py --only e2e                 # the runtime scenarios only
.venv/bin/python scripts/loadtest.py --messages 200000 --quick --time-scale 0.1    # a small, fast run
```

It makes its own database (`agentco_loadtest`, on `AGENTCO_TEST_DATABASE_URL` like the tests), never touches a
company's, and writes `loadtest-results.json` plus a report.

## Method

**Part A, the database.** A year of one busy company, written with `COPY`: N messages (default 5 million) in 12
messages over 12 months, 2,500 participants, 5,300 conversations with a long tail (a few very busy, most quiet), questions
mostly in working hours, answers 2-300 s after them, 2 % failed, with their runs and usage rows. Then:

| Scenario | What it measures |
|---|---|
| write path, 1-64 workers | everything the runtime does in the database for one question (journal, open, history, budget checks, run, two usage rows, a tool audit, the answer, journal close: 15 statements), as fast as it goes |
| burst | 3,000 questions arriving at once on 32 workers: time until each is done |
| history, search, pages, analytics | the read paths at full size: the history window, search in one conversation (common, rare, no words), search across all chats, keyset vs OFFSET pages, `stats` for 1, 30 and 365 days |
| query plans | `EXPLAIN (ANALYZE, BUFFERS)` of every hot query: which indexes it uses, any sequential scan of `messages` |
| retention | the oldest month deleted by timestamp in batches of 5,000 (what the nightly upkeep does), then VACUUM |
| connections killed | every database connection killed twice while 16 workers write: errors during, errors after |

**Part B, end to end.** The real Engine, CompanyAPI, Telegram gateway and HTTP API front, with a fake model that
answers after a log-normal delay (median 2.5 s, p95 ≈ 6.7 s: a short Sonnet answer; one question in five takes a
second step with a tool) and a fake Telegram API that takes 50 ms per call:

| Scenario | What it measures |
|---|---|
| Telegram burst | 300 messages from 150 people at once, at 6, 16, 32 and 64 workers: time until each person has the answer |
| Telegram steady | a Poisson stream of 1, 3 and 6 messages a second for a minute, 16 workers: waiting time in a normal busy hour |
| HTTP API burst | 100 apps asking at once, the front answering 4, 16 or 32 at a time; the rest get 429 and retry |

Measured for each: answers per second, p50/p95/p99/max latency, error rate, the database's commits per second, cache
hit ratio and connections, and this process's CPU and memory.

## Results (2026-10-02)

Apple M4 (10 cores), PostgreSQL 17 **on its default settings** (`shared_buffers` 128 MB: what a fresh Ubuntu server
has), the runtime and the database on the same machine. Data: **4,949,865 messages** (2.5 million questions), 5,301
conversations, 2,500 participants, 2.5 million runs and usage rows; a 4.1 GB database (messages 3.1 GB), seeded in
171 s. "Before" is the first run; "after" is the run after fixing what the first one found.

### The database

| Scenario | Before | After |
|---|---|---|
| One question's database work (15 statements), 1 worker | p50 4.6 ms · 221/s | **p50 2.1 ms · 460/s** |
| … 4 workers | p50 7.0 ms · 551/s | **p50 4.0 ms · 992/s** |
| … 16 / 32 / 64 workers (pool of 10) | 541 / 416 / 354 per second: worse with more workers | **632 / 634 / 634**: flat |
| A burst of 3,000 questions on 32 workers | all done in 10.2 s | **4.9 s** |
| Every connection killed twice under load | 0.28 % of questions failed | **0.09 %**; 0 errors right after both times |
| History window before each question | p50 0.16 ms · p99 0.43 ms | p50 0.16 ms · p99 0.39 ms |
| `search_history` in one conversation, a common word | p50 0.25 ms · **p95 160 ms** | **p95 0.73 ms** |
| … a rare word / no words | p95 1.0 / 1.1 ms | p95 1.3 / 0.8 ms |
| Search across all chats (operator), 30 days / 365 days | 54-197 ms / 484 ms | 70-265 ms / 488 ms |
| `agentco conversations` analytics, 30 days / 365 days | 0.9 s / 7.3 s | 1.1 s / 7.3 s |
| A page of a conversation: keyset, last of 200 pages / OFFSET, page 200 | 0.28 ms / 2.5 ms | 0.28 ms / 2.3 ms |
| Retention: a whole month dropped / the same deleted row by row | 7 ms / ≈ 3 s + VACUUM | 20 ms (314k rows) / ≈ 1.1 s + VACUUM |

### End to end (model: median 2.5 s, p95 6.7 s)

| Scenario | p50 | p95 | Notes |
|---|---|---|---|
| Telegram, 300 messages at once, **6 workers** (the old default) | 85 s | **177 s** | CPU 2 %, ~60-95 MB, ≤ 9 database connections |
| … **16 workers** (the new default with an API key) | 33 s | **66 s** | |
| … 32 workers | 17 s | 35 s | |
| … 64 workers | 9 s | 20 s | throughput 8.7 answers/s; CPU 7 % |
| Telegram, steady 1 / 3 / 6 messages a second, 16 workers | 3.0 / 2.8 / 9.5 s | 7.7 / 8.4 / 19.9 s | 6/s is past what 16 workers carry (≈ 4.5/s) |
| HTTP API, 100 apps at once, concurrency 4 | 41 s | 74 s | before: 13,640 "busy, retry" answers; after: 138 |
| … concurrency 16 | 11 s | 21 s | before: 2,989 retries; after: **0** |
| … concurrency 32 | 6 s | 12 s | before: 1,094 retries; after: **0** |

No scenario lost a message or an answer: every question was stored, answered and journaled (`errors 0.00 %`), except
the deliberate connection kills.

### One table instead of monthly partitions (decision 008)

The first two runs kept `messages` in monthly partitions. After seeing four `messages_p…` tables appear in a database
viewer, the same 5 million messages were loaded into one plain table and every database scenario run again:

| Scenario | Monthly partitions | One table |
|---|---|---|
| History window before each question, p50 / p99 | 0.16 / 0.39 ms | **0.16 / 0.36 ms** |
| One question's database work, 4 / 16 / 32 / 64 workers | 992 / 632 / 634 / 634 per second | 941 / **653 / 677 / 671** per second |
| A burst of 3,000 questions | 4.9 s | **4.7 s** |
| Search in one conversation, p95 (common / rare word) | 0.7 / 1.3 ms | 2.2 / 1.2 ms |
| Search across all chats, 30 days (rare / common) / 365 days | 70 / 265 / 488 ms | **0.6 / 0.4 / 0.5 ms** |
| Analytics, 30 / 365 days | 1.1 / 7.3 s | 1.6 / 7.5 s |
| Keyset page, first / last of 200; OFFSET page 200 | 2.1 / 0.3 ms; 2.3 ms | **0.3 / 0.3 ms**; 2.1 ms |
| Retention: a month of old messages (394,000 rows) | 20 ms (drop the partition) | 12.5 s in batches of 5,000 (31,600 rows/s) + VACUUM 6 s |

Filtering by time goes through an index (`messages_created`, or the conversation's index), so it costs what it
returns, not the size of the table. The one thing partitions did faster was deleting old messages: a busy company's
nightly cleanup (about 25,000 messages) now takes about a second instead of milliseconds — at night, in short
transactions. Searching across all chats got far faster: the planner now walks the time index backwards and stops at
20 matches instead of building a full-text bitmap per month.

## What the first run found, and what changed

1. **The budget check grew with the day's traffic.** `spent_today()` summed every usage row of the day, three times per
   question; at 100,000 model calls a day that is 6-14 ms each, rising all day. Now the store keeps a running total
   (its own spending added at once, the database read at most every 5 s) and the sum is an index-only scan
   (migration 0004). Result: half the database time per question, and throughput that no longer falls with more workers.
2. **Searching one conversation sometimes built a full-text bitmap of whole months.** For a common word PostgreSQL
   combined the full-text index with the conversation's index over whole months of rows. One conversation is small,
   so the query now walks its rows newest first and stops at the matches it needs: p95 160 ms → 0.7 ms.
3. **Workers, not the server, limit how fast people get answers.** Throughput grows almost linearly with workers while
   CPU stays under 7 % and database connections under 13: an answer is seconds of waiting for the model. The default
   is now 16 workers per front with an API key (4 with the subscription, where each answer is a `claude` process),
   set per front with `concurrency:`.
4. **The HTTP API's limit of 4 made apps hammer it.** An instant 429 made 100 apps send 13,640 retries in 80 s. Now a
   question waits up to 20 s for a free slot before 429, which carries `Retry-After`; the default limit is 16.
5. Measured, fine as they are: the history window (< 0.5 ms at p99 with 5 million messages), keyset pages, recovery
   from lost connections.

## Capacity: how many workers a company needs

An answer takes the model's time (here about 3.6 s on average, counting the questions that take a second step).
Workers needed for a steady load ≈ questions per second × average answer time ÷ 0.7 (leaving 30 % for bursts);
a burst of N questions at once is answered in about N ÷ workers × 3.6 s.

| Company | Load | Workers needed | With the default 16 |
|---|---|---|---|
| 300 staff, a busy morning hour, 1 question each | 0.1/s | 1 | a burst of 60 at 09:00 is answered in ≈ 15-20 s |
| A customer bot: 2,000 customers a day, 10 % in the peak hour, 5 messages each | 0.3/s | 2 | plenty of room |
| A sustained 3 questions a second | 3/s | 16 | p95 8.4 s measured; 32 for headroom |
| A sustained 6 questions a second | 6/s | 31 | not enough: p95 20 s and rising (measured) |

**The real ceiling is the model provider's rate limit, not this server.** A new Anthropic API key starts at the
lowest tier (about 50 requests a minute); 16 workers can pass that in a burst, and requests over it are retried, then
fail. Before a company goes live: raise the key's tier, or set `concurrency: 4` on its fronts until it is raised.

The database has far more room than any one company uses: about 600-1,000 questions a second of database work on
this machine, against a busy company's few per second. When a company is large, tune PostgreSQL's memory
(docs/database.md) before anything else.

## The database on another server (2026-10-30)

For two-server installs (docs/superpowers/plans/2026-10-30-two-server-install.md: the company's database on its own
server, the runtime on ours), `--only remote` runs the Telegram questions with the store behind a proxy that adds a
fixed time to every round trip and counts them:

```bash
.venv/bin/python scripts/loadtest.py --only remote --quick --time-scale 0.1    # +0, 5, 20, 50 ms; --latency-ms to choose
```

Apple M4, PostgreSQL 17 on the same machine, the model's time × 0.1 (median 0.25 s), Telegram 50 ms a call, a pool of
10 connections:

| Added a round trip | Round trips an answer (steady / burst) | Steady 2/s: p50 | … p95 | Burst of 80, 16 workers: answers a second | … p50 |
|---|---|---|---|---|---|
| 0 ms (one server) | 44 / 34 | 0.46 s | 1.08 s | 25.6 | 1.42 s |
| 5 ms | 44 / 34 | 0.70 s | 1.32 s | 18.3 | 2.27 s |
| 20 ms | 44 / 34 | 1.36 s | 1.99 s | 9.2 | 4.96 s |
| 50 ms | 45 / 34 | 2.66 s | 3.30 s | 4.5 | 10.55 s |

What it shows:
- **The round trips are one after another**, so an answer gets about 44 × the link's round trip longer (steady: +0.24 s
  at 5 ms, +0.9 s at 20 ms, +2.2 s at 50 ms). The steady stream has more than the burst because it has more new people
  (their participant, chat and contact rows are made once).
- **A burst is limited by the pool.** Each question holds a connection for its round trips, so 10 connections give
  at most about 10 / (34 × the round trip) answers a second: 4.5 a second at 50 ms against 25.6 on one server.
- **For a real answer (2.5-7 s from the model)**, 5 ms adds about a tenth or less, 20 ms about a third, and 50 ms nearly
  doubles a short one.

So both servers must be close: the same city, best the same provider. Measure `ping` between the two before
choosing them: under 5 ms is fine; up to 20 ms works for a small company (raise `DATABASE_POOL_MAX` for bursts);
more is not a two-server install. At 34-44 round trips no path needs batching first. Not measured here: documents and
spreadsheets crossing the link (step 3 of the plan), whose size, not round trips, will count.

## Not yet fast, and when it would matter

- **Analytics over a year** (7.5 s at 5 million messages): an operator command, fine today. If a dashboard ever needs
  it live, add a daily summary table refreshed by the nightly upkeep.
- **The first cleanup of a long-kept database** (switching retention on after years): about 30,000 old messages a second
  in batches, so 5 million take under 3 minutes, once, at night.
- **One runtime process** tops out at roughly 600 questions a second of database work (one Python process); far above
  need. Beyond one process, see [decisions/007](decisions/007-one-runtime-scaling-and-availability.md).
