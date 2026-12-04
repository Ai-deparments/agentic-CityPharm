# Developing Agent Company

For a developer joining the project: what to read, how to run it, where everything is, how one message travels through
the system, and the rules every change keeps. Installing for a client is a different guide:
[install-for-a-client.md](install-for-a-client.md).

## Read first (about 30 minutes)

1. [framework.md](framework.md): the layers (kernel → packages and connectors → departments and industry templates →
   a client's own company), like PHP → Laravel → libraries → Filament → a CRM.
2. [architecture.md](architecture.md): the org tree as data, a request end to end, what is enforced in code.
3. [../CLAUDE.md](../CLAUDE.md): the project's rules. It is written for AI assistants and binds people the same way.
4. [decisions/](decisions/README.md): why the data layer is built the way it is (one database per company, the
   conversation model, delivery guarantees, agent memory, scaling, the company keeping its messages), and
   [015](decisions/015-django.md): why the platform is a Django project, and the phases that made it one.

## Set up (about 10 minutes)

You need Python 3.10+ (macOS: `brew install python@3.12`; the system's own python3 is too old) and a local PostgreSQL:

```bash
brew install postgresql@17 && brew services start postgresql@17      # macOS
sudo apt-get install -y postgresql && sudo systemctl enable --now postgresql    # Ubuntu / Debian

git clone https://github.com/Ai-deparments/Agentic.git agent-company
cd agent-company
./install.sh --no-setup        # .venv with everything the company needs
make install                   # + the test tools (pytest); make uses .venv once it exists
make test                      # about 720 tests, several minutes, no API key (the model is a script)
```

The tests make their own database on the local server (one schema per test) and drop it at the end; set
`AGENTCO_TEST_DATABASE_URL` to use another server.

**A company to click around in:** `./bin/agentco setup` → answer the questions; at "How will the AI run?" pick the
subscription to test for free with your own signed-in Claude Code (`claude auth login` first). A client uses it only
when its owner chooses it ([setup.md](setup.md#the-claude-subscription-instead-of-an-api-key)). Then talk to it in Telegram, or `./bin/agentco ui` (the monitor in the
browser, with a board for test questions), or `./bin/agentco ask "…"`.

**Seeing the database:** TablePlus or DBeaver → PostgreSQL, host `127.0.0.1`, port `5432`, your macOS user name, no
password (a Homebrew server trusts local logins), database `agentco_<company id>`. The views `question_answers`,
`activity` and `flagged_messages` are the quickest way in.

## Where everything is

**Three areas.** It is a Django 5.2 project ([decisions/015](decisions/015-django.md)) with the agents beside it as plain
Python, the way a Laravel app keeps its business logic in services:

| Area | Folders | What it is | In Laravel |
|---|---|---|---|
| **Django: the database and the web** | `manage.py`, `agentco/config/`, `agentco/apps/` | the tables (models, migrations, every query), the staff pages and their API, sign-in and permissions, the client apps' API, the back office | the app itself |
| **The agents** | `agentco/runtime/` | the running company: the fronts (Telegram, the HTTP API, MCP), `CompanyAPI` (who may ask whom), the agent loop, connectors, the scheduler. It reads and writes the database only through the apps' managers, by its `Store` | `app/Services`, queue workers |
| **Tools around them** | the rest of `agentco/` | the installer and the command line (`./bin/agentco`): company.yaml → plan, the setup wizard, start / stop, licenses, quotes, backups, Caddy | artisan commands, deploy scripts |

Beside them: `frontend/` (the pages' React sources; Node in our office only, built into the `pages` app) and
`marketplace/` (everything that can be installed, as YAML).

**Where a new file goes:** a table or a query → its app's `models.py` / `managers.py` (+ a migration); a web address →
its app's `urls.py` and a view in `views/`, the work itself in that app's `services/`; what an agent does → `runtime/`
or a package; a command → `cli.py`.

**One request through all of it** — the owner opens the Bot users page:

1. `./bin/agentco ui` started `agentco/config/server.py`: cheroot running Django's application (`config/wsgi.py`).
2. The middleware: `apps/core/middleware.py` (only this computer or Caddy's HTTPS, the right Host, the CSP),
   `apps/accounts/middleware.py` (the session cookie → `apps/accounts/sessions.py`, the hashed session in
   `web_sessions`).
3. The address: `config/urls.py` → `apps/pages/urls.py`: `api/people` → `apps/pages/views/people.py` `overview`, which
   states `@methods("GET")` and `@requires("people.manage")` (`apps/accounts/access.py`: 401 / 403).
4. The work: the view calls `apps/pages/services/people.py` (`BotUsers.overview`): company.yaml's `people:`
   (`agentco/people.py`) beside who wrote to the bots (`runtime/conversations.Contacts` → the query in
   `apps/people/managers.py` on `telegram_contacts`).
5. The answer: JSON (`apps/core/http.py` `answer`), read by the React page `frontend/src/pages/monitor/botusers/`,
   which the browser loaded from `apps/pages/static/app/`.

A Telegram question takes the other road, through the agents: [the life of one Telegram message](#the-life-of-one-telegram-message).

**If you know Django**, the details:

| Looking for | Where |
|---|---|
| A query on a table | that app's `managers.py` (`Message.objects.recent(…)`, `Approval.objects.claim(…)`); the runtime calls them through its Store: `with store.using(): store.manager(Run).start(…)` |
| A table, its columns and its rules | `agentco/apps/<area>/models.py`: `people` (participants, identities, who wrote to the bots), `conversations` (chats, conversations, runs, messages, the inbox), `operations` (audit, approvals, usage, memory, follow-ups, schedules, invites), `accounts` (web accounts, roles, sessions), `monitor` (the three views, read-only) |
| The schema's history | `agentco/apps/<area>/migrations/` (Django's `migrate` runs when a Store opens the database); the runtime's SQL before Django: `agentco/runtime/migrations/0001–0010`, applied by `core/migrations/0001_legacy_schema.py` |
| Settings | `agentco/config/settings.py` (one company's server: its database and secret key come from its `.env`) |
| Which view answers an address | `agentco/config/urls.py` → each app's `urls.py`: the web pages' API in `agentco/apps/pages/urls.py` (one line per address; the view in `views/`, what it does in `services/`), sign-in in `accounts/urls.py`; the client apps' API in `agentco/apps/api/views.py` (django-ninja: `@api.post("/v1/ask")`) |
| What a view needs | above it: `@methods("GET")` (another method answers 404) and `@requires("monitor.view")` (401 / 403; who asks is `request.person`) — `core/http.py`, `accounts/access.py`; a view whose permission depends on the address calls `guard(request, permission)` |
| Sign-in, sessions, permissions | `agentco/apps/accounts/` (`models.py`: `WebUser`, `WebUserManager.sign_in`, `has_perm`; `sessions.py`; `hashers.py` + `passwords.py`: Argon2id and the password rules; `rules.py`: names, e-mail, the lock; `permissions.py`: every permission key; `access.py`: who is asking; `backends.py`: Django's `authenticate()` and the throttle; `views.py`: `/api/auth/*`; `services.py`: the same outside a request, for `agentco users` and the setup) |
| The security rules of every request | `agentco/apps/core/middleware.py` (the web pages); `agentco/apps/api/middleware.py` (a request through an API front gets the API's addresses and rules instead) |
| The company a page shows, live pages | `agentco/apps/core/site.py` (`current()`: the company, its monitor, Data, setup wizard, the one-time key); `core/http.py` (`answer`, `refuse`, `live_stream`, `event_stream`) |
| The HTTP server | `agentco/config/wsgi.py`: Django's WSGI application in cheroot, in our own processes — the web pages' (`agentco/config/server.py`) and, for each API front, the runtime's (`agentco/runtime/http_api.py`) |
| A page in the browser (React) | `frontend/src/pages/<page>/` (the component, `texts.ts` in English and Uzbek, its CSS and tests); shared: `frontend/src/lib/` (`api.ts`: session, CSRF, the one-time key), `components/`, `styles/base.css`. `make pages` builds them into `agentco/apps/pages/static/app/` (committed); `make pages-dev` serves them with the API of `./bin/agentco ui`. Node in our office only |
| The back office (read-only) | `/admin/`, from each app's `admin.py`; needs the permission `backoffice.view` |
| Django's commands | `COMPANY_DIR=~/agentco/client-x ./manage.py migrate · check · showmigrations · shell` |

Laravel's names, for the team: models ≈ Eloquent, `manage.py` ≈ artisan, `urls.py` ≈ routes, a Django *view* ≈ a
controller, `@requires("…")` ≈ a route's `can:` middleware, a template ≈ a Blade view, the admin ≈ Filament,
`AppConfig.ready()` ≈ a provider's `boot()`, a ninja schema ≈ a Form Request plus an API Resource.

Outside Django:

| Path | What |
|---|---|
| `agentco/` | The installer and the command line. `schema.py` (what `company.yaml` may say) · `catalog.py` (loads `marketplace/`, checks references) · `resolver.py` (company.yaml + catalog → the plan: agents, managers, tools, limits) · `bundle.py` (the plan → `build/<id>/org.json`) · `cli.py` (`agentco …`) · `setup_wizard.py` + `setup_text.py` (the wizard; every text in EN/UZ, bot texts in uz/ru/en) · `service.py` (start, stop, status, doctor, auto-start) · `licensing.py`, `quote.py`, `backup.py`, `database.py`, `fronts.py`, `people.py`, `who.py` (the one place names are matched), `qr.py` (QR codes for the setup page), `public.py` (an API or the web pages on the internet over HTTPS through Caddy), `switch.py` (`agentco add/remove`) |
| `agentco/runtime/` | The running company. `engine.py` (the agent loop: tools, delegation, approvals, budget, license gate, history) · `api.py` (`CompanyAPI`: the one door every front uses: who may ask whom) · `telegram.py`, `http_api.py` (the fronts; the HTTP API's endpoints are `agentco/apps/api`) · `conversations.py` (the runtime's side of conversations: cached ids, the history window, /new and /forget, retention, stats) · `store.py` (the runtime's handle on the company database: its Django connection, the schema step, today's spending) · `migrate.py` + `migrations/NNNN_name.sql` (the SQL schema before Django, applied by `core.0001`) · `scheduler.py` (schedules, follow-ups, nightly backup and upkeep) · `llm.py` (Claude: the API, or the Claude Code subscription) · `connectors.py`, `packages.py`, `clock.py`, `media.py`, `mcp_server.py` |
| `marketplace/` | Everything that can be installed, as YAML, edited by hand: 19 `departments/` (100 agents), about 40 `connectors/`, 16 `capabilities/` (the contracts connectors implement), 4 `packs/` (industry templates, `general` last), 4 `packages/` |
| `tests/` | One file per area (`test_conversations.py`, `test_permissions.py`, `test_security.py`, `test_stress.py`, …); `conftest.py` gives each test its own database schema and keeps real license keys away |
| `scripts/` | `loadtest.py` (5 million messages: [load-testing.md](load-testing.md)) · `smoke_install.sh` (a throwaway install, started and checked) · `check_template.py` (the clean zip holds no client data or keys) · `bootstrap/` (how the catalog was first generated; do not run casually) |
| `clients/` | `_template` and fictional `examples/` only. Real companies never go in this repository ([clients-and-privacy.md](clients-and-privacy.md)) |
| `web/` | A static internal web app (catalog, org map, the Install tab that writes `company.yaml`); no build step |
| `services/` | Docker images, for container installs; the default install is native (`install.sh`) |

## The life of one Telegram message

1. **Polling** (`telegram.py`, `poll_forever`): `getUpdates` returns new updates. `handle_updates` writes each one to the
   `inbox` table before anything else, so a crash loses nothing and a repeated delivery is answered once. Each chat's
   messages go to one worker in order; chats run in parallel (the front's `concurrency`, 16 by default, 4 with the subscription).
2. **Routing** (`route`): who wrote (`CompanyAPI.person`, by Telegram id from company.yaml `people:`), may they use this
   bot (`may_use`), is it a command (`/help`, `/new`, `/invite`, `/approve 12` …), is it addressed (`/hr …`). A
   request for an agent the person may not ask is answered "no access" and kept (`CompanyAPI.refused`).
3. **The door** (`api.py`, `CompanyAPI.ask`): whom this person may reach (`principal`: their `can_ask`, within the
   front's reach), which agent answers (`resolve`), the license. The question is stored in its conversation
   (`conversations.open`) and the conversation's recent messages are read (`history`).
4. **The work** (`engine.py`, `Engine.run`): a `runs` row; the daily budget; the system prompt, the history and the
   question; then the loop: the model (`llm.py`) answers or calls tools — a connector (a capability's contract), a
   package tool, or a built-in (`delegate` to a direct report within the person's reach, `notify`, `recall`,
   `search_history`). A tool that changes the outside world waits for a person's approval; every model call is
   recorded in `usage`.
5. **The answer**: `conversations.answered` stores it with the question marked answered; the bot sends it (text, or
   files the agent made); the inbox entry is closed. If Telegram refuses it, the answer is marked `undelivered`.

## Making changes

| To add | Do |
|---|---|
| A department or an agent | YAML in `marketplace/departments/<dept>/` (`agentco make department …`, `agentco make agent …`), then `make web-catalog docs` |
| A client's system | `agentco make connector <id> --capability pos,stock`, write its `_real_*` calls, `agentco check <id> [--real]` ([integrations.md](integrations.md)). Agents ask for capabilities, never vendors |
| A feature most companies need | a package: `agentco make package <id>` ([framework.md](framework.md)). Change the kernel only for what every package needs |
| A table or a column | change the model, then `DATABASE_URL=postgresql://127.0.0.1:5432/postgres ./manage.py makemigrations`; never edit a migration that already ran. `tests/test_django_schema.py` checks models and database agree. The queries go in the app's `managers.py` |
| Text a person reads | `setup_text.TEXT` (EN + UZ) for the CLI and the wizard, `setup_text.MESSAGES` (uz/ru/en) for the bots |
| A question in the setup wizard | ask it only through the wizard's `Console` (`ask`, `yes`, `secret`, `choose`): the terminal and the setup page then both have it. A text that names a key to press or a command gets a `<key>.web` variant in `TEXT` for the page |
| A decision that shapes the platform | a new record in [decisions/](decisions/README.md) |

The rules every change keeps (all in [../CLAUDE.md](../CLAUDE.md)): Python 3.10+; permissions, limits and
budgets enforced in code, never only in a prompt; every front goes through `CompanyAPI`; a write tool never runs on an
agent's word; the company's clock (`clock.py`) for anything about "today"; no message content in logs; secrets only
in a company's `.env`; no client's data ever in this repository.

## Testing

- `make test` before every commit. Models are scripted (`ScriptedLLM`), so tests are free and repeatable.
- `make loadtest` before a release that touches the runtime or the database: about 25 minutes
  ([load-testing.md](load-testing.md)).
- CI (`.github/workflows/install.yml`) runs the install, every test and `scripts/smoke_install.sh` on Ubuntu 22.04 and
  24.04 and on macOS, with Python 3.10, 3.12 and 3.13.

## Releasing

1. The team decides when work is committed. Work happens on a branch and goes in through a pull request.
2. Bump the version in `agentco/__init__.py` and `pyproject.toml`.
3. `make template` builds the zip an installer takes to a client's server: committed files only, checked by
   `scripts/check_template.py`.
4. Installed companies upgrade by unpacking the new zip, `./install.sh --no-setup` and a restart; their databases
   migrate on start ([install-for-a-client.md](install-for-a-client.md), Part D).
