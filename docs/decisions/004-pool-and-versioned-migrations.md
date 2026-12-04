# 004 — A connection pool and versioned migrations

Status: accepted (2026-10).

## Context

The store was one psycopg connection behind one lock, shared by every Telegram worker, the HTTP API and the scheduler.
Two problems with it:

1. **A single point of failure inside the process.** When PostgreSQL restarted (an upgrade, a failover, a network
   blip), that connection died and every database call failed until someone restarted the runtime, while the process
   looked alive.
2. **One line for everyone.** Every query of every thread waited for the one before it.

The schema was `CREATE TABLE IF NOT EXISTS` plus "add these columns if missing", run on every open. There was no record
of what a database had, no way to change a column type, and every `agentco status` took table locks for its checks.

## Decision

**Pool.** `psycopg_pool.ConnectionPool` (`DATABASE_POOL_MAX`, default 10; `check_connection` before handing a
connection out). A dropped connection is replaced before it is used; threads work in parallel. `Store.execute` returns
its rows already fetched (the connection goes back to the pool at once); `Store.transaction()` gives packages atomic
blocks. `Store.ping()` backs the API's health check.

**Migrations.** `agentco/runtime/migrations/NNNN_name.sql`, applied in order when a store opens, each in its own
transaction, recorded in `schema_migrations` with a checksum:
- `0001_core` adopts databases made before this (all `IF NOT EXISTS`), so existing companies upgrade in place;
- a transaction-level advisory lock: two runtimes starting at once apply each migration once (tested with six);
- `lock_timeout` 10 s, retried 6 times: a migration never queues the company's queries behind it for long (a backup
  holds its tables for its whole run);
- an applied migration whose file changed is reported, not ignored: schema changes are new files;
- `-- migrate: no-transaction` as a first line for the rare migration that cannot run in a transaction
  (`CREATE INDEX CONCURRENTLY` on a big table).

## Alternatives considered

- **Reconnect-and-retry around one connection.** Fixes failure 1, not 2, and retrying a write blindly can do it twice.
- **Alembic / an ORM.** A real option for an ORM-based codebase; ours is plain SQL with `%s` placeholders, and a
  50-line runner with an advisory lock covers what we need without a new dependency and a second way to write SQL.

## Consequences

- `psycopg-pool` is a runtime dependency (`pyproject.toml`).
- **PgBouncer in transaction mode** (or a managed pool such as DigitalOcean's) works: migrations use transaction-level
  locks. Set `DATABASE_PREPARE=off` for PgBouncer older than 1.21 (no server-side prepared
  statements). The runtime's single-instance lock (007) is a session lock: give it a direct connection with
  `DATABASE_DIRECT_URL`.
- Packages still create their own tables with `app.migrate(...)` on every start (idempotent DDL). Giving packages
  numbered migrations in the same `schema_migrations` table is planned.

## Revisit when

A company's runtime needs more than ~30 database connections (then PgBouncer in front, not a bigger pool).
