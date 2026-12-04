# 010 — A monitoring page in `agentco ui`

Status: accepted (2026-10-05). Revisits 009, point 4 ("review through database views, not a new application").

## Context

009 kept every message and made three views (`question_answers`, `activity`, `flagged_messages`) the way to review
them, in a database viewer. Its "revisit when" was a request for reports in a web page. The owner asked for exactly
that: watch, as it happens, which employee asks what, through which bot or app, how the AI answered, and from which
sources — "informative, yet simple". A database viewer shows rows; it does not show a question being answered, who
asked whom along the way, or that an answer's numbers were a system's sample data.

The page that `agentco ui` opened was a board for asking test questions from the server. Everything the owner wants to
see was already in the company's database, written while the work happens: the messages, the runs (one per agent turn,
delegations as child runs), the audit log (every tool call) and the usage ledger.

## Decision

1. **The monitor is the home page of `agentco ui`** (`apps/pages/services/monitor.py`; the page: `frontend/src/pages/monitor`, React
   since decisions/015). The test board moves to
   `/board`; the setup page stays at `/setup`. Views: *Questions and answers* (a live feed with filters and search, and
   each question in full: the conversation, a timeline of who asked whom and which tools were used, the sources, the
   models and cost), *People* (who uses the company and how) and *Insights* (activity over time, departments, channels,
   agents' work, systems and tools, models and cost, busiest hours). English and Uzbek, light and dark, phone to desktop.
2. **It only reads.** It uses the base tables and the 0006 views through indexes, opens the database without
   migrating (`migrate=False`), and never writes a row. The tests give it a store that fails on anything but `SELECT`.
3. **Live by asking the database once a second.** One `Watcher` thread serves every open page (server-sent events):
   new messages by id, questions that changed status, and the runs in progress (the partial index on running runs).
   It runs only while a page is open.
4. **Where an answer came from is recorded where it happens.** A tool call's audit record now says whether the call
   failed and whether the system answered with its sample data (`demo`), before the input that a long record cuts.
   A package's audit records name the run they happened in, and the knowledge package records which documents it
   found. Nothing about a person's words is added to logs.
5. **Access stays where it was:** this computer only (127.0.0.1, a localhost `Host`, the one-time key in a header).
   (Since [011](011-web-accounts-and-access.md): a web account with `monitor.view`; the key only before the first.)
   It is the operator's console: whoever opens it sees everyone's questions, as whoever can log in to the server
   already can. People keep being told that their messages are kept and may be reviewed (009).

## Alternatives considered

- **PostgreSQL `LISTEN/NOTIFY`** (a trigger on `messages` and `runs`). Instant, but it adds triggers to the hottest
  table and a notification per row for every company, watched or not. A one-second poll through indexes costs a few
  small queries while a page is open, and nothing otherwise.
- **A general BI tool** (Metabase, Grafana). Good charts, but another service to install, secure and update on every
  client's server, and none of them shows a question's journey through the agents.
- **An LLM tracing service** (Langfuse, LangSmith) for tokens and costs (asked 2026-10-10). Its traces carry what
  people wrote, to a third party (their cloud) or to a stack of its own on every server (Langfuse 3: PostgreSQL,
  ClickHouse, Redis, object storage). The usage ledger (`usage`: every call's tokens, cache reads and writes, price,
  run) and the runs' tree already hold the numbers, so the monitor's Costs view reads them instead. An orchestration
  framework (LangGraph) was not taken either: the engine is where permissions, approvals and budgets are enforced.
- **Employee logins for the page now.** Needed before anyone but the operator uses it (sign-in through the company's
  Telegram bot, as discussed); not needed for the operator's console, which the server login already protects.

## Consequences

- The owner and our team review in a browser instead of a database viewer; the views remain for both.
- Per-question detail costs a few indexed queries; the insights scan the chosen range (today, 7 or 30 days). At very
  large volumes the 30-day insights take longer, like the views do (009).
- Costs (`#costs`, `GET /api/monitor/costs`) reads the usage ledger by time (`usage_ts`) and the runs by start
  (`runs_started`): the range's total against the period before, by what started the work (a question, a schedule,
  a voice message) and what delegations under it spent, per agent and model with the prompt cache, the dearest work
  and every scheduled task's price.
- A failed question's row has no run on it (only its error code); the monitor finds its run (the question run its
  conversation started after it and before its next question) to show the full reason.

## Revisit when

Someone other than the server's operator needs the monitor (a manager on their own laptop): then it needs sign-in and
per-person rights (only their department, only their team), served over HTTPS like the API fronts.
