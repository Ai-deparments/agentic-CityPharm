# Roadmap

## Done

**v0.1**
- Marketplace with the full reference architecture (20 departments, 100 agents), coverage status and source repository for every agent.
- Installer: per-company switches for departments and single agents, copies (per branch / per category), industry templates, connector modes, plan with errors and cost, deployment bundle.
- Runtime: tool loop per agent, delegation, approvals with UZS limits, write-tool approvals, daily budget, schedules, Telegram groups with per-sender identity, MCP server for the CEO layer.
- Framework: packages with hooks (tools, context, events, commands, schedules, tables), `agentco add/remove/make`, the knowledge (RAG) package; `agentco new` (any company from a description).
- BILLZ connector (mock, from an old project) usable in-process and as an MCP server. Web app with the Install page, EN/UZ.

**v0.2 — plug and play**
- `./install.sh` (one command, everything in `.venv`) and the 8-step `agentco setup` wizard in EN/UZ: live Claude key check, Claude-suggested departments, Telegram bot + automatic owner linking + group → department mapping, documents, a first real question, start.
- `agentco start / stop / restart / status / logs / ask / doctor`, auto-start on boot (systemd on Linux, launchd on macOS), heartbeat, automatic rebuild when anything changes.
- Safer defaults: secrets only in the company's `.env` (mode 600), MCP endpoint on 127.0.0.1, clear errors instead of tracebacks (in the terminal and in Telegram), Cyrillic names handled.
- 50 tests.

**v0.3 — ready for a first client**
- Clients' systems: contracts for all 15 capabilities, 21 connectors, demo data for every one (marked demo, and agents
  say so); real modes for BILLZ, MoySklad, hh.uz, Instagram, Meta ads, Higgsfield and speech-to-text; `agentco make
  connector` and `agentco check`.
- Selling: `agentco quote` and signed licenses (`agentco license issue`); an install runs only what its license covers
  (licenses switched off since 2026-10-20: docs/licenses.md).
- Voice messages; marketing (Instagram statistics, comments and publishing, Meta ads with approvals and money limits in
  code, images and videos from Higgsfield sent as files). A write tool runs only after a person approves the exact call.
- Permissions: whom each person may ask (`can_ask`), set on invite and enforced on delegation too.
- The data layer: a versioned schema and pooled connections for each company's PostgreSQL database; nightly backups
  with `backup check`, restore on the same or a new server.
- Conversations: every message kept; agents remember their conversation and search older ones; nothing lost on a
  restart, nothing paid twice on an app's retry; views for reviewing who asks what, with suspicious requests flagged;
  only the company deletes messages; measured with 5 million messages (docs/load-testing.md, docs/decisions/).
- CI on Ubuntu 22.04/24.04 and macOS × Python 3.9/3.12/3.13; `scripts/smoke_install.sh`; guides for installers in EN and
  UZ (docs/install-for-a-client.md) and for developers (docs/developers.md). About 220 tests.

**v0.4 — installed by clicking**
- The setup page in the browser (`agentco setup --web`, `install.sh --web`): the terminal wizard's own steps as forms,
  the company's zip from the office, its license and documents uploaded, start / stop / restart, the full check,
  backups and the log. It listens on 127.0.0.1 behind a one-time key and opens on the installer's computer through an
  SSH tunnel.
- A QR code of the bot under the owner's link, for the owner's phone camera (`agentco/qr.py`, standard library).
- The installer's part on the server is now: copy one file, connect with `ssh -L`, paste one line, then click. About
  250 tests.

**v0.5 — web pages for staff, checked answers, Django** (branch `django`; not released yet)
- Web pages for staff, always on: sign-in with web accounts and roles (no sign-up), the monitor (live), the Data pages
  (Connections, Spreadsheets, Knowledge), Departments, Bot users, the test board; at the company's own HTTPS address
  through Caddy (`agentco ui public`); the HTTP API on the internet the same way (`agentco front public`).
- Voice answers (Gemini TTS, the company's choice); agents answer from their sources, checked in code (decisions/014);
  lex.uz codes saved by a person + its official RSS.
- Django 5.2 LTS (decisions/015): models for every table, Django's migrations own the schema, the pages' and the client
  apps' API as Django views (django-ninja, an OpenAPI document) served by cheroot, every page in React (built in our
  office: a server needs only Python 3.10+ and PostgreSQL, never Node), a read-only back office at `/admin/`, every
  security rule of the old server kept, each with its test. Python 3.9 dropped. About 390 tests + 670 for the pages.

## Before the first client goes live

- **A real Claude API key** has not run a company yet (only the subscription, for our testing), and the setup page — the
  whole Django version — has run on a Mac only: do the first install of [install-for-a-client.md](install-for-a-client.md) on an Ubuntu server
  with a real key, and watch a day of use.
- **The key's rate tier**: a new Anthropic key allows about 50 requests a minute. Raise the tier with credit, or set the
  front's `concurrency: 4`.
- **The HTTP API on the internet**: an app now acts only for the people its front lists (`acts_for`), the owner and
  approvals only when switched on, and `agentco front public` puts the API on HTTPS through Caddy — but that has never
  run on a real server with a real domain: try it once. Signed per-user tokens only when an app needs them.
- **The MCP server has no login.** It listens on 127.0.0.1 only and decides no approvals unless
  `AGENTCO_MCP_APPROVALS=on`; give it a key before Open Executive runs anywhere else.

## Next, in order (each step leaves something installable)

1. **Run the fast-food pilot profile on a server** with the runtime + Open Executive; verify the MCP bridge, Telegram groups and schedules.
2. **Real POS connector for the first fast-food client** once their system is known (iiko / R-Keeper / Poster), with the same tools as `billz`.
3. **Real modes against live keys**: BILLZ, MoySklad, Odoo, Instagram, Meta ads and Higgsfield were built from the
   official docs and checked against fake APIs; verify each with a client's key (the first client: BILLZ and Odoo; its working
   BILLZ scripts are in an old project's data, not downloaded yet). iiko, 1C, amoCRM, Faktura.uz,
   Didox, Verifix, Hikvision and EZVIZ have real calls built the same way (2026-10-13, docs/integrations.md): verify
   them too. Then real calls for Bitrix24 and the banks.
4. **Port the ready modules** (one PR each):
   - `lexuz` connector + Yuridik agents ← the old legal assistant (FTS5 corpus, citation check)
   - `inspections` connector ← the old service project (checklists as data per industry, defects, PDF acts)
   - Ta'minot / Ombor engine ← the old procurement project (purchase formula, offers, transfers, turnover) as connector tools
   - Moliya ← the old finance agents (treasury, approvals, receivables, forecast) and their bank statement readers
   - Loyiha ← the old coordination project (stage templates, agent registry → COO)
   - Kreativ ← the old creative agent's skills (Higgsfield images and videos are done; the long-video studio is not)
   - SMM / Bozor razvedkasi ← the old news agent's pipeline
   (Which old project each comes from is kept by the platform team, outside every repository.)
5. **DWH v1**: connector syncs → raw → marts (sales, stock, purchases, cash, shifts, tasks) → metrics; CEO brief and BI agents read it.
6. **Telegram**: done for now: inline Approve / Reject buttons, voice messages in and voice answers out (docs/voice.md).
7. **Conversations**: topic and risk labels by AI; summaries of very long conversations.
8. **Move the first clients off the old shared machine**, each to its own `client-<id>` repository.
9. **Workflow Studio**: self-host n8n with our nodes.

## Decisions taken

- Python for the platform (Open Executive is Python); modules in other languages sit behind MCP.
- One server per client; API key per client (or the owner's Claude subscription, when the owner chooses it:
  2026-10-20); each company's own PostgreSQL database.
- Open Executive unmodified as the optional CEO layer; fork only when a patch is needed.
