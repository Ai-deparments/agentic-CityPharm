# Two-server installs: the code stays with us, the company's data stays with them — plan

Status: the direction is approved by the owner, 2026-10-30 ("go unda": the database way, not SSHFS). Steps 0–8 built
the same day at the owner's request ("we need it ASAP"), in one branch, as decisions/016 describes: steps 1–5 became one
module (`agentco/companydata.py`: the company folder a copy in memory of `company_files` / `company_secrets`) instead of
a layer under every reader; step 6 is `scripts/data-server.sh` + `scripts/app-tunnel.sh`; step 9 is
`agentco data connect`; the settings' versions are `agentco data history|restore`. Step 7 done too (the owner
chose it: company.yaml out of git). Not done yet: a run on two real Ubuntu servers.

## Why

What we promise when we sell: "Your data is kept only on your server. We use it only to answer a question and keep it
nowhere. People's details reach the AI masked. You never get the program's code." Root on a machine reads everything
on it, and cheap VPSs have no encrypted-memory machines, so the only way to keep both halves is two machines:

| | Their server (their own VPS account, in Uzbekistan) | Our server |
|---|---|---|
| Data | PostgreSQL: every table as today, plus the company's settings (what `company.yaml` and `company.private.yaml` hold, with their history), documents, law codes, spreadsheets, keys; its backups | nothing at rest: their data is only in memory while a question is answered |
| Code | none | Agentic, the client's packages (`client-<id>`), `.env` with only `DATABASE_URL` |
| Access | we have no login: one database user, reached only through the tunnel | — |

The tunnel is WireGuard, opened by their server to ours (nothing at their side accepts connections from outside).
On one server it is the same code: `DATABASE_URL` points to 127.0.0.1. Drafts in our office (before a database exists)
stay files, as now.

## Steps

0. **Measure first.** Count the database queries of a question (plain answer; one tool call; delegation; an
   approval; a Telegram update through the Inbox) with a query counter around the end-to-end tests, then the load
   test through a TCP proxy that adds 5, 20 and 50 ms. Write the numbers in docs/load-testing.md. If a question
   costs more than about 50 round trips, batch the worst paths before step 1.
1. **One place that knows where the company's data lives** (grow `agentco/companyfile.py` into
   `agentco/companydata.py`): `CompanyData.for_folder(folder)` gives `FolderData` (a draft: the files of today) or,
   when the folder's `.env` says `AGENTCO_DATA=database`, `DatabaseData` (the company's database). Same methods for
   both: `config()` / `write_config(data, by, why)` / `version()`; `files(area)` / `read(area, path)` /
   `write(area, path, bytes, by)` / `delete(...)` for the areas `knowledge`, `law`, `sheets`; `secret(name)` /
   `write_secrets({...})`.
2. **Settings in the database.** New app `agentco/apps/company`: `company_config` (one row per version: the whole
   document as YAML text, who, when, why; the newest is in force) with a Django migration. Every reader goes through
   `CompanyData` (today's `companyfile` callers, plus `service.py:158,199`, `setup_wizard.py:703,1113`, the
   `registry` connector). `CompanyAPI._reload` and the attendance book watch `version()` instead of a file's mtime.
   `agentco config show | history | restore <version>`. Setup imports the draft into the database and deletes it
   from our disk.
3. **Documents, law and spreadsheets in the database.** `company_files` (area, path, bytes, size, sha256, who,
   when; unique area+path). The knowledge package ingests changed rows (sha256, not mtime), the `lexuz` connector
   reads the `law` area, the `sheets` connector reads the `sheets` area (still read when asked, never copied
   elsewhere), and the Knowledge page, the Spreadsheets page and the setup page's uploads write there. Size limits
   as `agentco/files.py` has them now.
4. **Keys in the database.** `company_secrets` (name, value, who, when): never in the back office, the monitor,
   a log or an audit row (names only, as now). `envfile.write_env` and the runtime's environment go through
   `CompanyData`; the connectors keep reading `os.environ`, filled from it at start (higgsfield's token refresh
   writes back through it). Our `.env` keeps only `DATABASE_URL` and `AGENTCO_DATA`.
5. **Nothing of theirs on our disk.** The plan and `org.json` are built in memory at start (`build/` and its
   `prompts/` only in our office); every temporary file (voice, spoken answers, uploads, checks) goes in a RAM
   folder (`/run/agentco`, tmpfs); Django keeps uploads in memory within the size limit; the setup turns swap off or
   checks it is encrypted; a test proves the runtime writes no file outside that folder and the logs while it
   answers.
6. **The data server.** `scripts/data-server.sh` (a shell script, the only thing that ever runs at their side,
   run by them or once by our installer in front of them): PostgreSQL listening only on the tunnel, the database
   and its user, WireGuard with keepalive, the firewall, nightly `pg_dump` kept 14 days that records each run in a
   `backup_runs` row. The setup asks "where is the database: here or on the company's server?". `agentco doctor`
   checks the tunnel, the round-trip time and the last backup row; `agentco backup` on our server refuses a remote
   database (the backups are theirs).
7. **`client-<id>` holds only code.** Its `.gitignore` adds `company.yaml` (a draft lives only on the office
   machine until it is installed); the commit hook refuses it; the teams change an installed company's settings
   with `agentco add/remove`, the pages and `agentco config`, each change a version in the company's database.
8. **Docs, in English and Uzbek.** install-for-a-client.md (both layouts), clients-and-privacy.md (the promise and
   what makes it true), teams.md, recipes.md, mistakes.md, docs/README.md, CLAUDE.md, a decision record
   `docs/decisions/016-two-server-installs.md`.
9. **Companies already installed.** On its first start in database mode a company's files are imported (settings,
   `knowledge/`, `sheets/`, keys), a backup is checked, and the old files are removed.

## Not in it

- Encrypted-memory machines (AMD SEV-SNP, Intel TDX): not offered by cheap VPSs, and the big clouds that offer them
  have no region in Uzbekistan.
- SSHFS: it hangs when the link drops, needs a login on their server, is slow, and caches changes.
- Several companies on one of our servers: still one company per server (fronts.md).
- Protecting code installed on a client's own computer (compiling, a machine-bound license): a separate plan.
