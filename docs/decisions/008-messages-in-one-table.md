# 008 — Messages in one plain table

Status: accepted (2026-10-02). Supersedes [003](003-monthly-partitions-for-messages.md). Migration `0005_messages_one_table.sql`.

## Context

003 split `messages` into monthly partitions so that retention could drop a whole month instead of deleting rows.
Seen in a database viewer the day it shipped, the cost was plain: four `messages_p…` tables already, up to 16 at any
time (and one more every month, forever, with retention switched off). Looked at against this product's volume, the
benefit was small: each company has its own database, and even a very busy one writes tens of thousands of messages a
day, not millions.

## Measured (the same 5 million messages, one table; docs/load-testing.md)

| | Monthly partitions | One table |
|---|---|---|
| History before each question, p50 / p99 | 0.16 / 0.39 ms | 0.16 / 0.36 ms |
| One question's database work, 4 workers | 992 per second | 941 per second |
| … 16 / 32 / 64 workers | 632 / 634 / 634 per second | 653 / 677 / 671 per second |
| Search across all chats, 30 / 365 days | 70-265 / 488 ms | 0.4-0.6 / 0.5 ms |
| Retention: a month of old messages (394,000 rows) | 20 ms (drop the month's partition) | 12.5 s in batches of 5,000 (31,600 rows a second), then VACUUM 6 s |

Every hot query reads through an index on conversation and time, or on time alone, so its cost follows the rows it
returns, not the size of the table. The only thing partitions made faster is deleting old messages: a busy company's
nightly cleanup (one day, about 25,000 messages) takes about a second instead of a few milliseconds, at night, in
short transactions that never block the bot.

## Decision

`messages` is one plain table with a plain primary key (`id`), and indexes for what is asked of it:
`(conversation_id, created_at DESC, id DESC)` for history, pages and search in a conversation; `(created_at)` for
retention and time ranges; the partial ones for a person's messages, answer times and questions in flight; GIN for
search across chats. Retention deletes rows older than the cutoff every night in batches of 5,000.

With a plain key, `inbox.reply_id` became a real foreign key (`ON DELETE SET NULL`). Migration 0005 converts existing
databases in one transaction: every row is kept and ids continue after the old ones.

## What partitions cost, and are gone with them

- up to 16 extra tables in every database viewer (more with retention off);
- a primary key that had to include the date, so nothing could point at a message with a foreign key;
- a special restore path (`pg_restore --clean` cannot replace a partitioned table);
- a failure mode: if a month's partition could not be made in time (a lock held at the start of a month), that
  month's messages could not be stored at all;
- about 100 lines of partition upkeep to own and test.

## Revisit when

One company writes around a million messages a day, or the nightly cleanup takes minutes. Then partition again, with
003's lessons: attach new months with `ATTACH PARTITION` (never `CREATE TABLE … PARTITION OF` while the company runs,
which waits behind a backup), and keep the monthly parts in their own schema so viewers show one `messages` table.
