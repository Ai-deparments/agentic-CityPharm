# Fronts: one company, many doors

A **front** is a door people use to reach the AI company: a Telegram bot, or an HTTP API that the client's own app
calls. A company can have as many as it needs: the main bot for everyone, a separate bot for HR, a CEO bot only the
owner can use, an API for the client's website or CRM.

```
 Telegram: main bot   Telegram: HR bot   Telegram: CEO bot   HTTP API ← website, mobile app, CRM, an aiogram bot …
          \                  |                  |                /
           └──────────────── CompanyAPI (runtime/api.py) ───────┘   who may use it, who answers, who can be reached,
                                     │                               who may decide approvals — all in code
                                   Engine: agents, tools, delegation, approvals, budget, memory
```

Every front goes through the same `CompanyAPI`, so the rules are the same everywhere and a new front only has to
translate messages to and from its app.

Each front has:

| Setting | Meaning |
|---|---|
| `entry` | who answers when nobody is named: a department (its head), an agent id or a persona. Default: the COO. |
| `reach` | who can be asked through it: departments or agents, or `"*"` for everyone. The entry is always included. |
| `access` | `members`: people in `people:` (a person's own `fronts` can narrow it); `owner`: only the owner. |
| `label` | how people see it: "HR bot", "CEO bot", "Website". |
| `token_env` / `key_env` | the `.env` variable with the bot token or the API key. Default `<ID>_BOT_TOKEN` / `<ID>_API_KEY`. |
| `host`, `port` | API fronts only. Default `127.0.0.1:8300`: only programs on this server reach it. The internet reaches it over HTTPS (`public_url`). |
| `acts_for` | API fronts only: the people the app may name as `user` (names or Telegram ids from `people:`, or `"*"` for everyone who may use the front). Default: nobody, so the app asks only as itself. |
| `as_owner` | API fronts only: the app may act for the owner too. Default `false`: never, even if the owner is listed. |
| `approvals` | API fronts only: approvals may be seen and decided through the app. Default `false`. |
| `public_url` | API fronts only: its HTTPS address on the internet, e.g. `https://api.client.uz`. Set by `hrapp front public` (below). |

Telegram fronts also take **voice messages** for every agent (or those company.yaml `voice:` lists): the speech becomes text
through the `speech` connector and is asked like typed text (docs/voice.md). A command alone (`/ceo`, as the "/" menu
sends it) switches a private chat to that agent until another is picked.

## Who answers a message nobody was named in (routing)

On Telegram a plain message, typed or spoken, goes to **the agent whose work it is**, not to the entry to be handed
down the tree: "a PC for CS2 under $1800" goes straight to the PC configurator, "who is late today" to HR's agent.
One short model call (`runtime/routing.py`, `Engine.route`) reads the message, the chat's last three exchanges and the
one-line role of every agent this person may ask through this bot, and names one of them; that agent answers directly.
Before, the entry (the COO) delegated to a head, who delegated to the agent, and each wrote the answer again: one parts
question took 237 s that way and 21 s asked of the configurator by name.

- A follow-up ("cheaper?", "and with AMD?", "yes") stays with the agent that answered the chat last: the router sees
  the last exchanges (kept in memory for 30 minutes; `/new` and `/forget` clear them).
- Unsure, several departments, a greeting, the company as a whole: the entry answers, as before.
- Only agents this person may ask (`can_ask`, the front's `reach`, the license), and in a group only its department: a
  group given a whole department is routed within it, a group given one agent always gets that agent.
- Never routed: what a person names (`/konfigurator …`, or a bare `/konfigurator` that switches the chat), a private
  chat bound to one agent, a document or photo. The HTTP API is not routed: an app names `agent` or gets the entry.
- The call is masked like every other (people's details only as placeholders), costs one small model step (counted in
  the costs as `router`), and is audited `routed` (whom it went to, out of how many, how long it took; never the text).
  `HRAPP_ROUTING=off` in the company's `.env` switches it off.

## One company per server

The platform is the template. Each client gets its own server with a clean install of it, and only that company's
settings, keys and data (`client-<id>/`): nothing about any other client is ever on it. All the fronts here are that one
company's doors.

## In company.yaml

The main bot (`channels.telegram_bot_env`) is the front called `main` and needs no entry here. More fronts:

```yaml
fronts:
  hr:                          # a Telegram bot for HR staff
    label: HR bot
    entry: hr                  # the HR head answers
    reach: [hr]                # only HR can be asked here
    candidates: true           # strangers writing in private get HR's job interview (docs/hr-recruiting.md)
  ceo:                         # the owner's own bot
    label: CEO bot
    entry: ceo
    access: owner
  website:                     # an HTTP API for the client's own app
    type: api
    label: Website
    entry: cx
    reach: [cx, taminot]
    port: 8300
    concurrency: 8             # questions answered at once (default 16; 4 with the subscription); more get 429 "busy, retry"

people:
  - {name: Otabek, telegram_id: 111, owner: true}
  - {name: Aziz, telegram_id: 222, role: HR menejeri, fronts: [hr]}   # only the HR bot
  - {name: Malika, telegram_id: 333}                                  # no `fronts`: every members front
```

A Telegram bot answers up to 6 chats at the same time, so one long answer never makes everyone else wait; each
chat's own messages are answered in order.

Rules the plan checks (`./bin/hrapp plan`): a front's name is lowercase letters, digits and `-`; its entry and reach
exist in this company; no two fronts share a bot token or a port; a person's `fronts` exist.

## Adding one

```bash
./bin/hrapp front add hr --entry hr --reach hr --label "HR bot"          # asks for the bot token (hidden), checks it live
./bin/hrapp front add ceo --entry ceo --access owner --label "CEO bot"
./bin/hrapp front add website --api --entry cx --reach cx,taminot --label "Website"   # makes a key in .env
./bin/hrapp front list
./bin/hrapp front remove hr
./bin/hrapp restart                                                        # fronts start with the company
```

Or `./bin/hrapp setup` → **Telegram and other fronts**. Each Telegram front needs its **own** bot from @BotFather
(one bot can be only one front). Its "/" menu shows only what it can reach: the HR bot shows `/hr` and HR's people
(`/rauf`, `/bexruz` …), not `/moliya`.

**Whom each person may ask** is their own `can_ask` (see [permissions.md](permissions.md)), within the front's reach.

**Who can use a bot.** The owner can use every front. Invite people from the bot they should use:
`/invite Aziz Karimov, HR menejeri` sent to the HR bot (or `./bin/hrapp invite "Aziz Karimov" --front hr`) gives a
link to the HR bot, and Aziz can then use only the HR bot. Invites made in the main bot open every `members` front.
Removing a front never widens anyone's access: someone who could use only that front is left with none.

**Approvals** go out through the main bot. `/approve 12` works in any bot that reaches the agent that asked.

## Groups

One bot can serve several teams the way one bot per department would: each Telegram group the bot is in works with
**one department**, which the company chooses. The bot answers in a group only once the group is approved.
(`company.yaml` here means the company's settings as one file: `groups:` are kept in `company.private.yaml` beside it, on the company's server only, never in git: [clients-and-privacy.md](clients-and-privacy.md).)

**What the owner sees.**

1. Someone adds the company's bot to a Telegram group (or a group it is already in writes to it for the first time).
   The group is listed as **waiting** (company.yaml `groups:`, `status: pending`, with its title, who added the bot
   and when, on the company's clock). The bot says once in the group, in the company's language, that the group waits
   for the company's approval, and then stays silent there.
2. The owner gets a message in their own language: who added the bot to which group, with a button per department the
   bot reaches and **Block**. A press approves the group for that department (or blocks it) at once; only the owner's
   press counts (anyone else gets "only the owner"), and it is audited (`people.group_approved`, `people.group_blocked`).
3. Or on the web: **Manage → Groups** (`./bin/hrapp ui`; permission `people.manage`, like Bot users). Waiting groups
   come first; each shows its title, the bot, who added it and when, and its state. **Approve** asks for the department
   (only those the group's bot reaches) and, optionally, one agent of it who answers instead of the department's head;
   **Change** gives an approved group another department; **Block** / **Unblock**; **Remove** forgets a group (if the
   bot is still in it, its next message lists it as waiting again). Every change is audited (`people.group_approved`,
   `people.group_changed`, `people.group_blocked`, `people.group_unblocked`, `people.group_removed`: who, from where,
   the group's id and title). Approving tells the group in Telegram which department answers there.
4. Or in the terminal:

```bash
./bin/hrapp groups                                          # every group, waiting first
./bin/hrapp groups approve -1001234567890 --department hr   # [--agent hr.recruiter] [--front hrbot]
./bin/hrapp groups block -1001234567890                     # the bot leaves it
./bin/hrapp groups unblock -1001234567890                   # waits for approval again
```

**In an approved group** the bot answers when it is mentioned, replied to, or called with `/ask` (or `/hr …`), as in
any group. Plain questions go to the department's head (or the agent the group was given). **Everyone there may ask only
that department** — the owner included, and the same in every delegation, notify and recall of the work
(`CompanyAPI.group_scope` is the limit of each question asked in the group, enforced in code) — and people who are
not in `people:` are answered as members of the group. `/moliya …` in the HR group gets a short refusal that says the
group is for HR and that other departments are in a private chat with the bot.

**Waiting, blocked, left.** Nothing in these groups reaches an agent. A blocked group gets nothing at all and the bot
leaves it (and leaves again if someone adds it back). When the bot is removed from a group, the group is `left`;
added again, it waits for approval again (the department it had is kept as a suggestion). A group that Telegram turns
into a supergroup (a new chat id) keeps what it had.

```yaml
groups:
  - {chat: "-1001234567890", title: HR jamoasi, front: main, status: approved, department: hr,
     added_by: "Otabek Zairov (@otabek) · 111", added_at: "2026-10-15T10:30:00+05:00"}
  - {chat: "-1009876543210", title: Kassirlar, front: main, status: approved, department: moliya, agent: moliya.kassir}
  - {chat: "-1005555555555", title: Begona guruh, status: blocked}
```

`status`: `pending` | `approved` | `blocked` | `left`; `department` is required when approved (an installed department),
`agent` is one agent of that department. `features:` switches on what an installed package's chat commands do in an
approved group, with that feature's settings: `features: {attendance: {branch: Chilonzor}}` lets staff check in and out
there with the bot's buttons and posts the day's report there every evening (the `attendance-checkin` package,
[attendance.md](attendance.md)); `attendance: true` is on without settings, `{enabled: false, …}` is off with its
settings kept. Switch one on or off on the Groups page (an approved group's **Turn on: Attendance**, audited
`people.group_feature`) or with `./bin/hrapp groups feature -1001234567890 --feature attendance [--off] [--branch
Chilonzor]`; the plan points out a feature no installed package offers. A package's commands work only there (and, if
the package allows it, in private chats of people who may use the bot — for someone who holds roles, only when a role
gives the feature: [permissions.md](permissions.md#roles)), always through `CompanyAPI.chat_command`. The running bots
apply a change at once (they re-read company.yaml). The plan (`./bin/hrapp plan`) refuses one chat
listed twice for the same bot, and points out a group whose department was switched off or whose bot does not reach
it: that group is silent until it is given another department. Each bot (front) has its own groups: an entry names its
`front` (default `main`).

**Groups linked in the setup** (a department's or an agent's `telegram_chat`, from the terminal setup) work as approved
groups and show on the page as "linked in setup"; a change made on the page or with `hrapp groups` gives them an
entry of their own, which wins over the link.

## The HTTP API

Start: add an API front, then `./bin/hrapp restart`. The key is in the company's `.env` (`WEBSITE_API_KEY` for the
front `website`). Give it only to your app's **server**. Never put it in a browser page or inside a mobile app.

| Call | What it does |
|---|---|
| `GET /v1/health` | `{"ok": true, "db": "ok"}`; 503 while the database is unreachable; no key needed |
| `GET /v1/front` | this front: company, entry agent, departments it reaches |
| `GET /v1/agents?user=Aziz` | the agents it can reach (for that person: whom they may ask): id, name, persona, role, department |
| `POST /v1/ask` | `{"text": "...", "agent": "hr", "user": "Aziz", "conversation": "web-42", "stream": false}` → the answer |
| `GET /v1/conversations/web-42/messages?user=Aziz&agent=hr&limit=50&before=…` | the conversation, newest first, one page (`next` → the following page) |
| `POST /v1/conversations/web-42/new` | `{"user": "Aziz", "agent": "hr"}`: a fresh context (the history stays) |
| `DELETE /v1/conversations/web-42?user=Aziz` | the conversation's messages deleted |
| `GET /v1/approvals?user=Otabek` | approvals this person may decide |
| `POST /v1/approvals/12` | `{"decision": "approve", "user": "Otabek"}` |
| `GET /v1/openapi.json` | all of the above as an OpenAPI 3 document: load it into Postman, Insomnia or a client generator |

Every call but `/v1/health` needs `Authorization: Bearer <key>`. The endpoints are a Django app
(`hrapp/apps/api`, django-ninja); the runtime serves each API front on its own port.

- `agent`: optional; a department, persona or agent id within the front's reach. Default: the entry.
- `user`: optional; the person your app signed in, by name or Telegram id from `people:`. The company sees who is asking,
  and that person's `can_ask` applies (`GET /v1/agents?user=…` lists only whom they may ask). Without `user`, the call
  is your app's own: it reaches what the front reaches (`members` fronts only).
- **Whom an app may name is the company's decision, not the app's.** The front's `acts_for` lists them (or `"*"`); a
  name outside it gets 403 `acts_for`. The owner only with `as_owner: true`, approvals only with `approvals: true`
  (otherwise 403 `approvals`). So a leaked key never carries the owner's powers unless the company gave them to that
  app. The app is still trusted to say which of its listed people is signed in: give `as_owner` and `approvals` only
  to an app that checks its own sign-in.
- `conversation`: optional; your app's id for a conversation (letters, digits, `_.:@-`). The question and the answer are
  kept in it, and the agent sees its recent messages ([conversations.md](conversations.md)). It always belongs to the
  `user`: two users sending the same id have separate conversations. Without it, each user has one default conversation.
- `Idempotency-Key` header: send one (a UUID) with every question and resend the same one when you retry after a
  timeout: a retry gets the stored answer (`"replayed": true`, header `Idempotent-Replayed: true`) instead of a second,
  paid run; the same key with a different question gets 422; while the first is still running, 409.
- Answers: `{"run", "agent", "answer", "steps", "tools", "cost_usd", "media", "conversation", "message_id"}`. `media` lists the pictures and videos
  made while answering (or by an approved generation): `[{"kind": "photo" | "video", "url": "https://…"}]`, so your app
  can show them. A Telegram bot sends them as photos (several as one album) and videos. A file a tool made for the
  person (an .xlsx of a whole list, [files.md](files.md) → Files the agents give) is `{"kind": "document", "path": …}`,
  a path on the company's server: a Telegram bot sends it as a document.
- Errors: `{"error": code, "message": text}` with 400 (bad request: `body` when it is not a JSON object of at most
  64 KB, or a field has the wrong type — the message names it), 401 (key), 403 (access, reach, user), 404 (unknown
  agent, approval or address), 405 (`method`: another method; the `Allow` header says which), 413 (text over 8000
  characters), 429 (busy: the front's `concurrency`, 16 questions at once unless set — a question first waits up to
  20 s for a free slot; then 429 with `Retry-After` — or the daily budget; retry after that many seconds),
  502 (the Claude call failed). A body over 1 MiB is refused before it is read (413).

```bash
KEY=$(grep '^WEBSITE_API_KEY=' ~/hrapp/client-acme/.env | cut -d= -f2-)
curl -s http://127.0.0.1:8300/v1/ask -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
     -d '{"text": "Bugun qaysi filialda un tugaydi?", "user": "Malika"}'
```

**Streaming.** With `"stream": true` the answer comes as server-sent events while the company works: `start`, then
`turn_start` (an agent got a task), `tool_call` (it used a tool), `turn_end`, `llm_end` (with cost) …, and finally
`done` with the same fields as a normal answer, or `error`. They are the events the test board of `./bin/hrapp ui`
draws, for your own interface.

**From Python** (e.g. inside your own aiogram bot):

```python
from typing import Optional

import httpx

API = "http://127.0.0.1:8300"
HEADERS = {"Authorization": f"Bearer {KEY}"}

def ask(text: str, user: Optional[str] = None, agent: Optional[str] = None) -> str:
    r = httpx.post(f"{API}/v1/ask", headers=HEADERS, json={"text": text, "user": user, "agent": agent}, timeout=600)
    r.raise_for_status()
    return r.json()["answer"]
```

## On the internet, over HTTPS

An app on another machine (a website's server, a mobile app's server, a CRM in the cloud) reaches the API over HTTPS:

```bash
./bin/hrapp front public app --domain api.client.uz      # or: setup → Telegram and other fronts → Make an API reachable…
```

**What the company provides, once:**

1. A domain or subdomain for the API, e.g. `api.client.uz`.
2. A DNS **A record** for it pointing to the server's IP address (and an AAAA record if the server has IPv6).
3. Ports **80 and 443** open to the internet in the hosting provider's firewall (the server's own `ufw` is opened by
   the command). Port 80 is only for getting the certificate.

The command checks the domain resolves, installs **Caddy** (Ubuntu/Debian, as root or through `sudo`), writes
`/etc/caddy/Caddyfile` (never over someone else's sites), gets a free Let's Encrypt certificate that renews itself,
and waits until `https://api.client.uz/v1/health` answers. The API itself stays on `127.0.0.1`: Caddy passes the
requests to it inside the server, so nothing listens in plain HTTP outside. Your app then calls
`https://api.client.uz/v1/…` with the key. `--off` takes it off the internet again; `./bin/hrapp doctor` checks the
address.

The plan refuses an API `host` other than `127.0.0.1` unless `public_url` names the HTTPS address of a proxy in front
of it (for example your own nginx): plain HTTP would carry the key and every question and answer in clear text.

## Adding a new kind of front (WhatsApp, Slack, a web chat …)

Often you don't need to: anything that can call HTTP can use an API front. A kind built into the platform is small,
because the rules live in `CompanyAPI`:

1. `hrapp/schema.py`: add the kind to `Front.type`; `resolver._resolve_fronts` names its secret variable.
2. `hrapp/runtime/<kind>.py`: a class built with `(api: CompanyAPI, front_id, secret)` that receives messages from the
   service and, for each one:
   - finds the person: `api.person(...)`, then checks `api.may_use(front_id, person)`;
   - picks who answers: `api.resolve(front_id, name_or_None)`. It refuses (`FrontError` "reach") what the front can't reach;
   - asks: `api.ask(front_id, text, person=person, agent=agent, trace=…)`, and sends back `turn.text`;
   - for approvals, uses `api.pending` / `api.decide`; for invites, `api.invite` / `api.join`.
3. `hrapp/runtime/__main__.py`: start it for each front of that kind, the way Telegram and API fronts start.
4. Tests with a fake service, like `tests/test_fronts.py`.

Never call `engine.run` from a front. Going through `CompanyAPI` is what keeps access, reach and approvals the same on
every door.
