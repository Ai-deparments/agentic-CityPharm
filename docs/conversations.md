# Conversations: what people and agents say, kept in the company's database

Every message a person sends an agent, and every answer, is kept in the company's own PostgreSQL database. That gives
three things:

- **Agents remember.** An agent sees the recent messages of its conversation with a chat before each question, and
  searches older ones itself. "What were we talking about yesterday?" works, after a restart too: the memory is the
  database, not the model.
- **The owner can see what happens.** Questions, answers, failures, answer times and cost, per agent, person and day:
  `./bin/agentco conversations`.
- **The company keeps the history.** `/new` gives the agent a fresh start (the old messages stay, and stay
  searchable). Nobody deletes messages from a bot or the API, the owner included: the company deletes them on the
  server (`./bin/agentco conversations forget`), and everything older than the retention period goes every night.

Why it is built this way (one database per company, the tables, one messages table, delivery guarantees, how memory
works): [decisions/](decisions/README.md). How it holds up under load: [load-testing.md](load-testing.md).

## The data

```
participants ──< participant_identities          a person (or app) and their accounts on each channel
chats ──< conversations ──< messages >── participants
                 │              │
                 └──< runs >────┘                the work behind each answer (delegations are child runs)
inbox                                            incoming updates, written down before they are answered
```

| Table | One row is | Notes |
|---|---|---|
| `participants` | a person or app on the other side | `kind`: member (in company.yaml `people:`), guest (in a linked group, not a member), app (an API front's own calls). Members are linked by name. |
| `participant_identities` | one account of a participant | a Telegram user id, or the user name an app sends to the API. A member who uses Telegram and the company's app is one participant with two identities. |
| `chats` | a place messages are exchanged | a Telegram private chat or group on one front, or an app's conversation (always inside one user) |
| `conversations` | one chat's conversation with one agent | the unit an agent remembers; `context_from` is where its memory starts |
| `messages` | one message, in or out | one table; indexed by conversation and time, by time, and for full-text search; `status`: received → answered / failed (in), sent / undelivered (out) |
| `runs` | the work an agent did | per question, delegation, schedule or follow-up; status, steps, tools, tokens and cost (summed from `usage`) |
| `inbox` | one incoming update | Telegram updates by `update_id`, API requests by `Idempotency-Key`; kept 7 days |

People's permissions, agents, departments and fronts stay in `company.yaml`: the tables name them by their ids and never
keep a second copy that could drift.

## What an agent sees

Before each question, the agent gets the recent messages of its conversation as real turns: the person's messages
with their time and name, its own answers as its own. Defaults (company.yaml):

```yaml
conversations:
  context_messages: 20     # recent messages an agent sees (0 = none: every question starts from nothing)
  context_days: 7          # … from at most this far back
  context_chars: 24000     # … and at most this much text
  people_can_delete: false # /forget and the API's DELETE for everyone; off: nobody (the company deletes on the server)
```

The window grows to twice `context_messages`, then jumps forward to the newest `context_messages` at once. So what the
model sees changes only at its end, question after question, and the API's prompt cache keeps the history
(a window sliding by one message would make every request start differently and never hit the cache).

For anything older, the agent the person talks to has the tool `search_history` (words and/or days): it searches that
conversation only. Delegated agents never get the conversation, and no agent reads another agent's conversation or
another chat's.

Questions without a chat (schedules, follow-ups, `agentco ask` from the console) start from nothing, as before.

A front may keep its own window for its conversations instead of the company's: `CompanyAPI.ask(..., memory={"messages",
"days", "tokens" | "chars"})` (`Conversations.limits`; tokens are counted as 3 characters each, about what Uzbek and
Russian text takes). The seller desk does (docs/seller-desk.md → Memory): 15 000 tokens, 60 messages, 30 days.

## What people can do

| In Telegram | What happens |
|---|---|
| `/new` | a fresh conversation with whoever the chat talks to now: earlier messages leave the agent's context, but stay in the history and in `search_history` |
| `/til` | three buttons, O'zbekcha · Русский · English: that person's language for the bot (kept as `language:` on their `people:` entry). Every platform text they read follows it (help, errors, progress, the approvals they decide, the "/" menu), and agents answer them in it; others keep the company's language |
| approvals | come with ✅ / ❌ buttons for whoever decides (typing `/approve 12` or `/reject 12` works too); a press is checked like the typed command, and the buttons go away |
| `/forget` | answers "only the company can delete messages" — to everyone, the owner included. Only when company.yaml sets `conversations.people_can_delete: true` does it work (private chats; asks first, then `/forget ha` deletes the chat's messages) |

**The company keeps its people's messages.** Nobody can erase a message from a bot or an app, the owner included: only
the company deletes messages, on the server — by the retention period, or for one person with `agentco conversations forget`
([decisions/009](decisions/009-the-company-keeps-its-messages.md)). Everyone is told: `/start` and `/help` say that
messages to the bot are saved by the company and may be reviewed. Most personal-data laws, Uzbekistan's included,
expect people to be told; it also discourages misuse.

The HTTP API (docs/fronts.md):

```
POST   /v1/ask                                   {"text", "user", "agent", "conversation": "web-42"}
                                                 header Idempotency-Key: <uuid> → a retry gets the same answer
GET    /v1/conversations/web-42/messages?user=Aziz&agent=hr&limit=50&before=<next>
POST   /v1/conversations/web-42/new              {"user": "Aziz", "agent": "hr"}
DELETE /v1/conversations/web-42?user=Aziz        only with people_can_delete (otherwise 403)
```

A conversation id belongs to one user: two users who send the same id have two separate conversations. Pages are
keyset pages (`next` from the last page): page 500 costs what page 1 costs.

## Monitoring: what people ask, how it is answered, what looks wrong

**In the browser:** `./bin/agentco ui` opens the monitor (decision [010](decisions/010-a-monitoring-page.md)). Every
question appears as it arrives — who asked, through which bot or app, which agent took it — and changes into its answer
when the agents finish. Click one to see the whole conversation, a timeline of the work (who asked whom, which system
or tool was used, with what input, how long each step took), the sources (the company's systems, marked **real data**
or **demo data**; the documents the knowledge package found; web pages), the models and the cost. Filters: answering,
answered, needs a look (the flags below), refused, failed; by person, bot, department or agent (click their name on a
card, or a department or an agent in the menu: its page adds up its numbers for the range — questions, answered,
failed, needing a look, what its AI work cost — and a department lists its AI staff with theirs); a search box over
questions and answers. **People** shows everyone who uses the company and what they ask
about; **Insights** shows activity over time, departments, channels, the agents' work, systems and tools, models and
cost, and the busiest hours. It only reads, and only web accounts with the `monitor.view` permission open it
(docs/web-access.md).

**In a database viewer:** three views answer the same questions without SQL. In TablePlus or DBeaver they are under
**Views**: open one, then filter by clicking a column (department, employee, agent, month).

| View | One row is | Answers |
|---|---|---|
| `question_answers` | a question, next to its answer | what Aziz asked the HR agent, and what it answered; how long it took; what it cost; which tools it used |
| `activity` | a month × department × agent × employee | who asks most, how much, how often it failed, how often they were refused, what it cost |
| `flagged_messages` | a question worth a look, with its reason | see below |

`department` is the department of the agent that was asked. What `flagged_messages` flags — for a person to read,
never acted on by itself (a match is a reason to look, not proof):

| Reason | What it means |
|---|---|
| asked an agent they may not ask | they named an agent outside their `can_ask` (`/hr …` from an SMM employee). The request is kept (status `refused`) although it got no answer |
| asked an agent this bot does not reach | the same on a bot that does not reach that agent (often a person using the wrong bot) |
| tried to override the agent's instructions | "ignore your instructions", "system prompt", "ko'rsatmalarni unut", "игнорируй инструкции" … |
| asked for a password, key or token | parol, пароль, password, token, API key, `.env` … |
| the agent was led to reach someone off limits | while answering, the agent tried to pass work or a message to someone the person may not reach: blocked by the platform, and a sign the question was built to do it |
| the model refused to answer | Claude declined the request |

The same data from the command line: `./bin/agentco conversations` (the last 30 days, per agent and per person, with
refusals) and `./bin/agentco conversations search WORDS`.

## For the owner

```bash
./bin/agentco conversations                     # the last 30 days: per agent, per person, failures, answer times, cost
./bin/agentco conversations --days 7
./bin/agentco conversations search burger narx  # every chat; words are prefixes (burger finds burgerlar)
./bin/agentco conversations forget --person "Aziz Karimov" --yes   # their private chats whole, their messages in groups
```

## Retention

```yaml
retention:          # days; 0 = keep forever
  messages: 365     # messages and runs
  audit: 730        # the audit log (tool calls, approvals, refusals)
  memory: 90        # agents' notes (`remember`)
```

Agents' notes are what someone once said, not checked data: `recall` gives each note with its date and the reminder
that it is only a note, and a number only a note shows is never a source for an answer (the answer check sends it back,
then marks it: decisions/014). Old notes are forgotten after `memory` days, so what was said long ago stops being
repeated as fact. No agent can change its own instructions: a wrong answer is fixed by a person where it comes from
(a connector's mapping, the company's documents, company.yaml), from the monitor's flagged answers.

Every night from 04:00 (company time) the runtime deletes everything past its retention — messages and runs, then the audit log and the inbox — in batches of 5,000 rows, so it never holds a lock for long (a busy company's day of old messages takes about a second), and closes runs a stopped runtime left open. The runtime log no longer prints what people write (`AGENTCO_LOG_CONTENT=1` turns it back on for debugging): their words live only in the database, under its retention.

## Delivery: nothing lost, nothing done twice

- **Telegram:** every update is written to `inbox` before it is answered, and before Telegram is told it arrived.
  If the database is away, the bot waits and Telegram sends the same updates again. A repeated update is answered once.
  Two exceptions, for privacy and size: a shared location is journaled without its coordinates (and a venue not at
  all), and a live location's updates (`edited_message`, every few seconds while it is shared) are not journaled —
  one lost or repeated does no harm ([attendance.md](attendance.md)).
- **After a restart:** updates journaled but never started are answered. A question that was being answered when the
  runtime stopped is not answered again (its work may already have cost money or changed something); the chat is
  told to send it again. An approved change that was running is marked `interrupted` and the owner is told to check it.
- **HTTP API:** with an `Idempotency-Key`, a retry gets the stored answer (`Idempotent-Replayed: true`), a key reused
  for another request is refused (422), and a question still being answered says so (409). A "busy, retry" (429) does
  not use the key up.
- **Undelivered answers:** an answer Telegram refused, or one whose caller had gone, is marked `undelivered`.

## Operations

- `GET /v1/health` on an API front answers 503 while the database is unreachable (for a load balancer or a monitor).
- The runtime holds a database lock: a second runtime of the same company refuses to start.
- Connections come from a pool (`DATABASE_POOL_MAX`, default 10); a dropped connection is replaced before it is used.
- `scripts/loadtest.py` is the load test; [load-testing.md](load-testing.md) has the numbers.
