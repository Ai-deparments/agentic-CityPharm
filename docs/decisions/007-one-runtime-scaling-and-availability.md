# 007 — One runtime per company; how it scales and how it fails over

Status: accepted (2026-10).

## Context

A load balancer in front of several app servers is the usual way to scale a web app. It does not apply as is here:

- **Telegram long polling allows one consumer per bot token.** A second process polling the same bot gets
  `409 Conflict`; two processes would also answer one chat out of order and run every schedule twice.
- **The work is waiting, not computing.** An answer takes seconds of model time and milliseconds of our CPU and
  database time (load-testing.md). What limits a company is how many questions are answered at once (workers) and
  the model provider's rate limits — not one server's CPU.
- Some state still lives in the process: the chat a bare `/ceo` switched to, Telegram menus, HTTP streams.

## Decision

**One runtime process per company**, enforced: it takes a PostgreSQL advisory lock at start and refuses to start if
another runtime of the same company holds it. Inside it, the work is parallel: per-front worker pools (each chat's
messages in order, chats in parallel), a database connection pool, the scheduler in its own thread.

Capacity comes from concurrency inside the process (`concurrency:` per front; `DATABASE_POOL_MAX`), sized from the
load test. The real ceiling is the model provider's rate limit for the company's API key: raise the key's tier before
raising workers.

## Failure and recovery

| What fails | What happens |
|---|---|
| The runtime crashes or the server reboots | systemd/launchd restarts it; the inbox gives back what was not answered (005) |
| PostgreSQL restarts | the pool replaces dead connections; Telegram updates wait (not lost) until it is back; `/v1/health` says 503 meanwhile |
| The model API is down or slow | questions fail with a clear message after the SDK's retries (`ANTHROPIC_TIMEOUT`, `ANTHROPIC_MAX_RETRIES`); nothing else stops |
| Telegram is down | polling backs off (2 s … 60 s); updates stay at Telegram (24 h) |
| The disk or server is lost | the nightly backup (database + folder), kept off the server with `backup.copy_command`, restored on a new server (docs/backups.md) |

## When one server is not enough (the scale-out path, not built yet)

1. **Managed PostgreSQL** (with its own replicas and failover) instead of the database on the app server — the first
   step for availability, and nothing in the code changes: only `DATABASE_URL` (plus `DATABASE_DIRECT_URL` for the
   lock when a pooler is in between, 004).
2. **Telegram webhooks instead of polling**: Telegram calls an HTTPS endpoint behind a load balancer; any number of
   stateless runtimes write the update to the inbox and answer 200; workers claim inbox rows per chat with
   `SELECT … FOR UPDATE SKIP LOCKED` (per-chat order kept by claiming one chat at a time).
3. Move the remaining in-process state (switched agent per chat, people's permissions) into the database.
4. A shared rate limiter for the model API (one company's key has one limit, however many processes use it).

Only 1 helps availability without new code; 2–4 are needed when one process with tens of workers is not enough, which
at today's measurements is far beyond any single company's traffic.

## Alternatives considered

- **Two active runtimes behind a load balancer now.** Duplicate polling (409), schedules run twice, chats out of
  order — the problems the single-instance lock prevents.
- **Active/passive pair with automatic failover.** Restart-on-failure on one server plus a restorable backup gives
  minutes of recovery at almost no complexity; a hot standby is justified only with a contract that demands it.

## Revisit when

A company needs more than ~100 answers in flight at once, a contract requires zero-downtime upgrades, or we host many
companies ourselves.
