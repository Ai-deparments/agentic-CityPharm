# Connecting a company's systems

Departments never talk to BILLZ, iiko or MoySklad directly. They ask for a **capability** — "sales" (`pos`), "stock"
(`stock`) — and each system gets one **connector** that answers the capability's questions in the same shape. So:

- **A system we already have a connector for** takes minutes per client: choose it and paste the client's key on the web pages (**Connections**, docs/data.md).
  The whole Finance, Sales, Supply… team then works with that client's data.
- **A new system** is built once, in hours: a generated connector plus its API calls. Every later client is minutes.

```
Finance · Sales · Supply · Data …  ──ask──►  pos:sales_summary · stock:stock_levels …      the contract (same for every system)
                                                   │
                            company.yaml:  pos: billz      stock: moysklad                  per client: which system does what
                                                   │                  │
                                             BILLZ connector    MoySklad connector            built once, for every client
```

## Contracts

`marketplace/capabilities/<capability>.yaml` fixes each question: how it is asked (`input_schema`), the shape of every
answer (`returns`), a demo answer and sample arguments. Every capability an agent asks for has one:

| Capability | Questions | Systems (real = their data; demo = sample data until the real calls are written) |
|---|---|---|
| `pos` — sales | `list_branches`, `sales_summary`, `product_search`, `product_sales` (optional: per product, supplier, category or brand), `customer_purchases` (optional: who bought what) | BILLZ, MoySklad, iiko (real + demo); spreadsheets: files or Google Sheets (real); REGOS, Smartup, AliPOS, Linko, Hippo, Nebim V3 (demo) |
| `stock` — stock and warehouse | `stock_levels`, `slow_movers`, `purchase_documents`, `create_intake_draft` ✍ (optional) | BILLZ, MoySklad, iiko (real + demo); spreadsheets: files or Google Sheets (real); REGOS, Smartup, AliPOS, Linko, Hippo, Nebim V3 (demo) |
| `social` — social media (each takes `network`: instagram by default) | `account_stats`, `post_stats`, `comments`, `competitor_posts`, `publish_post` ✍ | Instagram (real + demo); Metricool: Instagram, Facebook, TikTok, YouTube, LinkedIn, X… (real + demo) |
| `planner` — the posting calendar | `channels`, `best_times`, `scheduled_posts`, `schedule_post` ✍, `cancel_post` ✍ (optional) | Metricool (real + demo) |
| `ads` — paid ads | `ad_account`, `campaign_stats`, `find_targeting`, `create_campaign` ✍, `activate_campaign` ✍, `pause_campaign` ✍, `set_daily_budget` ✍ | Meta ads (real + demo) |
| `jobs` — job market | `vacancy_search`, `resume_search` | hh.uz (real + demo) |
| `bank` — bank and cash | `balances`, `transactions` | Odoo's Bank and Cash journals (real + demo); bank statements (demo) |
| `accounting` — accounting | `journal_export`, `profit_and_loss` (optional), `expenses` (optional) | Odoo, 1C (real + demo); SAP Business One (demo) |
| `einvoice` — e-invoices | `list_invoices` | Didox, Faktura.uz (real + demo, read-only): the my.soliq invoice data, through accredited operators |
| `crm` — customers | `list_contacts`, `segments` (optional) | amoCRM / Kommo (real + demo); Bitrix24 (demo) |
| `attendance` — staff attendance | `attendance_day`, `attendance_period` (optional: days, lateness and hours over a period), `work_schedules` (optional: each person's schedule) | Verifix, Hikvision terminals (real + demo); check-in bot: ✅ / 🏁 buttons in Telegram, no device (real, the `attendance-checkin` package, docs/attendance.md); Workly, TimePay, Dahua, attendance devices (demo) |
| `staff` — the staff list | `list_employees` (by branch, department, working or left; never a phone or a Telegram account), `branches` | the platform's own list, kept on the Staff page (`registry`, real + demo, real unless company.yaml asks for demo: `default_mode: real`; docs/staff.md) |
| `erp` — projects and orders | `list_objects`, `get_object` | Odoo (real + demo); Custom ERP (demo) |
| `inspection` — quality inspections | `list_checklists`, `start_inspection` ✍, `record_defect` ✍, `open_defects` | inspections engine (demo) |
| `creative` — images and video | `get_cost`, `generate_image` ✍, `generate_video` ✍, `generation_status` (optional) | Higgsfield API (real + demo); Higgsfield account by sign-in (real + demo) |
| `cctv` — cameras | `camera_status` | Hikvision recorders, EZVIZ (real + demo); Dahua, CCTV / NVR (demo) |
| `legal` — laws | `search_law`, `get_article`, `law_updates` | lex.uz (the company's saved codes + lex.uz RSS) |

✍ changes something outside: it runs only after a person approves the exact change (see Rules). Speech (`speech`) is
not asked by agents: fronts use it to turn voice messages into text (Telegram today; docs/voice.md).

So every department can be shown to a client today, on demo data, whatever systems they use. A demo answer carries
`"demo": true`, and agents say "demo data" whenever they use its numbers (a platform rule; a test checks every
connector marks them). Setup says which systems are demo only. Going live with one of them is the step-by-step below,
starting from step 2: the connector, its demo mode and the demo checks are already there.

Rules every answer follows: money in whole units of its currency; `null` means the system does not say (unknown, not
zero); a refusal is `{"error": "…"}`, or `{"needs_access": "…"}` when the key lacks a permission. A connector may leave out a question the contract marks `optional`: the agents
that use it then work without it (the plan says so).

**Old figures are said out loud.** An answer with `as_of` (when its figures were true: ISO time, with or without an
offset, or a day) older than its capability's `fresh_hours` (a contract's top-level field; 24 when it has none; `stock`
and `bank`: 4) reaches the model with `"stale": "These figures are from 15.10.2026 09:00 (the company's time), 2 days
old: say so in your answer."` (`Engine._fresh`). The figures themselves never change; demo answers and refusals get no
note. A connector reading the live system sets `as_of` to now; one reading a file or an export sets it to when that
was made (the spreadsheets connector: the file's last save, or the stock table's latest date).

One system can serve several capabilities (BILLZ: sales and stock), and one company can mix systems:

```yaml
connectors:
  pos: {use: billz, mode: real}        # sales from BILLZ
  stock: {use: moysklad, mode: real}   # the warehouse in MoySklad
```

Left out, `stock` comes from the system already chosen for `pos` when that one does stock too.

## A new system, step by step

```bash
./bin/agentco make connector moysklad --capability pos,stock --base-url https://api.moysklad.ru/api/remap/1.2 --auth bearer
```

1. That writes `marketplace/connectors/moysklad/`: `connector.yaml` (the contract questions, the key's name
   `MOYSKLAD_TOKEN`) and `tools.py` with every question as a function. **Demo mode works at once** (the contracts' demo
   answers), and the key handling, a pause-and-retry on 429 and errors that never show the key are already written.
2. Fill in each `_real_*` function from the vendor's API docs: call `_call("GET", "/path", params)` and map its fields to
   the contract's answer (the TODO above each one shows the shape).
3. `make test`: `tests/test_contracts.py` checks every connector's demo answers against the contracts by itself. Add a
   test of the real calls against a fake API (see the BILLZ and MoySklad tests there): no real key is needed.
4. In `connector.yaml`: `modes: [mock, real]`, `status: ready`. In `tools.py`: an `EXPLORE` list of the system's read-only
   endpoints and an `explore` tool (see Explore below), so agents can read what the questions do not cover. A company
   that names no mode gets demo data; only the platform's own data may say otherwise (`default_mode: real`: the staff
   list's `registry`, which reads the company's own database) — never a vendor's system, which needs its key first.
5. With the first client's key: `./bin/agentco check moysklad --real`. It asks every question that only reads, once,
   and checks each answer against the contract. Nothing that changes data is called.

MoySklad was built this way: generated, then six API calls filled in from dev.moysklad.ru.

A new capability (a kind of question no contract covers yet): write `marketplace/capabilities/<capability>.yaml` first
(copy `stock.yaml`; `make test` checks its demo answers fit its own shapes), then generate connectors for it.

## Explore: what the built questions do not reach

A capability's questions (its contract) are fast, cheap and checked, and they cover what is usually asked. The rest is
still in the company's system: a deal's stage history in amoCRM, a document kind MoySklad has but no question asks for.
For that, every agent that has a system's tools also gets the platform's `explore` tool (agentco/explore.py,
`Engine._builtin_explore`): first `explore(capability)` lists what can be read there, then
`explore(capability, endpoint, params)` reads it. The agent decides which endpoint answers the person's question; no
new code is written for a new kind of question.

A connector opts in with two things in its `tools.py`:

- `EXPLORE`: the read-only endpoints of the vendor's **official** API, each `{"id", "method", "path", "about",
  "params", "choices"}`: GET, or a POST the vendor documents as a read (iiko, Verifix, REGOS read with POST); `{name}`
  in the path is filled from params, and `choices` limits it (one path for many document kinds, only the business ones).
- `explore(endpoint=None, params=None)` in `TOOLS`, calling `agentco.explore.run(...)` with the connector's own API
  call, so its key, pacing, retries and error cleaning apply (see amoCRM's and MoySklad's).

In code, never in a prompt: only listed endpoints, each with its method fixed, so nothing can be changed or deleted;
path values checked (no `/`, `..`, `?`); answers cut to 50 rows a list and 12 000 characters, with a note on how to ask
for less; never in demo mode; an agent explores only the capabilities of its own tools; every call is audited like a
tool call, and every number an answer takes from it is checked against it (decisions/014). People's personal data
never leaves through it (the owner's rule, 2026-10-14): every answer passes `explore.redact`, which removes birth
dates, passports, PINFL/SNILS/INPS, gender, marital status, citizenship, home addresses, salaries, health data, card
numbers and photos, and masks phone numbers and e-mails; names and an organisation's tax number stay (the model reads
people's names as placeholders, below). Connectors also
refuse such fields in what is asked (1C: individuals' records; Odoo: employees' private fields; iiko: guests and staff). Agents are told to use their
built questions first: exploring takes more steps, so it costs more.

A connector needs nothing for masking: whatever a tool returns, the engine replaces people's names, phones, e-mails,
addresses, card and document numbers with placeholders before the model reads it, and gives the tool the real values
when the model calls it with a placeholder ([data-and-security.md](data-and-security.md) → What the model never
sees). Name a field so that it says what it holds (`customer`, `employee_name`, `phone`), as the contracts do.

## Pulse blocks: the owner's business page

A capability's contract may list `pulse:` blocks (docs/business-home.md): which of its questions the runtime calls on
its own (no model) for the owner's page, where the headline number is in the answer, what it is compared with, and what
is behind it. A connector that answers the contract's questions gets the blocks for free; nothing in the connector
changes. Only systems connected for real are collected, and a demo answer is never kept. When a block's number needs
something the answer does not have (a currency field, a date argument), add it to the contract, not to the page.

## Delivering to a client

1. The web pages → **Connections** (`./bin/agentco ui` prints their address): choose the system for each capability
   and paste the key (checked, then saved in the company's `.env`, readable only by the company's user).
2. `./bin/agentco check <connector> --real` → everything ✓.
3. `./bin/agentco restart`.

## Rules

- Official APIs only, with the client's own key. Never scrape a site or automate its web pages.
- The key lives only in the company's `.env`; errors and logs never carry it.
- A question that changes data (`write: true`) takes `dry_run`; a person approves the exact change first (docs/marketing.md).
  A dry run that fills in a default the agent left empty ("today") returns it as `pinned` ({argument: value}), so the
  approved call runs what the approver read even a day later; while it runs, `agentco.runtime.acting.by()` names the
  agent and the approval, for a connector that records who changed something (the staff list's `set_work_hours`),
  `acting.asked_on()` the company's day it was asked for (to refuse what time has overtaken: a change "from today"
  approved a day later) and `acting.language()` the approver's language, for the outcome they read.
- Answers are read when asked, not stored, unless a package says otherwise in its data policy.
- Days are the company's days, never UTC or the server's: "today", "yesterday" and a missing date come from
  `agentco.runtime.clock.company_date()` (company.yaml `company.timezone`), times shown to people from `company_stamp()`.
  At 01:30 in Tashkent the server's UTC day is still yesterday (tests/test_billz_connector.py).

## The systems, one by one

| System | Key | Notes |
|---|---|---|
| BILLZ | `BILLZ_SECRET_TOKEN` — BILLZ → Settings → Integrations | BILLZ 2.0 API (docs.billz.io): login with the key → 15-day token, refreshed by itself; 2 requests a second, paced. Reads its reports (all open to the integration key): sales per shop and day, sales per product (also per supplier, category, brand), stock and sales per product over a period (slow sellers), and customer purchases (the customer's name and phone: personal data). Intakes stay in demo mode. |
| MoySklad | `MOYSKLAD_TOKEN` — a user's or an integration's token | JSON API 1.2 (dev.moysklad.ru); money in kopecks → whole units; 45 requests per 3 seconds (fewer for tokens of unpublished apps). |
| Spreadsheets (Excel, CSV) | none: the company's own files | Sales and stock from `.xlsx`/`.csv` files in `<company>/sheets/`, mapped on the monitor's Spreadsheets page (the `spreadsheets` package's connector `sheets`; docs/data.md, decisions/012). For a company with no system that has an API. |
| Check-in bot (attendance) | none: the company's own database | Staff press ✅ / 🏁 in a Telegram group where the company switched attendance on; their schedules are the `attendance-checkin` package's settings. Its connector `checkin` answers the attendance contract from those marks (a connector that comes with a package gets the company's database from the engine: `bind(store, company_dir)`). docs/attendance.md. |
| hh.uz | `HH_TOKEN` | docs in the connector |
| Instagram, Meta ads | `META_SYSTEM_USER_TOKEN` … | docs/marketing.md |
| Metricool | `METRICOOL_USER_TOKEN` (Metricool → Account settings → API; Advanced or Custom plan), `METRICOOL_USER_ID` and `METRICOOL_BLOG_ID` (the numbers after `userId=` and `blogId=` in Metricool's address bar); optional `METRICOOL_NETWORK` | One brand's networks through Metricool's official REST API: `social` per network (numbers, posts, comments from its inbox without their authors, competitors added in Metricool) and `planner` (connected networks, best hours, the calendar, scheduling and removing a post, each approved by a person; media are handed to Metricool's own copy first). Built from Metricool's OpenAPI spec and its own MCP server's calls, tested against a fake: `./bin/agentco check metricool --real` on the first client. `social: instagram` + `planner: metricool` mixes them (docs/marketing.md). |
| ElevenLabs, Groq, local Whisper | per connector | docs/voice.md |
| Higgsfield | `HIGGSFIELD_KEY_ID`, `HIGGSFIELD_KEY_SECRET` — console.higgsfield.ai → API keys | Images at once (Soul 2); a video model's path and request from the console go in `.env`; no generation above `HIGGSFIELD_MAX_USD` (docs/marketing.md). |
| Higgsfield account (`higgsfield-mcp`) | none typed: `./bin/agentco signin higgsfield-mcp` on the server prints a link to open on a computer; after signing in, the address the browser lands on (127.0.0.1, it does not load) is pasted back; the sign-in (a refresh token) is kept in `.env` | The company's own account through Higgsfield's official MCP server (mcp.higgsfield.ai), so generations use the plan's credits, not API dollars. `--check` shows the balance and what an image and a video cost, making nothing; `--tools` lists the account's tools into a file; `--forget` signs out. Only five of the account's tools are used (prices, image and video jobs, their status, importing a reference image): buying credits, publishing, websites and the rest are never reachable. No generation without a known price or above `HIGGSFIELD_MCP_MAX_CREDITS` (50); paid from credits unless `HIGGSFIELD_MCP_USE_UNLIM=true`; with `HIGGSFIELD_MCP_CREDIT_USD` it also counts in the daily budget. Switch routes in company.yaml: `creative: {use: higgsfield-mcp, mode: real}` or `{use: higgsfield, mode: real}` (API keys) or `mode: off`. |
| lex.uz (`lexuz`) | none | Official sources only: law texts are the codes the company saved from lex.uz on the Knowledge page (For: Laws → `knowledge/law/`), split into articles here; law changes from lex.uz's official RSS feed. Its pages are never read (docs/data.md → Laws). |
| Odoo | `ODOO_URL` and `ODOO_API_KEY` — an Odoo user for the AI (read rights to Invoicing or Accounting, Expenses, Project) → Preferences → Account Security → New API Key. Only where Odoo asks: `ODOO_DB` (a server with several databases; an odoo.com address names its own) and `ODOO_LOGIN` (Odoo 18 and older sign in with it) | The external API: JSON-2 (`/json/2`) on Odoo 19 and later, JSON-RPC (`/jsonrpc`) before, chosen from the version Odoo reports; JSON-RPC goes away in Odoo 22 / Online 21.1. Answers accounting (journal entries and profit and loss from posted journal items, expenses from the Expenses app), bank (the Bank and Cash journals: balances, money in and out) and erp (projects and tasks); only reads. Fields that differ between versions are looked up first, so Odoo 14 to 19 answer alike. **On Odoo Online the external API needs a Custom plan** (not One App Free or Standard). |
| Bitrix24, Custom ERP, bank statements, attendance devices, CCTV, inspections | — | Demo only so far: generated connectors whose `_real_*` calls are still to write (a few hours each, with the vendor's API docs and a client's test key). |
| iiko, 1C, amoCRM, Faktura.uz, Didox, Verifix, Hikvision, EZVIZ | per connector (Connections shows each key and where to find it) | Real calls built 2026-10-13 from the official docs and tested against fake APIs (each connector's notes list what is still unverified): run `./bin/agentco check <id> --real` on the first client before relying on it. Didox never retries a refused password (Didox locks an account for good after 25). |
| Google Sheets | `GOOGLE_SERVICE_ACCOUNT_JSON` (a service account's JSON key; the company shares each sheet with its e-mail as Viewer) | A spreadsheets table can read a Google sheet instead of a file: `source: {google: <sheet address>, range: ...}` in the package settings; rows are typed like a file's. Choosing it on the Spreadsheets page is still to build. |
| REGOS, SAP Business One, Smartup | per connector | Official APIs (researched 2026-10-13), demo for now: to confirm which product the client means, then build. |
| Workly, TimePay, AliPOS, Linko, Hippo, Dahua, Nebim V3 | none yet | APIs exist or are claimed but their docs are closed: demo only until the vendor gives access (each connector's notes say whom to ask). Their Excel exports work today through the Spreadsheets page. |
| osonish.uz, my.mehnat.uz, my.soliq.uz | — | No official API for companies (my.soliq's invoices come through Faktura.uz or Didox). rabota.uz closed in 2022 and is hh.uz now. |

BILLZ, MoySklad, Odoo, iiko, 1C, amoCRM, Faktura.uz, Didox, Verifix, Hikvision and EZVIZ real modes are built from their public docs and tested against fake APIs. Run `check --real` on the
first client with a real key before relying on them.
