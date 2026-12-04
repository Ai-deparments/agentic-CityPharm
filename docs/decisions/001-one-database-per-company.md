# 001 — One PostgreSQL database per company

Status: accepted (2026-10). Applies to every install.

## Context

The platform installs one AI company per client. Clients are businesses whose chats, salaries, contracts and sales
must never be seen by another client, and our business promise is "your data stays on your server". There are tens of
clients, each with tens to a few thousand people, not millions of tiny tenants.

## Decision

Each company has its own PostgreSQL database and its own login (`agentco_<id>`), normally on its own server, reached
through `DATABASE_URL` in its `.env`. The platform's code has no notion of "tenant": a running runtime only ever knows
one company.

## Alternatives considered

| Option | Why not (here) |
|---|---|
| One shared database, a `tenant_id` column on every table (with row-level security) | The cheapest to run at thousands of tenants, but one missing `WHERE tenant_id` (or one RLS policy mistake) leaks one client's data to another; one database is a single point of failure and a noisy neighbour for all; restoring or deleting one client is surgery; it breaks "your data stays on your server". |
| One database, a schema per company | Still one server and one failure domain for everyone; migrations fan out anyway; no real isolation of resources or credentials. |
| One database per company (chosen) | Strongest isolation (credentials, backups, restore, deletion, resources), simplest code, matches the per-server install. Costs: N databases to migrate, back up and watch — handled by the runtime itself (migrations on start, nightly backups, `agentco doctor`). |

## Consequences

- Cross-client analytics never come from production databases. If we need fleet numbers, each install reports
  aggregates on purpose (and only what the contract allows).
- Upgrades migrate each database when its runtime starts (004).
- If we ever host many small clients ourselves, the next step is still a database per client, on a shared managed
  PostgreSQL cluster with PgBouncer in front (DigitalOcean / Aiven style) — not shared tables. A managed cluster gives
  backups, replicas and failover per cluster; each client keeps its own database and login.

## Revisit when

We sell a hosted plan to hundreds of very small clients where a database each costs more than the client pays.
