# Setting up a company on a computer or server (plug and play)

Like a new PC: unbox it, plug it in, answer a few questions, it works.

```bash
./install.sh
```

That one command installs everything into this folder (`.venv`, nothing system-wide) and starts the setup wizard.
Later, `./bin/agentco setup` opens the same wizard again, or a menu if the company is already set up.

**The same wizard in a browser:** `./install.sh --web`, or later `./bin/agentco setup --web`, prints the address of the
setup page instead: every question of the wizard as a form, the menu as buttons, plus uploading the company's zip from
the office, its license and documents, start / stop / restart, the full check, backups and the log. The page listens on
127.0.0.1 only and its address carries a one-time key; on a server it opens on your own computer through an SSH tunnel
(`ssh -L 8200:127.0.0.1:8200 root@SERVER_IP`; the terminal prints the exact line). Its last step, **Web pages**, makes
the owner's web account and yours. Close it with Ctrl+C: the company keeps running, and so do its web pages once the
auto-start is on (docs/web-access.md). The setup page then stays reachable as their **Setup** page, through the same
tunnel and with your account.

**Installing for a client?** Follow [install-for-a-client.md](install-for-a-client.md) ([o'zbekcha](uz/install-for-a-client.md)):
the company is prepared in our office first, then on their server `install.sh --web` opens the setup page,
where the company's zip is uploaded. This page is the wizard's reference.

## What you need

- A Mac or a Linux server (Ubuntu/Debian recommended; on Windows use WSL2) with **Python 3.10+** and internet access.
  Missing Python? `install.sh` prints the exact command for your system.
- **PostgreSQL**, the company's database, on the same server: Linux `sudo apt-get install -y postgresql`, macOS
  `brew install postgresql@17 && brew services start postgresql@17`. The setup creates the company's own database in it
  ([database.md](database.md)).
- A **Claude API key** for this company: https://console.anthropic.com → API keys → Create key. One key per company, so each
  company's usage is billed separately. Or, when the owner chooses it, the Claude subscription signed in on this
  machine ([below](#the-claude-subscription-instead-of-an-api-key)).
- Optional: a **Telegram** account to create the company's bot with @BotFather (2 minutes).
- No license: licenses are switched off since 2026-10-20 ([licenses.md](licenses.md)).

## The eight steps

| Step | What it asks | What it does with it |
|---|---|---|
| 1. System check | nothing | Python version, packages, can this machine reach Anthropic and Telegram |
| 2. About the company | name, what it does and what the AI should help with, staff language (uz/ru/en), branches, product categories, time zone, currency | the description goes into every agent's prompt, and may come later (menu `2`, or **Company details** on the setup page, which reminds you until it is there); one cashier / store manager / inspector per branch, one buyer per category |
| 3. Claude API key | an API key or the Claude subscription (asked first when Claude Code is on this machine); with a key: the key (hidden), daily spending limit in $ | the key is checked live with Anthropic (free call) including access to every model the company needs; saved to `.env`. The subscription is checked as signed in; it has no daily dollar limit |
| 4. Departments | "let Claude choose?" | Claude reads your description and the catalog and proposes departments (or you pick the closest template); it shows them, with the monthly cost on an API key. They are switched on and off later, on the web pages (**Departments**, by an account with the installer role: ours, docs/web-access.md), or with menu `3` |
| 5. Telegram | bot token from @BotFather | checked with Telegram; then **the owner just sends the bot a message** and is linked automatically (no ids to look up); optionally add the bot to department groups and pick which department each group is |
| 6. Connections and documents | nothing | shows which outside systems are connected, demo, or not yet. Their keys are added later on the web pages (**Connections**: checked, then saved), and so are the documents (**Knowledge**: every agent reads the relevant parts) |
| 7. Review and save | yes/no | writes the company folder, prepares the AI staff |
| 8. Test and start | yes/no ×3 | asks the COO a real first question (~$0.02 on an API key), starts the company in the background, and on a server turns on auto-start after reboot |

Press Ctrl+C at any time (on the setup page: **Stop**): nothing is lost, the next `./bin/agentco setup` continues where
you stopped.

## The Claude subscription instead of an API key

When the owner chooses it (the owner's decision, 2026-10-20), the company runs on the Claude subscription (Pro/Max)
signed in with Claude Code on this machine:

```bash
claude auth login          # once: opens the browser, sign in with the Claude account
./bin/agentco setup        # "How will the AI run?" → the subscription (or Enter at the key → "Use it?" → yes)
```

Every agent step then runs through `claude -p` on this machine: Claude Code's own tools are off, no personal settings,
hooks, memory or MCP servers are loaded, nothing is saved to its history, and the engine still enforces each agent's tool
list, approvals and limits. Each step takes about 6–8 seconds (each step starts Claude Code). What differs from an API
key:

- No daily dollar limit and no cost estimates: the subscription is not billed per use. Its usage limits are the
  subscription's own, and a busy company may reach them.
- Whether Claude may learn from the conversations is that account's privacy setting: turn off "help improve Claude".
- Each front answers 4 questions at once by default (16 with a key).
- Schedules run as with a key; `AGENTCO_SCHEDULES=off` in the company's `.env` pauses them (then restart).
- Auto-start runs the company as this machine's user, where Claude is signed in.

`./bin/agentco setup` → Claude API key switches to a key at any time.

## Where things go

```
agent-company/                 the platform (this folder): code, marketplace, .venv — the same for every company
~/agentco/client-<id>/         ONE company, everything it owns (back this folder up):
  company.yaml                 what is installed (no secrets) — the wizard writes it; you may edit it by hand
  .env                         API key, bot token (mode 600, never share or commit it)
  knowledge/                   the company's documents        packages/   its own packages
  build/<id>/                  prepared AI staff — rebuilt automatically when anything changes
  license.json                 what it may run, signed by us          backups/   the nightly backups (14 kept)
  logs/runtime.log             what it did              run/   pid and heartbeat while running
PostgreSQL (its own database)  every question, answer, approval, cost and note — never a file in these folders (database.md)
```

## Everyday commands

Run them in the platform folder. They find the company you set up last, or pass `--company ~/agentco/client-<id>`.

```bash
./bin/agentco status            # running?, staff, Telegram, today's spend vs the limit, approvals waiting
./bin/agentco logs -f           # what it is doing right now
./bin/agentco ask "Bugun qancha sotdik?"     # talk to it from this machine
./bin/agentco stop | start | restart
./bin/agentco setup             # change the key or limit, company details, departments, Telegram
./bin/agentco doctor            # checks everything and explains each problem with the fix
./bin/agentco add hr | remove marketing      # then: ./bin/agentco restart
./bin/agentco add hh --mode real              # a connector on the real system (its key: the web pages → Connections)
./bin/agentco freeze on | off | status        # stop every action at once; agents keep answering (permissions.md)
```

## Using it in Telegram

- **Just write** to the bot: the COO answers, and hands work to departments when needed.
- **Straight to a department:** `/yuridik Ijara shartnomasini tekshir` goes to the head of Legal. Any department works
  (`/moliya`, `/taminot`, `/hr` …), and so do names (`/jamshid …`) and agent ids; `/agent yuridik …` works too.
- **Type `/`** in the chat to see the menu of departments (the bot registers it when the company starts). `/help` explains.
- **Groups:** add the bot to a staff group and link the group to its department (`./bin/agentco setup` → Telegram); people
  mention the bot (`@yourbot …`) and that department's head answers. `/yuridik …` works in any group without a mention.
- **Approvals:** `/approve 12` or `/reject 12` from the owner or the named approver. Money is never approved by the
  person who asked for it ([permissions.md](permissions.md#approvals)).
- **Something looks wrong?** The owner writes `/freeze`: agents keep answering, but nothing is changed, asked for in
  money or spent until `/unfreeze` ([permissions.md](permissions.md#freeze-stop-every-action-at-once)).
- **Memory:** the agent remembers the conversation (after a restart too); `/new` starts a fresh one. Messages to the bot
  are saved by the company and may be reviewed, and nobody can delete them from the bot ([conversations.md](conversations.md)).
- **Adding people:** the owner writes `/invite Aziz Karimov, Ta'minot menejeri, taminot` to the bot (private chat) —
  the last part says whom Aziz may ask (departments, agents, or `hammasi` for everyone) — or runs
  `./bin/agentco invite "Aziz Karimov" --role "Ta'minot menejeri" --can-ask taminot`. That gives a one-time link (valid
  7 days); Aziz opens it and presses Start, and from then on he can use the bot for what he may ask. The owner gets a
  "joined" message. `--approver taminot` lets that person decide Ta'minot's approvals.
- **Who may ask whom:** `./bin/agentco people` lists everyone with their access; `./bin/agentco people set "Aziz"
  --can-ask taminot,data` changes it (applies at once); `./bin/agentco people remove "Aziz"` takes someone off.
  Agents working for a person keep to that person's access too. Details: [permissions.md](permissions.md).
- Only these people get answers in private chats. In a group linked to a department, the group's members can ask.

## More bots and apps (fronts)

One company can have several doors: the main bot for everyone, a separate bot for a department (HR staff use the HR bot
and reach only HR), a CEO bot only the owner can use, and an HTTP API for the client's own website, mobile app or CRM.

```bash
./bin/agentco front add hr --entry hr --reach hr --label "HR bot"          # a new bot from @BotFather; asks for its token
./bin/agentco front add ceo --entry ceo --access owner --label "CEO bot"
./bin/agentco front add website --api --entry cx --label "Website"          # an API; the key goes to .env
./bin/agentco front list
./bin/agentco restart
```

Or `./bin/agentco setup` → **Telegram and other fronts**. Invite people from the bot they should use
(`./bin/agentco invite "Aziz" --front hr`): they can then use only that bot. Details and the API reference:
[fronts.md](fronts.md).

## Finding candidates (HR)

Ask the recruiter: in Telegram `/hr Toshkentda 3 yil tajribali oshpaz kerak` (the HR head passes it on) or straight to the
recruiter by name (`/rauf …` in the fast-food template); on this machine
`./bin/agentco ask --agent recruiter "Toshkentda 3 yil tajribali oshpaz kerak"`, or pick the recruiter in the live view.

Where it looks:

- **hh.uz**, through hh's official API: `resume_search` for candidates, `vacancy_search` for what other employers ask and pay.
  hh gives no data without a token (since 2025), and resumes also need the company's paid employer access. To switch it on:
  register an application at dev.hh.ru under the company's employer account, then on the web pages → **Connections** →
  HeadHunter → **Connect**, paste `HH_TOKEN` (it is checked, then goes to the company's `.env`). Without the token, the recruiter
  says so and gives the hh.uz search link to open by hand; `./bin/agentco doctor` lists the missing token.
- **The public web**, through Claude's web search: LinkedIn public profiles as search results show them
  (`site:linkedin.com/in`), olx.uz job ads, Telegram job channels, company sites; it reads the promising pages.
- **Ready searches you open yourself** (the `recruiting` package): LinkedIn people search and a boolean string, hh.uz,
  olx.uz and Telegram, to run in your own accounts.

Every candidate comes with the link where it was found, and the answer ends with a list of sources (Manbalar).

What it does not do, on purpose: it never logs in anywhere and never automates LinkedIn or hh (both forbid it and ban
accounts for it) — no agent can even open their pages (blocked in code); it works from their search results and gives you
the links; it lists only public information and never invents a candidate; it does not store candidates' personal data
(Uzbekistan's personal data law: only with the person's consent). Bulk candidate lists need the hh employer token; LinkedIn
stays a step a person does, through the links it gives.

Cost: with an API key, each web search is $0.01 on top of tokens (counted in the daily limit); pages it reads cost only
their tokens. With the subscription, it uses Claude Code's own web search — the only Claude Code tools switched on, and
only for agents allowed the web.

## Watching the company (the monitor)

```bash
./bin/agentco ui
```

Opens the monitor in your browser: every question people send to the company's bots and apps, live — who asked,
where, which agent answered, how (who asked whom, which systems and tools, which documents and web pages), how long it
took, what it cost, and what needs a look (refused requests, tricks, password requests, failures). The menu shows the
business by department: **Overview** (the whole company), **Needs attention**, then each department with its questions
for the range; a department opens its own page (its numbers, its AI staff with theirs, its questions) and unfolds its
AI staff, each with a page of their own. **Manage** holds the rest: **People** and **Insights** show who uses the
company and how, for today, 7 or 30 days; Bot users, Costs, Structure (the departments switched on and off), Accounts
and the company's data. Details: docs/conversations.md#monitoring.
Run it next to the company (`./bin/agentco start` or `run`): the monitor reads the same database, so it shows Telegram
and API questions as they happen.

**Ask a test question** (in the menu, or `/board`) opens the board: the whole org, a question box, and the work drawn as
it happens — who got the question, who asked whom (a line flows between them), which tools were used and what they
returned, then the answer with the total time, AI steps and cost. **Replay ×3** plays a finished run again, fast and
free — good for showing it to a client. Its questions run on this computer as the owner (no `can_ask` limit).

Everyone signs in with a web account of their own, and their role decides what they may open (docs/web-access.md).
There is no sign-up page: setup makes the owner's account (or `./bin/agentco users seed` does), with a one-time
password replaced at the first sign-in. The owner adds people on the monitor's **Accounts** page or with
`./bin/agentco users add`.

With the auto-start on, the pages run all the time as their own service, and `./bin/agentco ui` only prints their
address. They listen only on 127.0.0.1. On a server they open through an SSH tunnel
(`ssh -L 8200:127.0.0.1:8200 root@SERVER`), or from anywhere over HTTPS once the company gives them a domain:
`./bin/agentco ui public --domain admin.client.uz` (docs/web-access.md). In the terminal, `./bin/agentco ask` shows a
test question's steps as text, and `./bin/agentco logs -f` the background service's work.

## Auto-start (servers)

Step 8 offers it; or later: `./bin/agentco service install`.

- **Linux:** a systemd service `agentco-<id>` that restarts on crash and starts on boot, and a second one,
  `agentco-<id>-web`, for the web pages (`agentco ui`, always on at port 8200). It needs root: if you are not root,
  the wizard prints the one command to run with `sudo`. After that, `start/stop/restart` go through systemd.
- **macOS:** two launchd agents in `~/Library/LaunchAgents`, `uz.agentco.<id>` and `uz.agentco.<id>.web` (no admin
  rights needed).
- A company whose auto-start was installed before the web pages had it: run `./bin/agentco service install` again
  (`./bin/agentco doctor` says so).
- Remove both with `./bin/agentco service uninstall`.

## Updating the platform

```bash
./bin/agentco backup          # a fresh backup first
git pull                      # or unpack the new zip over this folder (your companies live elsewhere and are not touched)
./install.sh --no-setup
./bin/agentco restart         # the database is brought up to date when the company starts
```

## Moving a company to another server

Make a backup (`./bin/agentco backup`; it holds the database and the company folder), copy the file to the new server,
install the platform there (`./install.sh --no-setup`), then `./bin/agentco backup restore <file> --company
~/agentco/client-<id>`: it puts the folder back, creates the database and its login, and restores every row
([backups.md](backups.md)). Then `./bin/agentco start --company ~/agentco/client-<id>`.

## Safety defaults

- Secrets live only in the company's `.env` (mode 600); `company.yaml`, logs and bundles never contain them.
- The runtime's MCP endpoint (for Open Executive) listens on `127.0.0.1` only; in Docker it listens inside the container and
  the host port is still bound to `127.0.0.1`.
- Nothing unknown people write to the bot in private chats reaches an agent: the bot only tells them, at most once a day, that their request is waiting for the owner (the monitor's Bot users page); approvals are accepted only from the owner or the named approver.
- The daily spending limit (on an API key) is enforced in code: when it is reached, work stops until the next day and people are told why.

## When something is wrong

`./bin/agentco doctor` — it checks Python, packages, `company.yaml`, the Claude key (live), the Telegram bot (live), whether the
owner is linked, whether it is running and alive, today's spend and free disk, and prints the fix for each problem.
The log is `./bin/agentco logs`.
