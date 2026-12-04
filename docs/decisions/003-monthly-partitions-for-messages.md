# 003 — Messages partitioned by month

Status: **superseded by [008](008-messages-in-one-table.md)** (2026-10-02, the same day): kept as the record of why it
was tried and why it was undone.

## Context

Messages are append-only, read mostly by recency, and must be deleted after a retention period. A busy company writes
tens of thousands a day; a customer-facing bot, far more. Deleting a month of rows from one big table is slow, leaves
dead rows for VACUUM, and bloats indexes.

## Decision

`messages` is a declaratively partitioned table, `PARTITION BY RANGE (created_at)`, one partition per month in UTC
(`messages_p2026_10`).

- **Retention drops whole months** (`DROP TABLE`: milliseconds, no bloat), and deletes the rest of the boundary month
  in batches of 5,000 by `ctid` (short transactions).
- **Partitions are made ahead** (this month and the next 3) when the runtime starts and every night, never by an
  insert. A write that finds no partition (a runtime that was off for months) makes it and retries once.
- **Made with `CREATE TABLE … (LIKE messages …)` + `ATTACH PARTITION`**, not `CREATE TABLE … PARTITION OF`. Tested:
  `PARTITION OF` needs an `ACCESS EXCLUSIVE` lock on `messages`, so it waits behind a running backup — and every insert
  then waits behind it, stopping the bot for the length of the backup. `ATTACH` needs only `SHARE UPDATE EXCLUSIVE`
  and goes through. Both take a 3-second lock timeout and an advisory lock (two runtimes starting at once raced on the
  same partition name — found by the tests).
- Every hot query carries a time bound, so PostgreSQL reads only the partitions it needs (`EXPLAIN` in the load test).

## Alternatives considered

- **One table, DELETE in batches.** Works at small sizes; at millions of rows a month it means long VACUUMs and
  bloated indexes, and its cost grows with the table.
- **pg_partman.** Does the same partition upkeep, but is an extension that must be installed on every client server
  (and is not on every managed PostgreSQL). Ours is 60 lines.
- **Daily partitions.** Too many tables for little gain at this volume.

## Consequences

- The primary key is `(id, created_at)` — a partitioned table's unique keys must include the partition key — so other
  tables cannot point at a message with a plain foreign key (the inbox keeps `reply_id` as a number).
- `pg_restore --clean` cannot replace a partitioned table in place (it drops a partition's inherited key on its own,
  which PostgreSQL refuses). `agentco backup restore` therefore drops the partitioned tables itself and runs the restore
  script in one transaction with psql: all or nothing, as before.
- Two kinds of DDL against `messages` are avoided while the company runs: `PARTITION OF` (see above) and
  `DETACH … CONCURRENTLY` (interrupted, it leaves the partition invisible until finalized).

## Revisit when

A single month passes ~50 GB (then weekly partitions), or analytics need years of data at once (then a summary table
per day, refreshed nightly).
