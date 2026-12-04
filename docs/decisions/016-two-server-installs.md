# 016 — Two servers: the company's data on its server, the code on ours

Status: accepted (2026-10-30, the owner: "go unda": the database way, not SSHFS). Built the same day:
`agentco/companydata.py`, the `companydata` app, `scripts/data-server.sh`, `scripts/app-tunnel.sh`;
[two-servers.md](../two-servers.md) is the installer's guide.

## Context

What we sell: the company's data stays on its own server and we keep none of it, and the company never gets our code.
On one server both cannot hold: whoever has root on it reads both. Cheap VPSs offer no encrypted-memory machines
(AMD SEV-SNP, Intel TDX), and the clouds that do have no region in Uzbekistan, where the personal-data law expects the
data to be kept.

## Decision

1. **Two machines.** Their server holds PostgreSQL and nothing of our code; ours runs the platform. WireGuard joins
   them, opened by their server to ours (nothing at their side listens on the internet; nothing at ours answers them).
   One company per server, as before.
2. **Everything of theirs in their database.** The tables as before, plus `company_files` (every file of the
   company's data: settings, license, documents, law codes, spreadsheets) and `company_secrets` (the keys of its
   `.env`), and `backup_runs`, written by their nightly `pg_dump`.
3. **On our server, a copy in memory.** The company folder the platform works in is on a RAM disk (`/dev/shm`), made
   from the database when a program first needs it and saved back when something changes. Our disk keeps the home
   folder: the code (client packages, prompts) and a `.env` with `DATABASE_URL`, `AGENTCO_DATA=database` and keys of
   ours. `companydata.resolve` is the only place that knows; every other part still sees a company folder.
4. **Their database is not trusted to write code here.** Only the company's data names are written from it; keys whose
   names change how a program starts are dropped.
5. **Their backups are theirs.** `agentco backup` refuses a company in this mode; `agentco doctor` reads their last
   `backup_runs` row.

## Alternatives

- **A layer under every reader** (the first plan: `CompanyData` methods in place of each file read): the same result,
  but some 150 call sites changed at once. The copy in memory keeps them as they are; the plan's steps 1–5 became
  this one module.
- **SSHFS** (their folder mounted on ours): hangs when the link drops, needs a login on their server, slow, caches
  changes, no transactions.
- **Files through an API of ours on their server**: our code on their server again.
- **Encrypted-memory machines**: not on the VPSs we can buy there.

## Consequences

- Every answer makes 34–44 database round trips in a row (measured, docs/load-testing.md): the servers must be in
  the same city, best the same provider; `agentco doctor` shows the round trip.
- The company's documents must fit in our server's memory (a RAM disk takes half of it by default).
- A change made in the last 2 seconds before a crash of our server can be lost; settings pages save at once.
- Their root can read their keys and change their data: theirs to do. A change made directly in their database
  reaches us after `agentco data reload` or a restart.
