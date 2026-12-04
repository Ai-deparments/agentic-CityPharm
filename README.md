# City Pharm — AI departments

The AI company platform installed for **City Pharm**, a pharmacy chain in Tashkent, in City Pharm's own colours and
logo ([branding/](branding/BRAND.md)). One sign-in, one menu: the platform's monitor is the only page people open, and
procurement and HR are sections of it.

| Section in the menu | What it is | Where it lives |
|---|---|---|
| Bosh sahifa (Home) | the day in big numbers, what to do today, sales by day, every section as a large button | `frontend/src/pages/monitor/bosh/` |
| Taʼminot (procurement) | today, what to order (fits a budget), ABC, idle stock, suppliers, debts, dearer purchases | pages in `frontend/src/pages/monitor/taminot/`; numbers from the department's engine in [`taminot/`](taminot/README.md) through `GET /api/taminot/<page>` |
| HR | staff, attendance, leave, pay, hiring with a recruiter bot, tasks, documents, reports (uz / ru) | the HR service in [`hr/`](hr/README.md), framed in the monitor, signed in with the same account |
| AI departments, conversations, settings | the platform itself | the root (`agentco/`, `frontend/`, `marketplace/`) |

HR runs as its own service beside the platform on the same site. The platform signs a one-minute link for the person
signed in (`agentco/apps/pages/services/hr.py`); the HR service opens a session for the account with the same login
(`hr/`: `GET /api/auth/sso`) and hides its own menu inside the frame. The settings:

| Setting | Platform | HR service |
|---|---|---|
| `HR_URL` | where the HR service answers, e.g. `https://hr.example.uz` | — |
| `HR_SSO_KEY` | the shared key, 32 characters or more | the same key |
| `HR_EMBED_FROM` | — | the platform's address, e.g. `https://app.example.uz` |

Everything here runs on **demo data**: the pharmacy staff, branches, products, sales and suppliers are invented, and no
accounting system is connected yet. Which system City Pharm keeps its sales, stock and purchases in is still to be
agreed with City Pharm; until then every procurement page says "Demo".

Before every push: `python3 scripts/public_check.py` (no keys, no other company's data, no local paths).

---

## The platform: Agent Company

An AI company for any business, installed on the client's own server: a CEO and a COO agent on top, and underneath
only the departments the client pays for — HR, procurement, finance, sales, marketing, quality, legal, analytics.
The owner and the staff talk to it in Telegram (or through the client's own app). Every agent keeps to its tools,
spending limits and each person's permissions, enforced in code, and every message is kept in the client's own
database.

> O'zbekcha: [docs/uz/README.md](docs/uz/README.md)

## Start here

| You want to | Read |
|---|---|
| **install it for a client** — no programming needed | [Installing for a client](docs/install-for-a-client.md) · [O'zbekcha](docs/uz/install-for-a-client.md) |
| **sell it**: what a client gets, the quote, the license | [Licenses and quotes](docs/licenses.md) |
| **use it** every day as the owner or the staff | [Using it in Telegram](docs/setup.md#using-it-in-telegram) |
| **develop** the platform | [Developing Agent Company](docs/developers.md) |

## What a client gets

- **AI staff by department.** 19 departments and 100 agents to choose from, switched on one by one and off again on a
  page: start with a few, add more later ([docs/departments.md](docs/departments.md)). Ready templates for retail, fast
  food and solar. Each agent has a role, a manager, its tools and its spending limit.
- **Telegram first.** One bot for everyone, or a bot per department; `/hr …` goes straight to HR; staff groups; voice
  messages, answered by voice too if the company wants (Gemini); pictures and videos from the marketing agent sent as
  files.
- **Their own systems and documents.** Connectors for BILLZ, MoySklad, iiko, 1C, Odoo, Bitrix24, bank statements,
  Instagram, Metricool and Meta ads, hh.uz and more; each answers with demo data, clearly marked, until the client's account is
  connected. The owner connects a system on a web page: the key is checked before it is saved. Sales, stock and prices
  kept in Excel or CSV answer the same questions, with no API. Word, Excel and PDF documents are dropped on the same
  pages, and the page shows what an agent would find in them ([docs/data.md](docs/data.md)).
- **Control in code, not in prompts.** Who may ask which department; approvals before anything changes outside;
  a daily AI budget; a license that says what was bought.
- **Memory and review.** Every message is kept; agents remember the conversation; the owner sees who asks what and
  what looks suspicious; only the company deletes messages.
- **Installed by clicking, then runs by itself.** One line on the server, then a setup page in the browser: upload the
  company from the office, add the Claude key, connect the bot, check and start. Auto-start, nightly backups that are
  checked to restore, and a full check that explains every problem with its fix.

## How it fits together

```
 OUR OFFICE                                       THE CLIENT'S SERVER  (one server per client)
 ──────────                                       ─────────────────────────────────────────────
 agent-company/       this repository             ~/agent-company/          the platform: the same for every client
   marketplace/       everything we can sell      ~/agentco/client-acme/    this client: company.yaml, .env (keys),
 clients/client-acme/                                                        knowledge/, license.json, backups/
   company.yaml       what they bought      ───►  PostgreSQL  agentco_acme  every message, answer and cost
                                                  the web pages (always on) monitor, data, departments ◄── staff, signed in
   license.json       signed with our key         the runtime (auto-start)  bots + API + schedules + agents ──► Claude
                                                          ▲
                                                  the owner and staff in Telegram, the client's apps
```

The platform is a framework with the parts already built, like PHP → Laravel → libraries → Filament → a CRM: Claude →
**the kernel** (`agentco/`) → **packages and connectors** → **departments and industry templates** (`marketplace/`)
→ **a client's `company.yaml`, documents and own packages** → their AI company. A new client is mostly switches:

```bash
./bin/agentco new ~/clients/client-acme       # the company, from 8 questions (or --describe "…" with Claude)
./bin/agentco add hr knowledge --company ~/clients/client-acme/company.yaml
./bin/agentco remove marketing --company ~/clients/client-acme/company.yaml
```

## Quick start for developers

```bash
brew install postgresql@17 && brew services start postgresql@17      # Linux: sudo apt-get install -y postgresql
git clone https://github.com/Ai-deparments/Agentic.git agent-company && cd agent-company
./install.sh --no-setup        # everything into .venv
make install                   # + the test tools (pytest), into the same .venv
make test                      # about 390 tests, about 4 minutes, no API key
./bin/agentco setup            # a company to try: at the Claude key, press Enter → your subscription, free for testing
./bin/agentco ui               # the monitor in the browser: who asks what, where, how it was answered — live
./bin/agentco users            # web accounts and their roles (add, passwd, role, disable …): docs/web-access.md
```

Python 3.10+ (Django 5.2 LTS: [docs/decisions/015-django.md](docs/decisions/015-django.md)). The web pages are React,
built in our office and committed: Node 22+ only to change them (`frontend/README.md`, in the repository; not in the
installer zip); a client's server never builds anything.

The monitor's **Data** pages connect the company's systems and take its documents: [docs/data.md](docs/data.md). Its
**Departments** page switches departments and AI staff on and off: [docs/departments.md](docs/departments.md).

Then read [docs/developers.md](docs/developers.md): the code map, the life of one message, how to add a department,
a connector or a table, and the rules every change keeps.

## Documentation

| Running it | Building it |
|---|---|
| [install-for-a-client.md](docs/install-for-a-client.md) — the whole install, step by step | [developers.md](docs/developers.md) — start here as a developer |
| [setup.md](docs/setup.md) — the setup wizard, everyday commands, using it in Telegram | [framework.md](docs/framework.md) — the layers, packages |
| [licenses.md](docs/licenses.md) — quotes, licenses, renewals | [architecture.md](docs/architecture.md) — the org tree, a request end to end |
| [fronts.md](docs/fronts.md) — more bots, the HTTP API for apps | [decisions/](docs/decisions/README.md) — why things are built this way (Django: 015) |
| [permissions.md](docs/permissions.md) — who may ask whom | [marketplace.md](docs/marketplace.md), [extending.md](docs/extending.md) — the catalog's format |
| [conversations.md](docs/conversations.md) — memory, reviewing messages, retention | [integrations.md](docs/integrations.md) — connecting a client's system |
| [backups.md](docs/backups.md), [database.md](docs/database.md) | [load-testing.md](docs/load-testing.md) — 5 million messages, measured |
| [web-access.md](docs/web-access.md) — web accounts, roles, the pages at a domain; [data.md](docs/data.md), [departments.md](docs/departments.md) | `frontend/README.md` — the web pages (React; in the repository only) |
| [voice.md](docs/voice.md), [marketing.md](docs/marketing.md) | [data-and-security.md](docs/data-and-security.md), [clients-and-privacy.md](docs/clients-and-privacy.md) |
| | [openexecutive.md](docs/openexecutive.md), [provenance.md](docs/provenance.md), [roadmap.md](docs/roadmap.md) |

## Status (v0.4)

| Works now | Not yet |
|---|---|
| Per-client switches for departments, single agents, copies per branch, industry templates; plan with errors, warnings and the monthly cost | DWH and dashboards |
| Install: one command, then the setup wizard on a page in the browser (through an SSH tunnel) or in the terminal; auto-start, `status` and `doctor`; each company's own PostgreSQL database with a versioned schema; nightly backups with `backup check`, restore on the same or a new server | Backups copied off the server are the company's own setting (`copy_command`): none by default |
| Web pages for staff, always on: sign-in with roles, the monitor (live), Data (connections, spreadsheets, documents), Departments, Bot users, the test board, the setup page, a read-only back office; at the company's own domain over HTTPS through Caddy. Django 5.2 LTS, the pages in React built in our office: a server needs only Python 3.10+ and PostgreSQL | Telegram sign-in for a web chat with the agents |
| Answers checked in code: each agent answers from its sources (the company's data, the law, the web); numbers and law articles must be what a source returned, or the answer is corrected once, then flagged | lex.uz has no API: a person saves the codes, changes come from its official RSS |
| Runtime: tool loop, delegation down the tree, approvals, spending limits, daily budget, schedules, Telegram groups, voice messages in and voice answers out, an HTTP API for the client's apps, one runtime per company | Inline buttons in Telegram |
| Conversations: every message kept; agents remember their conversation and search older messages; only the company deletes messages; views for reviewing who asks what, with suspicious requests flagged; nothing lost on a restart, nothing paid twice on an app's retry; measured with 5 million messages | Topic and risk labels by AI; summaries of very long conversations |
| Selling: `agentco quote` prices what a client switches on; `agentco license issue` signs a license for it, and an install runs only what its license covers | A license is a deterrent, not DRM: whoever has the server can change the code |
| Clients' systems: contracts for all 17 capabilities, demo data for every one, real modes for BILLZ, MoySklad, Odoo (books, expenses, cash and bank, projects), hh.uz, Instagram, Metricool, Meta ads, Higgsfield, speech-to-text, iiko, 1C, amoCRM, Faktura.uz, Didox, Verifix, Hikvision and EZVIZ | Real calls for Bitrix24 and banks (a few hours each); a real mode run against a live key (all were built from the official docs and checked against fake APIs) |
| Marketing: Instagram statistics, comments and publishing; Metricool's calendar and every network's numbers (posts scheduled after approval); Meta ads with approvals and limits; images and videos from Higgsfield sent as files; a copywriter and the marketing playbook (methods of a working team) | Rustam's long-video studio |
| Open Executive wired as an optional CEO layer through MCP | That wiring has not been run end to end yet |

[docs/roadmap.md](docs/roadmap.md) has the order of the remaining work; [docs/provenance.md](docs/provenance.md) says
where every agent comes from.
