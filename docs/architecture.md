# Architecture

## Layers

```
Channels     Telegram (staff groups + owner chat) · web app · Open Executive web (optional)
Leadership   CEO agent (Open Executive or ours) · COO agent (ours)           always installed
Org engine   the org tree from company.yaml: who exists, who reports to whom, tools, limits, schedules
Runtime      one bounded tool loop per agent · delegation · approvals · budgets · audit
Modules      department engines (from our repos) exposed as tools / MCP servers
Connectors   BILLZ, iiko, Odoo, 1C, Didox, banks, lex.uz, Higgsfield … one per outside system, mock/real/off
Conversations every message kept: participants, chats, conversations, messages, runs (docs/conversations.md)
Data         each company's own PostgreSQL database, versioned schema, pooled connections (docs/database.md)
Ops          one runtime per client server · systemd / launchd · API key per client (or the owner's subscription) · daily budget · backups · retention
```

## The org tree is data

`agentco plan` turns the catalog plus `company.yaml` into `org.json`. Every agent in it has:

| Field | Meaning |
|---|---|
| `id` | `department.agent`, or `department.agent#copy` for copies (one buyer per category, one inspector per branch) |
| `reports_to` | its manager after switches are applied; department heads report to `leadership.coo`, the COO to the CEO |
| `tier`, `model` | T0 code job · T1 one call · T2 agent · T3 deep reasoning; for now every tier runs `claude-sonnet-5-5`, with effort low / medium / high (`resolver.TIER_MODELS`, `llm.EFFORT`) |
| `prompt` | role prompt with company name, persona and industry vocabulary filled in |
| `tools` | `builtin:*` (delegate, report, request_approval, notify, remember, recall, schedule_followup) and `capability:tool` from connectors |
| `authority` | `level` (auto / propose / escalate), `spend_limit_uzs`, `approver` |
| `schedules` | `hourly`, `daily@HH:MM`, `weekly@MON@HH:MM` or 5-field cron |
| `telegram_chat` | the group it works in (department group by default) |

Adding a department, an agent or a copy is a YAML change. No code changes.

## A request, end to end

```mermaid
sequenceDiagram
  participant U as Staff member (Telegram group)
  participant G as Telegram gateway
  participant H as Department head agent
  participant W as Worker agent
  participant C as Connector (BILLZ)
  participant A as Approver (manager / owner)
  U->>G: @bot how much stock of X in Chilonzor?
  G->>G: who is the sender? which department is this group?
  G->>H: task + sender identity
  H->>W: delegate("check stock and transfers")
  W->>C: pos:stock_levels(branch)
  C-->>W: rows (null = unknown, not zero)
  W-->>H: result
  H->>A: request_approval(transfer, 3,000,000 UZS) if above its limit
  H-->>G: answer
  G-->>U: reply in the group
```

## What is enforced in code

- **Tools.** An agent can only call the tools listed on its role. Anything else is refused before it runs.
- **Delegation.** Only to direct reports, at most 4 levels deep. The delegations of one reply work at the same time
  (`llm.parallel_delegations`, 4 by default; 1 = one after another), each in a thread that carries the run's context
  (the person's limits, the trace, the answer's evidence); their results come back and are recorded in the reply's order.
- **Routing.** A question nobody named an agent for (private chat or an app, not a group) goes straight to the agent
  whose work it is, not from the entry down the org tree: one short Haiku call (`CompanyAPI.route`, no
  tools, masked like every other) picks it from a list built in code of the agents this person may ask. A pick outside
  that list, an unclear message, one that spans departments, small talk or any failure goes to the entry as before. A
  chat's follow-up within 30 minutes is offered to the agent that answered it last (each agent keeps its own history of
  the chat). The cost is recorded as agent `router`; a routed question is audited `routed` (ids only). company.yaml
  `llm.routing: tree` switches it off.
- **Who is asking.** Every agent's instructions end with who asks and what the company gave them (`Engine.asker_brief`:
  whom they may ask, roles, approvals they decide, features), so "what access do I have?" is answered from the settings.
- **Money.** `request_approval` compares the amount with `spend_limit_uzs`. Above the limit it creates an approval and the agent must wait: it stays in the asking agent's department, and an amount is never decided by the person who asked for it (that department's other approvers are told; the owner is not pinged; above company.yaml `approvals.owner_above_uzs` the owner alone decides: docs/permissions.md → Approvals). A frozen company (`agentco freeze on`) asks for no money and changes nothing. Connector tools marked `write` always need approval unless the agent's level is `auto`.
- **Budget.** Every model call is priced and stored; above `daily_budget_usd` agents stop until the next day (on an API key: the subscription is not billed per use).
- **Schedules.** Each (schedule, minute) runs once, even after a restart.
- **Telegram.** Nothing unknown people write in private chats reaches an agent (they are told, at most once a day, that their request is waiting: the Bot users page); in groups the bot answers only when mentioned, replied to or called with `/ask`; bots are ignored. Approvals: `/approve 12`, `/reject 12` by the owner or a listed approver.
- **Memory.** An agent sees only its own conversation with the chat it answers; delegated agents see none. Messages past the retention are deleted every night.
- **Delivery.** Every incoming update is journaled before it is answered; work that may have had effects is never redone after a restart (people are told instead). One runtime per company, enforced with a database lock.

Why the data layer is built this way — tenancy, tables, delivery, memory, scaling: [decisions/](decisions/README.md).

These rules come from what went wrong on an earlier server (agents acting across departments at night, a burst of repeated tasks costing $34 a day) and from Open Executive's authority gate.

## The CEO layer

`executive.provider` in `company.yaml`:

- `builtin`: the CEO is our own agent, with Fahim's operating model in its prompt (one 06:55 brief that also closes yesterday, decision format, accountability).
- `openexecutive`: the CEO is Open Executive (its memory of decisions, briefs, web UI, scheduler). It reaches the departments through the runtime's MCP server (`ask_department`, `org_status`, `pending_approvals`, `decide_approval`, `cost_report`). See [openexecutive.md](openexecutive.md).

## Why a runtime of our own and not only Open Executive

Open Executive is one executive voice with advisory specialists. Its specialists cannot call tools or have their own team, adding one is a code change, Telegram groups act as a single person, and it has no Uzbek. Our business sells departments that do operational work inside staff Telegram groups, so the department tree runs in our runtime and Open Executive stays the CEO layer where it is strongest.
