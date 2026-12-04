# 015 — Django as the application framework

Status: accepted (2026-10-07). Phases 1–4 are done (2026-10-08: every page is React); phase 5 is under way: the old
layer is gone (2026-10-08); the install on a real server and the release are next.

## Context

The platform was written on the standard library: `http.server` for the web pages, SQL by hand with numbered SQL
migrations, sign-in written by us. It works, and 361 tests hold it. But a new developer has to learn our own map before
they can change anything, and the database code is where that hurts most: 209 SQL statements in 14 files, while our own
rule said "SQL only in store.py and conversations.py" (the monitor alone has 50). One 1,288-line `ui/server.py` routes
every page. Python's own documentation says `http.server` is not for production.

The owner wants a codebase any developer can find their way in, with libraries for what we wrote by hand, close to the
structure of Laravel (the team's background): models own the database, views and URLs own the pages, an admin panel
for the back office.

## Decision

1. **Django 5.2 LTS** (security fixes until April 2028), so **Python 3.10+**. The next step is Django 6.2 LTS (April
   2027, Python 3.12+).
2. **Layout** — the map every Django developer knows:

   | Where | What |
   |---|---|
   | `agentco/config/` | `settings.py` (one company's server: its `.env`, its database), `urls.py`, `databases.py` (Django in every process), `wsgi.py` (the application and the server it runs in), `server.py` (the pages' server: `agentco ui`, `agentco setup --web`) |
   | `agentco/apps/<area>/models.py` | the tables and the rules on them: `people`, `conversations`, `operations`, `accounts`, `monitor` (views, read-only) |
   | `agentco/apps/<area>/migrations/` | schema history |
   | `agentco/apps/<area>/admin.py` | the area's tables in the back office |
   | `agentco/apps/core/` | the bridge to the SQL schema, the site's security middleware, JSON answers, the back office |
   | `agentco/apps/accounts/` | sign-in: the account model, Argon2id hasher and the password rules (`passwords.py`), the account rules (`rules.py`), hashed sessions, the backend, the auth API, every permission key (`permissions.py`), who may do what (`access.py`), and the same for the commands and the setup outside a request (`services.py`) |
   | `agentco/apps/pages/` | the staff web pages: their API, one view per address (`urls.py` lists them, `views/`), what each does (`services/`), the built React pages (`static/app/`) |
   | `agentco/apps/api/` | the client apps' HTTP API (django-ninja: its OpenAPI document at `/v1/openapi.json`) |
   | `manage.py` | Django's commands (`migrate`, `check`, `shell`, `makemigrations`); the platform's stay `./bin/agentco` |

   The agents' engine (`runtime/engine.py`, grounding, connectors, `company.yaml`, licensing) is not database or web
   code: it stays a plain Python package that the apps call — the usual "services" layer of a Django project.
3. **The database.** The models are the map of the tables: every column, type, NULL rule, CHECK, index, unique rule
   and foreign key (with its ON DELETE), by the database's own names — `tests/test_django_schema.py` compares them with
   a migrated database, so models.py can be trusted. `core.0001_legacy_schema` applies the runtime's SQL migrations
   (0001–0010) to a new database and finds nothing to do on one the runtime already made; the other apps' first
   migrations only describe those tables to Django (`SeparateDatabaseAndState`). An existing company database is
   adopted as it is, its data kept. `0010_django_ready.sql` is the last schema change written as SQL.
4. **Security parity.** Every protection of the old server is kept, including the ones Django does not have by
   itself (`tests/test_django_security.py` holds each):

   | Protection | How, under Django |
   |---|---|
   | Only this computer reaches the pages; another Host is refused (DNS rebinding) | `core.middleware.EdgeMiddleware` |
   | The public address only over Caddy's HTTPS; the client's address = the last X-Forwarded-For entry | `EdgeMiddleware` |
   | The setup page and its API never at the public address | `EdgeMiddleware` |
   | CSP `'self'`, no-store, nosniff, same-origin referrer, frame DENY, HSTS over HTTPS | `EdgeMiddleware` + Django's `SecurityMiddleware` |
   | Changes only as JSON, within a size per route | `core.middleware.JsonOnlyMiddleware` |
   | A CSRF value in a header on every change (`X-CSRF-Token`), kept in the session, not a cookie | Django's CSRF middleware, `CSRF_USE_SESSIONS` |
   | Session cookie `HttpOnly`, `SameSite=Strict`, `__Host-…; Secure` over HTTPS (Django: `Lax`, one name) | `accounts.middleware.SessionMiddleware` |
   | Only the SHA-256 of a session key stored; 7-day lifetime, 12 h idle, revoked at sign-out, password change, disabled account (Django stores the key) | `accounts.sessions.SessionStore` on `web_sessions` |
   | Sessions only for signed-in people: no cookie, no row otherwise | `SessionStore`, `SessionMiddleware` |
   | A request whose body was left unread (a refusal) closes its connection, so its bytes are never read as the next request — chunked bodies too, which cheroot alone would read as one | `config.wsgi.Gateway` |
   | A fixed pool of threads; at most `LIVE_PAGES` live pages at once, so they cannot take every thread; a stopping server ends them | `config.wsgi.server`, `core.site.Site.live_pages` / `stopping`, `core.http.live_stream` |
   | Caddy refuses a body larger than the site takes (1 MiB for an API, 21 MiB for the web pages) before it reaches us | `public.caddyfile` |
   | The client apps' API: the front's key on every call but health (constant-time), refusals as JSON, none of the pages' rules | `api.views.FrontKey`, `api.middleware.FrontMiddleware` |
   | 10 sign-in attempts a minute per address; 5 wrong passwords lock the account 15 minutes; unknown names take the same time and get the same answer (Django has none of these) | `accounts.backends`, `WebUserManager.sign_in` |
   | Argon2id at 64 MiB / 3 passes / 4 lanes on the NFKC password; damaged hashes cannot ask for unbounded memory | `accounts.hashers.Argon2idHasher` |
   | Every sign-in event audited, never a password | `accounts.models.audit` → `operations.AuditEntry` |
   | Code checks permission keys, never roles; a misspelt key fails loudly | `WebUser.has_perm` |

5. **The back office** is Django's admin (`/admin/`): every table, **read-only** (no add, change or delete — people's
   messages above all, decisions/009), for accounts with the new permission `backoffice.view` (the owner has it through
   `*`). It signs in through the platform's own page, never Django's admin login form. Invite codes and session
   secrets never appear in it.
6. **In phases**, the product working after each:
   1. *(done)* Django beside the old layer: the project, models over the existing tables, the schema bridge, the
      security foundation, the back office, the sign-in API. Nothing is served by Django on a company's server yet.
   2. *(done)* The runtime and the commands use the models. Every process that opens a company's database runs
      Django (`agentco/config/databases.py`): a Store is a Django connection (`alias`: the settings' `default` for the
      company, an alias of its own for another database or a test's scratch schema) and Django's `migrate` brings the
      schema up to date when it opens, one process at a time. The queries moved into each app's `managers.py` —
      the runtime's (`runtime/store.py`, `runtime/conversations.py`), the sign-in's (`auth/` and Django's own
      sessions share one implementation), the doctor's — with the ORM where it writes the same SQL and the measured
      SQL kept where it carries the load (history, search, keyset pages, batched retention, `UPDATE … RETURNING` for
      exactly-once claims). The Store keeps its API and its short borrowing of connections (Django's pool), and the
      packages keep theirs (`app.store.execute/query/transaction`, psycopg's own errors). Every schema change is now a
      Django migration (the first: `conversations.0002`). The MCP front moved to `mcp` 2.x (`MCPServer`): its tools run
      in worker threads, as Django requires. The monitor's read queries move with the monitor page in phase 3.
   3. *(done)* The pages' API moved to Django with the same addresses and JSON, so the old pages work unchanged: the
      monitor, the test board, Data, Departments, Bot users, Accounts, the setup page with its one-time key and
      uploads (`agentco/apps/pages`, one view per address, each stating its method and permission:
      `@methods("GET")`, `@requires("monitor.view")`), and the client apps' HTTP API (`agentco/apps/api`,
      django-ninja, its OpenAPI document for the apps' developers). Both run in **cheroot** (`agentco/config/wsgi.py`),
      not uvicorn: every view is synchronous and a live page is a thread writing as events come — what a threaded WSGI
      server does, where ASGI would run each sync view in a thread anyway and hold streamed answers back; cheroot is
      pure Python, embeds in our own processes (the web unit and the runtime, no server to install or supervise), and
      sees Caddy's own address as the peer with nothing to configure. Caddy caps request bodies; the admin's static
      files are served; each company's `DJANGO_SECRET_KEY` is written at setup (doctor makes it for older ones).
   4. *(done)* React pages, one at a time, each replacing its old page once it does everything the old one did:
      `frontend/` (React 19, TypeScript, Vite; tests with Vitest), built in our office into the pages app (`agentco/apps/pages/static/app/`)
      and committed, so the installer zip carries the built pages and a client's server never needs Node (`frontend/`
      stays out of the zip). *Changed 2026-10-31 (the owner's decision):* the build is no longer committed; it is made
      where the platform runs, like any React project's `dist/` (`./install.sh` builds it with Node 22+, every deploy
      runs `make pages`, the zip carries `frontend/`): the platform's code runs on our servers, the company's data on
      theirs (docs/two-servers.md). The build records a fingerprint of its sources (`build.json`): `tests/test_frontend.py`
      fails when a source changed without a build, and CI builds again and compares. The CSP stays `'self'`: no
      inline script, style or handler, no CDN, no eval (tested). Done: the sign-in page (`/login`), with the shared
      parts every page uses (`src/lib/api.ts`: session, CSRF, one-time key, language; EN/UZ texts; light/dark; the
      tokens of the old pages' look), and the test board (`/board`: the run's events through a pure reducer, so a
      live run, a replay and the tests are the same code; its timeline follows the page's language), and the setup page
      (`/setup`: the dashboard's steps as a pure function, the wizard's events through a pure reducer that catches up
      after a dropped stream, every kind of question as its form, uploads, backups, the full check, the first web
      accounts), and the monitor (`/`: a frame — the nav, the bar, the address after `#` exactly as before, the live
      stream, the KPIs, dialogs, the keyboard — and one folder per view: Live, the question in full, People, Insights,
      Bot users, Departments, Web accounts, Connections, Spreadsheets, Knowledge; the questions of the Live view
      through a pure reducer; every one of the old page's ~480 texts carried over by a script). `session.js` and the
      old static pages are gone.
   5. *(under way)* The old layer goes *(done, 2026-10-08)*: the standard-library server, the SQL in `auth/` and the
      older pages' own sessions are gone, and what was left outside Django moved in, so each concern has one place:
      `agentco/ui/*.py` (what the pages do) → `apps/pages/services/`, the built pages → `apps/pages/static/app/`,
      `ui/server.py` → `config/server.py`, `agentco/auth/` → the accounts app (`passwords.py`, `permissions.py`,
      `rules.py`, `services.py`; the throttle in `backends.py`), and `agentco/manage.py` (`agentco add/remove`) became
      `agentco/switch.py`, so the only `manage.py` is Django's. Docs *(done)*. Then an install on a real server and a
      release.

## Alternatives considered

- **Stay on the standard library.** It works, but a private map, a server not meant for production, and every new
  protection written and reviewed by us alone.
- **FastAPI + SQLAlchemy + Alembic.** Lighter and async, pydantic-native — but a kit: sign-in, sessions, CSRF, admin
  and layout are chosen and wired by each project, so each is laid out differently: the problem to solve.
- **Masonite**, the Python framework built like Laravel. One release since the start of 2025: too thin for a product
  installed at clients for years.
- **Django 6.x now.** Built-in CSP and tasks, but Python 3.12+ (no Ubuntu 22.04) and shorter support than 5.2 LTS.

## Consequences

- **Python 3.10+** everywhere: Ubuntu 22.04 ships 3.10 and 24.04 ships 3.12; a Mac needs Homebrew's Python
  (`brew install python@3.12`). CI drops 3.9. The MCP server, which needed 3.10, is no longer optional.
- New dependencies: `django` 5.2, `argon2-cffi`, `cheroot` (the HTTP server) and `django-ninja` (the client apps'
  API) in the runtime extra, `pytest-django` (dev). Node 22+ for the pages (`frontend/`): in our office until 2026-10-31, since then wherever the platform is installed.
- The client apps' API answers a wrong method with 405 and `{"error": "method"}` (it said 404 before), a field of
  the wrong type with 400 `body` naming the field; every other answer is as before, byte for byte.
- Django keeps six tables of its own in each company database (`django_migrations`, `django_content_type`,
  `auth_permission`, `auth_group`, `auth_group_permissions`, `django_admin_log`).
- Password hashes are stored in Django's format (`argon2$argon2id$…`); both the runtime and Django read both forms,
  and 0010 converted the old ones, so nobody's password changes.
- `web_sessions` gains `data` (Django's session data: who signed in, the CSRF secret). A password change now also
  gives the session it was made in a new key.
- One permission key more: `backoffice.view`.
- Since phase 2 every schema change is a Django migration, applied by the runtime when it opens the database (Django's
  `migrate`); the runtime's SQL migrations stop at 0010. Read-only commands (`agentco status`) still read a database
  an older runtime is using as it is (`SELECT *` where its columns may be fewer, no migration).
- The tests run every Store through Django: pytest-django's blocker is lifted for the run, and Django's own `default`
  in the test settings names a database that never exists, so a query that reaches it by mistake fails at once.
- What Django does not change: the risks particular to AI agents — who may ask whom, approvals before an agent changes
  anything, prompt injection, the keys in `.env`, uploaded files — stay in our own code, with their own tests.

## Revisit when

Django 6.2 LTS is out (April 2027): move to it, with Python 3.12+. The web pages need more than one process: the sign-in
throttle then moves to a shared cache.
