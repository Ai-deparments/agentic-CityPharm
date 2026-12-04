# The company's database (PostgreSQL)

PostgreSQL is the platform's only database. Each company, on its own server, gets its own database and its own
login:

```
agentco_<company id>      the database, owned by the role agentco_<company id> (a random password)
DATABASE_URL=postgresql://agentco_<id>:<password>@127.0.0.1:5432/agentco_<id>      in the company's .env (mode 600)
```

The data lives in PostgreSQL's own storage (`/var/lib/postgresql` on Linux, `/opt/homebrew/var/postgresql@17` on a Mac).
It is never in the platform folder or in the company folder. The company folder keeps only settings (`company.yaml`),
secrets (`.env`), documents (`knowledge/`), logs and run state.

## What is stored

| Table | What |
|---|---|
| `participants`, `participant_identities`, `chats`, `conversations`, `messages` | every message in and out, with who, where and which agent ([conversations.md](conversations.md)) |
| `runs` | the work behind each answer: status, steps, tools, tokens, cost; delegations as child runs |
| `inbox` | incoming Telegram updates and API requests, journaled before they are answered (7 days) |
| views `question_answers`, `activity`, `flagged_messages` | what people ask, how it was answered, what looks wrong — for a database viewer ([conversations.md](conversations.md#monitoring-what-people-ask-how-it-is-answered-what-looks-wrong)) |
| `audit` | tool calls, approvals, refusals, joins, errors |
| `usage` | tokens and cost of every model call (the daily budget is counted from it, in the company's timezone) |
| `approvals` | spending and data-change requests and their decisions |
| `memory` | notes agents saved with `remember` |
| `followups`, `schedule_runs` | reminders and which scheduled task already ran |
| `invites` | one-time invite links and who used them |
| `schema_migrations` | which migrations this database has |
| `knowledge_chunks`, `knowledge_files` | the company documents' search index (PostgreSQL full-text search), from the `knowledge` package |

Packages keep their own tables in the same database (`app.migrate(...)`, then `app.store.execute` / `app.store.query`
/ `app.store.transaction()` with `%s` placeholders).

How long things are kept: company.yaml `retention:` (messages and runs 365 days, the audit log 730; 0 = forever),
deleted every night ([conversations.md](conversations.md#retention)).

## The schema and its upgrades

The schema is Django's ([decisions/015](decisions/015-django.md)): each app's models (`agentco/apps/<app>/models.py`,
where every table, column, CHECK, index and foreign key is written) and its migrations
(`agentco/apps/<app>/migrations/`), applied by Django's `migrate` when the runtime (or any `agentco` command that opens
the database) starts, each once, recorded in `django_migrations`. Its first step (`core.0001_legacy_schema`) applies the
runtime's older SQL migrations (`agentco/runtime/migrations/0001–0010`, recorded in `schema_migrations`), so a
database made before Django is adopted as it is. Upgrading the platform upgrades each company's database on its next
start; two runtimes starting at once never migrate together (an advisory lock). A schema change is a model change and
a new Django migration (`./manage.py makemigrations`), never an edit of one that already ran. Why:
[decisions/004](decisions/004-pool-and-versioned-migrations.md), [decisions/015](decisions/015-django.md).

The queries are the models' too: each app's `managers.py` (`Message.objects.recent(…)`, `Approval.objects.claim(…)`;
the monitor page's in `apps/monitor/managers.py`). The runtime reaches them through its Store
(`agentco/runtime/store.py`), which says which database and keeps the connections short. The monitor's Store is
read-only (`read_only=True`): its connections set `default_transaction_read_only`, so PostgreSQL refuses a write.

`messages` is one table, read through indexes on conversation and time, so a query's cost depends on how many rows
match, not on how many there are ([decisions/008](decisions/008-messages-in-one-table.md)).

## Connections

The runtime keeps a pool of connections (Django's, through psycopg_pool: `DATABASE_POOL_MAX`, default 10 — enough for
dozens of people asking at once: a question holds a connection for milliseconds, see [load-testing.md](load-testing.md)).
Each call borrows one and gives it back at its end. A connection the server dropped is replaced before it is used, so
a PostgreSQL restart needs no runtime restart.

| Setting (.env) | Default | When |
|---|---|---|
| `DATABASE_POOL_MAX` | 10 | more fronts and workers than usual |
| `DATABASE_POOL_MIN` | 1 | connections kept open while idle |
| `DATABASE_PREPARE=off` | on | behind PgBouncer older than 1.21 in transaction mode |
| `DATABASE_DIRECT_URL` | `DATABASE_URL` | when `DATABASE_URL` goes through a transaction-mode pooler: a direct connection for the runtime's single-instance lock |

**Tuning a client server's PostgreSQL** (defaults are tiny: `shared_buffers=128MB`): set `shared_buffers` to about a
quarter of RAM, `effective_cache_size` to about half, `work_mem` 16MB, then restart PostgreSQL. A managed PostgreSQL
(DigitalOcean, AWS RDS …) works the same: put its `DATABASE_URL` in `.env`; it brings backups and failover of its own.

## Creating it

`./install.sh` → the setup wizard checks that PostgreSQL is running and creates the company's database right after
saving the company. By hand:

```bash
./bin/agentco db create        # the role, the database and the tables; DATABASE_URL goes into .env
./bin/agentco db               # connection, version, rows per table (the password is never shown)
```

**Install PostgreSQL on a new server:**
- Linux: `sudo apt-get install -y postgresql && sudo systemctl enable --now postgresql`.
- macOS: `brew install postgresql@17 && brew services start postgresql@17`.

On Linux, only the `postgres` system user can create databases. Setup and `db create` then run the statements as that
user themselves — through sudo, which asks for your password once (as root, directly) — passing them on stdin, so no
file with the password is written. Only when that is impossible (no sudo rights) do they write the statements to
`run/create-database.sql` (readable only by you) and print the one command to run:
`sudo -u postgres psql -v ON_ERROR_STOP=1 < run/create-database.sql`. Delete that file afterwards: it holds the password.

`./install.sh` installs PostgreSQL itself when it is missing (apt on Linux, Homebrew on a Mac), after asking.
Another database server, such as a managed one, works too: put its `DATABASE_URL` in `.env`.

## Backups and moving

The running company backs itself up every day, database and folder together: `./bin/agentco backup` (one now),
`backup list`, `backup check` (proves the newest restores), `backup restore FILE`. To move a company to another server,
install the platform there and restore its newest backup: the restore makes the database and a new login itself.
Details, and how to keep a copy off the server: [backups.md](backups.md).

## Companies from before PostgreSQL

Their data was a file, `client-<id>/data/<id>.db`. Create the database, then bring the file in once:

```bash
./bin/agentco db create
./bin/agentco db import-sqlite ~/agentco/client-<id>/data/<id>.db
```

Rows that are already there are skipped, so running it twice is safe. The old file is left untouched: delete the
`data/` folder yourself once everything looks right.

## Docker bundles

The bundle's `docker-compose.yml` runs PostgreSQL as the `db` service, on its own volume. The runtime connects to it
with `DATABASE_URL` built from `POSTGRES_PASSWORD`, so `.env` needs only that one password.

## Tests and the load test

The tests use a real PostgreSQL too. Each run makes a throwaway database, gives every test its own schema in it, and
drops it at the end. They need a local server where this user may create databases (a Homebrew install on a Mac
allows that), or `AGENTCO_TEST_DATABASE_URL` pointing to one. `scripts/loadtest.py` fills its own database
(`agentco_loadtest`) with a year of messages and measures every hot path: [load-testing.md](load-testing.md).
