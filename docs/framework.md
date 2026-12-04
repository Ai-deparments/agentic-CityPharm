# The framework: how a business gets a ready AI company

Nobody builds a CRM in pure PHP. You take Laravel, add libraries, start from a template like Filament, write only
your business logic, and you have a CRM for that business. This platform works the same way for AI departments:

| Web world | Agent Company | Where it lives | Who changes it |
|---|---|---|---|
| PHP | Claude models, MCP, Python | outside | nobody |
| **Laravel** (routing, ORM, queues, auth) | **Kernel**: agent loop, org chart, delegation, approvals and spend limits, daily budget, scheduler, Telegram, MCP server, store, CLI | `agentco/` | the platform team, rarely |
| **Libraries** (composer packages) | **Packages**: knowledge (RAG), spreadsheets, recruiting, attendance check-in, and later embeddings, DWH, web chat… Plus **connectors** to outside systems (BILLZ, 1C, iiko…) | `marketplace/packages/`, `marketplace/connectors/` | the platform team, often |
| **Filament** (a ready admin/CRM you start from) | **Departments + industry templates**: 19 departments, 100 agent roles, and templates (retail, fast food, solar, and `general` for any other business) that preselect departments, connectors, packages, vocabulary | `marketplace/departments/`, `marketplace/packs/` | the platform team |
| **Your business logic** | **The client repository**: `company.yaml` (what is on, limits, people, branches), `knowledge/` (their documents), `packages/` (code only they have) | `client-<id>/` (private, one per company) | whoever installs that company |
| **A CRM for that business** | **Their AI company**, running on their server | `build/<id>/` → the runtime under systemd / launchd | — |

Each layer only adds to the one below it. A client never edits the kernel; a package never edits the kernel;
business logic never goes into the platform repository.

```
                   ┌──────────────────────────────────────────────┐
  client-<id>/     │ company.yaml · knowledge/ · packages/<own>   │  business logic (private)
                   ├──────────────────────────────────────────────┤
  marketplace/     │ templates (packs) → departments → agents      │  "Filament": ready to switch on
                   │ packages (knowledge …) · connectors (BILLZ …) │  libraries: snap in and out
                   ├──────────────────────────────────────────────┤
  agentco/         │ kernel: loop · delegation · approvals ·      │  "Laravel": never edited per client
                   │ budgets · scheduler · Telegram · MCP · store │
                   ├──────────────────────────────────────────────┤
                   │ Claude API · MCP · Python                    │  "PHP"
                   └──────────────────────────────────────────────┘
```

## Working with it (the "composer" and "artisan" of this framework)

```bash
agentco new ../clients/client-acme --describe "…"     # a company from a description (or 7 questions)
cd ../clients/client-acme
agentco packages                                      # everything that can be added; ● = this company has it
agentco add knowledge --set top_k=5                   # a package (and what it requires)
agentco add hr                                        # a department
agentco add taminot.category-buyer                    # one agent
agentco add billz                                     # a connector
agentco remove marketing                              # anything, off again
agentco plan company.yaml                             # checked after every add/remove anyway
agentco build company.yaml build                      # the deployment bundle
```

Generating new pieces:

```bash
agentco make package loyalty                          # a library for every client  → marketplace/packages/loyalty
agentco make package acme-rules --into packages       # one company's private logic → client-acme/packages/acme-rules
agentco make department logistika                     # a department with its head
agentco make agent logistika.dispatcher               # one more role
agentco make connector amocrm --capability crm        # an outside system with mock data
```

Every skeleton loads and plans as generated. `make test` checks every reference.

## A package

```
marketplace/packages/knowledge/
  package.yaml     id, version, requires, core version, tools, who gets them (grants), config defaults, data policy,
                   features (what a Telegram group can switch on for its chat commands: name → label)
  provider.py      register(app): the code that plugs into the kernel
  README.md
  departments/ connectors/ packs/     optional: a package can ship whole departments and connectors
```

`provider.py` is like a Laravel service provider. Everything a package can do:

| Hook | What it does | Example in knowledge |
|---|---|---|
| `@app.tool("name")` | implements a tool declared in package.yaml; agents call `<package>:<tool>` | `knowledge:search`, `knowledge:add` |
| `@app.context` | text added to every agent turn before the model runs | the best matching passages from the company's documents |
| `@app.on(event)` | `startup`, `turn_start`, `turn_end`, `tool_call` | index `knowledge/` at start-up |
| `@app.command("x")` | `python -m agentco.runtime --org … --run <package>:x` | `knowledge:ingest`, `knowledge:search` |
| `@app.schedule(cron)` | a job next to the agents' schedules (`"* * * * *"`: every minute; a job that returns None says nothing in the log) | re-index changed files hourly |
| `app.migrate(sql)` | its own tables in the company database | an FTS5 index |
| `app.config`, `app.store`, `app.company_dir` | settings (package defaults + company.yaml), database, the client repository | `path`, `top_k` |
| `@app.chat_command("x", feature="f", private=True)` | `/x` (or its button) in a chat with the company's bot, run through `CompanyAPI.chat_command` only in approved groups whose `features:` switch `f` on, and (`private`) in private chats of people who may use the bot (someone who holds roles: only when a role gives `f`, docs/permissions.md → Roles); audited `package.command`; returns text or `{"text", "buttons": [[{"text", "command", "arg"}]]}` (a press comes back as that command, data `pkg:<package>:<command>[:arg]`) | attendance-checkin: `/davomat`, `/keldim`, `/ketdim` |
| `app.groups(feature)`, `app.post(chat, text, front=…)` | the approved groups with a feature on (and its settings there); a message to one of them or to `"owner"` through the bot in it (any other chat is refused and audited) | attendance-checkin: the evening report |
| `@app.location(feature="f")` | a location someone shares in a private chat with the company's bot — one-time, or live with each of its updates — through `CompanyAPI.location`, only from someone who may use the bot and whose roles give `f`; the handler gets the ChatContext with `location` {latitude, longitude, accuracy, live, edited, forwarded, at} and returns text, `{"text", "buttons"}` or None. The kernel keeps no position: not in the journal, a log or the audit | attendance-checkin: check-in with a live location |
| `app.tell(telegram_id, text, buttons=…, feature="f")` | a private message to one person the company knows who may use the bot (and to whom `f` applies); anyone else is refused, a failure (never opened the bot, blocked it) audited `tell_failed` without the text | attendance-checkin: the reminders before each person's start |
| `app.spend(cap, tool, calls)`, `app.attach(path)` | several calls of a capability's priced tool without approval (making pictures) at the same time, for the agent whose turn it is and under its own rules (`Engine.spend`: its tools allow it, not frozen, each call's dry run, all within what is left of today's budget, each cost counted); a picture or video the package made (`media.keep_file`) sent with the agent's answer as a generation's is (`Engine.add_media`) | seller-desk: `make_designs`, four sign designs as one numbered picture |
| a tool's arguments | read as its `input_schema` types them before it runs (`engine.fit_arguments`: "false" a boolean, "2" an integer, a JSON text an array, arguments wrapped as one JSON text under `input` unwrapped — as a model through the Claude subscription sometimes sends them) | every tool |
| `app.send_video(chat, path, text, front=…)` | a video the package made, as the file itself with the text as its caption: only a file straight inside the company's `video/out` (`media.studio_kind`), only to `"owner"`, to an approved group through the bot in it, or to a person the company knows who may use that bot; refused and audited otherwise, the text alone when the video cannot go (the running bots register `hub.videos`) | talking-film: the finished film, in the chat it was asked in |
| a connector in `connectors/` with `bind(store, company_dir)` | a connector that comes with a package gets the company's database and folder from the engine, so it answers a capability's contract from the package's own tables | attendance-checkin's `checkin` (the attendance contract) |

What a package cannot do: bypass the kernel's rules. Tools must be declared in package.yaml (so `grants` and the
per-agent allowlist stay data you can review), tools marked `write: true` go through approvals and spend limits,
every call is audited and counted in the daily budget. A broken package is logged and skipped; the company keeps running.

## Who gets what

- **Templates bring libraries.** `packs/fast-food.yaml` → `packages: [knowledge]`. A company can switch one off: `agentco remove knowledge`.
- **Grants decide which agents get a package's tools**: `"*"` (everyone), a department id, or an agent id. A company can replace them:
  `packages: {knowledge: {grants: {taminot: [search, add]}}}`.
- **A department that ships inside a package** exists only for companies that install that package; `agentco add <department>` installs its package too.
- **Connectors that are not built yet** install switched off, with a warning: install now, connect later.

## Private business logic

A company's own rules, reports and integrations go in `client-<id>/packages/`. They load only for that company,
are copied only into its bundle (`build/<id>/packages/`, mounted into the runtime), and never enter the platform
repository or the runtime image. When the same logic is needed by a second company, it moves to `marketplace/packages/`
without the company-specific parts. That is how the platform grows: most new features start as one client's package.

## Growing it: what snaps in next

| Package | Adds | Status |
|---|---|---|
| `knowledge` | RAG over the company's documents (full-text, BM25; .md, .txt, .docx, .pdf), auto context, notes | v0.1, works |
| `knowledge` v0.2 | embeddings behind the same `search`/`add` tools | planned |
| `dwh` | nightly copies of sales/stock into the company's own warehouse tables + report tools | planned |
| `web-chat` | a chat widget / web page in front of the COO | planned |
| `voice` | Telegram voice notes → text before the agent turn: built into the fronts, the service is a `speech` connector (openrouter, elevenlabs, groq, whisper-local); docs/voice.md | works |
| `kpi-digest` | a daily digest of every department's numbers to the owner | planned |
| `attendance-checkin` | attendance without devices: private reminders with ✅ / 🏁, a live location within a branch's radius, the group board and commands as a fallback, the evening report, the attendance contract for HR (docs/attendance.md) | v0.3, works |

Each of these is a folder with `package.yaml` + `provider.py`. None of them needs a kernel change.
