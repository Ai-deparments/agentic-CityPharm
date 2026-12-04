# Installing Agent Company for a client

A step-by-step guide for the person who installs the AI company on a client's server. **No programming needed**: on the
server you paste three lines from this page, and everything else is clicking through a setup page in your own browser.
O'zbekcha: [uz/install-for-a-client.md](uz/install-for-a-client.md).

At the end, the client has their own AI company on their own server: the owner and the staff write to a Telegram bot,
the AI departments answer, and everything is saved in the client's own database, backed up every night. The owner also
has web pages, the **monitor**: who asks what and how it was answered, and the company's systems, spreadsheets,
documents and departments. They run all the time, and with a domain the owner opens them from anywhere, a phone
included.

**Time:** about 2 hours of work: 15 minutes in the office, 30 minutes on the server, about an hour with the client's
owner (their data and the web pages). Waiting for the client (the server, the Claude key, payment, their systems' keys)
comes on top.

## Who does what

| Who | Does | Where |
|---|---|---|
| **The license holder** (our office: the one computer with our signing key) | prepares the client's company, prices it, signs its license after payment | Part A, our computer |
| **The installer** (you) | rents or gets the server, installs, connects Telegram, hands over to the owner | Parts B, C, D, the client's server |
| **The client's owner** | gives you what is in the checklist below, links their Telegram, invites their staff, gets the web pages | Part C |

## The checklist: get these before you start

| What | From whom | Notes |
|---|---|---|
| Company name, what the business does, its branches | the client | 2-3 sentences: what they sell, where, what hurts |
| Which departments they bought | the quote (Part A) | e.g. HR, procurement, marketing |
| A **server** | rent one (or the client gives one) | Ubuntu **24.04 LTS** (22.04 works too), 2 CPU, **4 GB RAM**, 40 GB disk, internet. Rent it **in Uzbekistan**: the personal-data law expects citizens' data to be kept in the country (check with the client if unsure). You receive: the server's **IP address**, a **user name** (often `root`) and a **password** or key. **Two servers** (their data on theirs, our code on ours): [two-servers.md](two-servers.md) first |
| A **Claude API key** | the client's own Anthropic account (or ours, if we resell usage) | console.anthropic.com → API keys → Create key. One key per client. A new key starts at the lowest limit (about 50 requests a minute): before real staff use it, add enough credit for the next tier, or tell the license holder to set `concurrency: 4` |
| A **Telegram bot** | you make it in 2 minutes | Telegram → @BotFather → `/newbot` → a name (e.g. "Acme AI") → a username ending in `bot` → copy the **token** (`123456789:AAH…`) |
| The **owner's phone with Telegram** | the owner | in Part B they send one message to the bot to be linked as the owner |
| Keys of their systems (BILLZ, MoySklad, hh.uz …) | the client | only if they want real data now; without them the agents use demo data and say so. Connected in Part C, on the **Connections** page |
| Their **spreadsheets** | the client | sales, stock, prices or purchase orders kept in Excel or CSV, when they have no system with an API: the agents answer from them (Part C, **Spreadsheets** page; [data.md](data.md)) |
| Their **documents** | the client | rules, price lists, instructions: Word, Excel, PDF, CSV, text (Part C, **Knowledge** page) |
| **Voice** | the client | voice is on in every company: an **OpenRouter** key (openrouter.ai → Settings → API Keys) hears voice messages and answers them aloud, one key both ways (`openrouter`, `openrouter-tts`); a **Google AI Studio** key (aistudio.google.com → Get API key) only if they choose `gemini-tts` instead. Tell the client that voice messages and answers go to those services ([voice.md](voice.md)) |
| A **domain for the API** | the client | only if their own app (website, mobile app, CRM) will talk to the AI company: a subdomain like `api.client.uz` whose DNS **A record** points to the server's IP, and ports **80 and 443** open in the hosting provider's firewall ([fronts.md](fronts.md#on-the-internet-over-https)) |
| A **domain for the web pages** | the client | only if the owner wants the web pages from anywhere, a phone included: another subdomain, like `admin.client.uz`, with its DNS **A record** pointing to the server's IP, and the same ports 80 and 443. Without it the pages open through an SSH tunnel ([web-access.md](web-access.md#always-on-and-at-the-companys-own-address)) |

A Claude subscription instead of the API key only when the owner chooses it: its usage limits are the subscription's
own, and whether Claude learns from the conversations is that account's privacy setting ([setup.md](setup.md#the-claude-subscription-instead-of-an-api-key)).
Keep every key and token private: never paste them in group chats, screenshots or tickets.

---

## Part A — In the office (the license holder), 15 minutes

All on the computer that holds our signing key, in the platform folder.

**A1. Create the client's company folder.** The folder name is `client-` and the company's short id: lowercase
letters, digits and dashes (`client-acme`, `client-shifo-dorixona`).

```bash
cd ~/Projects/agent-company
./bin/agentco new ~/clients/client-acme
```

It asks 7 short questions: name, industry (pick the closest), language, what the business does, branches, product
categories, the owner's name. The departments come from the industry's template and their systems from its usual
connectors, on demo data; the owner is linked later, through the bot. You should see an install plan and
`Written …/client-acme/company.yaml`. Branches and categories are asked here because agents are copied per branch and
per category; the departments, the systems and their keys are changed later on the web pages (**Departments**,
**Connections**), or by the next step.

**A2. Switch on exactly what was sold.** Add or remove departments, agents and packages:

```bash
./bin/agentco add hr --company ~/clients/client-acme/company.yaml
./bin/agentco remove marketing --company ~/clients/client-acme/company.yaml
./bin/agentco packages --company ~/clients/client-acme       # what exists, with ● for what is on
```

Voice messages are on without a line in company.yaml: every agent takes them and answers aloud, through Gemini on
OpenRouter ([voice.md](voice.md)). A `voice:` block narrows who takes voice (`agents: [ceo, hr]`), answers in text
only (`answer: text`) or switches it off (`agents: []`); `connectors: speech:` / `tts:` choose other systems. The
OpenRouter key goes in on the client's server (Part C, **Connections**).

**A3. Check it.** `0 errors` is required. (Once licenses are switched back on, the warning "No license yet" is normal at this point.)

```bash
./bin/agentco plan ~/clients/client-acme
```

**A4. Price it.** This writes the quote to send to the client: `quotes/Q-acme-<date>.md` in their folder.

```bash
./bin/agentco quote --company ~/clients/client-acme
```

The first time, it creates our price list at `~/.agentco-vendor/vendor.yaml` from an example: put our real prices
and contact there and delete the line `example: true` ([licenses.md](licenses.md)).

**A5. Skip: licenses are switched off** (since 2026-10-20, [licenses.md](licenses.md)). A company installs and runs without one. The steps below are kept for the day they are switched back on.

*(When on) After they pay: sign the license.* It covers exactly what is switched on, for the months they paid.

```bash
./bin/agentco license issue --company ~/clients/client-acme --months 12
```

You should see `License acme-… for Acme: valid until …` and `license.json` appears in their folder.

**A6. Pack the company's file for the installer.**

```bash
cd ~/clients && zip -r client-acme.zip client-acme
```

The platform itself is not packed: our server takes it from GitHub (B2–B3), always `Agentic`'s `main`, the version the
platform team released. **On the client's own computer** (they want it on their premises, on a machine that stays on
day and night; Ubuntu or macOS, not Windows) it never gets git: the platform team also runs `make template`, which
makes `../agent-company-v<version>.zip` from committed files only, with no history and none of our internal notes. The zip holds no passwords, but it is the client's private data: send it directly, not
through a group.

---

## Part B — On the client's server (the installer), 30 minutes

**B1. Connect to the server, with the setup page's tunnel.** (Replace `SERVER_IP` with the server's address.)

```bash
ssh -L 8200:127.0.0.1:8200 root@SERVER_IP
```

It asks for the server's password. The line where you type now shows the server's name: everything you type runs on the
server. The `-L 8200:127.0.0.1:8200` part lets your own browser open the setup page that runs on the server, encrypted
inside the SSH connection; nobody else can reach that page. (Termius: the host's **Port Forwarding** → Local, port 8200 to
127.0.0.1:8200.)

**B2. Let the server read the platform: a deploy key, once per server.**

```bash
ssh-keygen -t ed25519 -N "" -C "agentic-acme" -f ~/.ssh/agentic && cat ~/.ssh/agentic.pub
```

Send the line it prints (`ssh-ed25519 AAAA… agentic-acme`) to the platform team. They add it to `Ai-deparments/Agentic`
→ Settings → Deploy keys → **Add deploy key**, titled with the client's id, **Allow write access** off. It lets this
server read the platform and nothing else; removing it on that page cuts the server off. Never put a person's GitHub
login or token on a client's server.

**B3. Clone and install: one line.**

```bash
git clone -c core.sshCommand="ssh -i ~/.ssh/agentic -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new" git@github.com:Ai-deparments/Agentic.git ~/agent-company && bash ~/agent-company/install.sh --yes --web
```

**On the client's own computer** skip B2 and the clone: copy the zip there (`scp agent-company-v*.zip root@SERVER_IP:~/`,
or drag it in with Termius or FileZilla), then
`python3 -m zipfile -e agent-company-v*.zip ~ && bash ~/agent-company/install.sh --yes --web`.

It puts the platform into `~/agent-company`, installs everything missing (PostgreSQL included: `--yes` answers its
questions; the web pages come built, so nothing is compiled on the server), and ends with:

```
Open this address in a browser:
  http://127.0.0.1:8200/setup#t=…
```

Keep this terminal window open while you use the page. (Not `root`? Start the line with `sudo `. No `git` on the
server? `apt-get install -y git` first.)

**The company's folder from its repository** (on our server, when the teams built it in `client-acme`). Before
B3's line, a second deploy key, this one for the client's repository (its team adds it on `Ai-deparments/client-acme`
→ Settings → Deploy keys, write access off), then the clone:

```bash
ssh-keygen -t ed25519 -N "" -C "client-acme" -f ~/.ssh/client && cat ~/.ssh/client.pub
git clone -c core.sshCommand="ssh -i ~/.ssh/client -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new" git@github.com:Ai-deparments/client-acme.git ~/agentco/client-acme
```

The clone holds only the teams' code (packages, prompts): `company.yaml` is the company's and never in git, so copy
the office's draft in once, `scp client-acme/company.yaml root@SERVER_IP:~/agentco/client-acme/` (it is in A6's zip
too). Add `--company ~/agentco/client-acme` at the end of B3's line, and skip **Upload the company's file** on the
page. From then on the settings are changed only here (`agentco add/remove`, the web pages); the company's own data
(settings, people, groups, roles, branches, documents, spreadsheets, keys) never goes back to git. Deploying the
teams' later code: `git -C ~/agentco/client-acme pull`, then
`./bin/agentco plan ~/agentco/client-acme` and `./bin/agentco restart`: a pull never touches that data.

**B4. In your browser: everything else.** Open that address (the whole line, with the part after `#t=`: it is a
one-time key). The page asks for the company:

1. **Upload the company's file** → choose `client-acme.zip` from the office. The page now shows the company and a
   checklist, **Getting it running**, with the next step highlighted (there is no *License* step while licenses are
   switched off).
2. **Claude API key → Add the key.** Paste it (it stays hidden), then the **daily limit** in dollars (start with 20). The
   key is checked with Anthropic on the spot.
3. **Telegram bot and owner → Connect.** *Yes*, paste the bot token. The page then says *"Now, from the OWNER's
   Telegram account, open https://t.me/… and press Start"* and shows a **QR code**: the owner points the phone's camera
   at it, Telegram opens the bot, they press Start (not in the room? **Copy the link** and send it to them). The page
   shows their name, you press *Yes*. Department groups can be linked here too, or later.
4. **The client's systems** — nothing to do here: the page shows each system's state (demo, real, a key missing).
   Their keys go in on the web pages, with the owner (Part C, **Connections**), and so do their documents
   (**Knowledge**) and any change of departments (**Departments**).
5. **Check and start.** It creates the company's database, checks everything, asks the AI a first question (about
   $0.02), starts the company and asks *"Start it automatically whenever this server restarts?"* — press **Yes**. This
   keeps the web pages running all the time too.
6. **Web pages → Make the accounts.** Type your own user name, your name and a password (twice), then **Make the
   accounts**. The page makes the owner's web account and yours, and signs you in with yours. It shows the owner's
   **user name** and **one-time password** once: write them down for Part C and give them to the owner only, never in
   a group or a screenshot. **Only the owner's** skips yours (B6 says how to make it later).
7. **Web pages on the internet** — only with a domain for the web pages (the checklist). **Put them online**, type the
   domain (`admin.client.uz`): the page gets the HTTPS certificate by itself, in about a minute.

When every step shows ✓, the page says **All set**. Press **Full check** once more: each line must be ✓, and any ✗
comes with its fix. Every ✗ must be fixed before handing over.

**B5. Close the page.** Press Ctrl+C in the terminal window. The company keeps running, and starts again by itself after
a server restart. So do the web pages: about 10 seconds after you close the setup page, they run on their own, at the
same address.

**B6. The web accounts, and coming back later.** Step 6 made two web accounts:
- **The owner's**, with the one-time password the page showed: it works for the first sign-in only, which then asks
  for a password of the owner's own.
- **Yours** (roles owner and **installer**), for coming back later. Switching departments and agents on and off is
  ours alone: only an account with the installer role does it (the owner's account sees the Departments page and
  changes nothing there; [web-access.md](web-access.md#departments-and-agents-are-ours)). The owner cannot give that
  role, nor change, reset or switch off an account that has it, on the **Accounts** page; on the server,
  `./bin/agentco users disable YOUR_NAME` does.

From now on the web pages ask everyone to sign in, and the `#t=…` address no longer opens them. They run all the time
on the server. To come back later (another bot, a change), connect with the same `ssh -L …` line, open
**http://127.0.0.1:8200/setup** and sign in with your account. The setup page opens only this way: never at the
domain.

On the server, in `~/agent-company`, if something is missing:

```bash
./bin/agentco users add YOUR_NAME --name "Your Name" --role owner,installer --temporary   # yours, if you pressed "Only the owner's"
./bin/agentco users role YOUR_NAME --role owner,installer        # yours, on a company set up before the installer role
./bin/agentco users passwd OWNER_USER_NAME --temporary           # a new one-time password for the owner
./bin/agentco users seed                                         # the owner's, if there is no account at all
```

A company set up before 2026-10-23 gave your account the admin role, and its owner and admins could switch
departments. After the update its owner and admins no longer can; give your account the installer role with the
second line (from another folder: `--company <folder>`). `./bin/agentco users` shows each account's roles.

Each line that makes a password prints it once.

**Without a browser.** The same steps exist as a menu in the terminal. Copy `client-acme.zip` to the server as well and
unpack it: `mkdir -p ~/agentco && python3 -m zipfile -e client-acme.zip ~/agentco`, then
`bash ~/agent-company/install.sh --company ~/agentco/client-acme` and answer its menu: `1` the Claude key, `4` → `1` the
bot and the owner, `6` check and start (the systems' keys and the documents: on the web pages, Part C). Once the company has started, it prints the owner's web user
name and one-time password; make yours with the first line of B6. A domain for the web pages: `4` → `7`.
`./bin/agentco status` and `./bin/agentco doctor` check it.

---

## Part C — Hand over to the owner, about an hour

1. **The owner writes anything to the bot** (e.g. *"Salom, bugun nima qila olasan?"*). The COO answers. `/help` shows
   how it works. `/hr …`, `/taminot …` go straight to a department.
2. **The owner invites the staff** — in the bot, in a private chat:
   ```
   /invite Aziz Karimov, Kadrlar menejeri, hr
   ```
   That is: name, role, and whom they may ask (departments like `hr taminot`, single agents, or `hammasi` for
   everyone). The bot answers with a one-time link (valid 7 days); the owner sends it to Aziz, Aziz opens it and
   presses **Start**. From then on Aziz can ask only what they were allowed.

   **Or without a link:** the person presses **Start** in the bot (or writes anything to it); the bot tells them their
   request has been sent. On the monitor → **Bot users** → **Waiting**, find them by their @username and press
   **Give access**: their name in the company, role, and whom they may ask. The bot tells them they have access.
3. **Tell the staff, in the client's words:** messages to the bot are **saved by the company and may be reviewed**,
   and nobody can delete them from the bot (the bot says this in `/help` too).
4. **Department groups (optional):** add the bot to a staff group, then on the setup page (B6 says how to open it again)
   → **Telegram bot and owner** → link the group to its department. In groups people mention the bot (`@acme_ai_bot …`)
   and that department's head answers.
5. **The web pages, with the owner.** With a domain for them, open **https://admin.client.uz** (on the owner's phone
   too). Without one, connect from your computer with `ssh -L 8200:127.0.0.1:8200 root@SERVER_IP` and open
   **http://127.0.0.1:8200**. The pages run all the time: no command is needed. The owner signs in with the user name
   and one-time password from B4, and chooses their own password. Go through the menu together:
   - **Live**, **People**, **Insights**: every question to the bot, who asked it, which department answered and how,
     and from which sources. **Needs a look**, **Refused** and **Failed** list what deserves a second look.
   - **Connections**: their systems. **Connect** asks for the system's key, **Check** shows real rows before anything is
     saved, then **Save and use real data**. Do this for every system whose key they gave.
   - **Spreadsheets**: their Excel or CSV files for sales, stock, prices or purchase orders. The page guesses the columns;
     **Check**, then **Save and use**. Later, **Upload a newer file** is all they need to keep it current.
   - **Knowledge**: drop their documents in, then try **What would an agent find?** with a question their staff would
     ask.
     If they bought the Legal department: **For: Laws**, the codes they work with, saved from lex.uz (one file per code,
     named after it: `Mehnat kodeksi.pdf`). The lawyer cites only these, and the answers are checked.
   - **Departments**: what is switched on. They see it and cannot change it: you switch, with your account (it has the
     installer role). Switch off what they do not use yet, and tell them to ask you when they want it on again.
   - **Bot users**: everyone who has written to the bot. Give waiting staff access by their @username, change what each
     may ask, or remove access.
   - **Accounts**: web accounts for their managers. **Administrator** may change things; **Viewer** only watches.

   What each page does: [data.md](data.md), [departments.md](departments.md), [web-access.md](web-access.md).

   With a domain, the owner and the managers they add open the pages from anywhere and sign in. Without one, the
   owner uses the bot day to day and opens the pages through the tunnel when needed. Either way, the setup page
   stays on the server, behind the tunnel.

Done. Write down for the client: the bot's username, the server's IP, and the owner's web user name (not the
password).

---

## Part D — Keeping it running

Most of it is on the web pages, which run all the time. Connect with `ssh -L 8200:127.0.0.1:8200 root@SERVER_IP`, open
**http://127.0.0.1:8200** and sign in with your web account (B6). The **setup page** is at `/setup`, the **monitor** at
`/`. The domain (`https://admin.client.uz`), when there is one, has the monitor but not the setup page. The commands
run on the server, in `~/agent-company`.

| Task | On the pages | Or in the terminal |
|---|---|---|
| Is it all right? | setup page → the checklist, then **Full check** | `./bin/agentco status`, `./bin/agentco doctor` |
| Something looks wrong: stop every action now | the owner writes `/freeze` to the bot (`/unfreeze` to undo): agents keep answering, nothing is changed, asked for in money or spent ([permissions.md](permissions.md#freeze-stop-every-action-at-once)) | `./bin/agentco freeze on`, `freeze off` |
| What is it doing right now? | setup page → **Log** | `./bin/agentco logs -f` (Ctrl+C to stop watching) |
| Start, stop, restart | setup page → **Today** → Start / Stop / Restart | `./bin/agentco restart` |
| Backups | **Automatic**, every night: the database and the company folder, 14 kept, in `~/agentco/client-acme/backups`. On the setup page: **Back up now**, **Check the newest** (proves it restores) | `./bin/agentco backup list`, `./bin/agentco backup check` |
| A copy of the backups somewhere else | A backup on the same disk dies with the disk. Ask a developer to set `backup.copy_command` once (e.g. rclone to cloud storage): [backups.md](backups.md) | |
| Renew the license | Nothing to do while licenses are switched off (A5). When on: the license holder signs a new one and sends `license.json`: setup page → **License → Upload license…**. No restart needed for the same team | `./bin/agentco license install license.json` |
| They buy more (a department) | In the office: `add` (A2), new quote. Here: the monitor → **Departments** (signed in with your installer account) → switch it on → **Apply and restart** | `./bin/agentco add …`, `restart` |
| Switch off what they do not use (a department, or one agent) | the monitor → **Departments** → **Apply and restart** ([departments.md](departments.md)) | `./bin/agentco remove hr.analyst`, `restart` |
| Change the key, the daily limit, the bot | setup page → **Claude API key**, **Telegram bot and owner** | `./bin/agentco setup` → the menu |
| Connect a system (BILLZ, MoySklad, hh.uz …) | the monitor → **Connections** → **Connect**, **Check**, save | `./bin/agentco check billz --real` |
| Their Excel or CSV as data | the monitor → **Spreadsheets** ([data.md](data.md)) | |
| Add the company's documents | the monitor → **Knowledge** (or setup page → **Documents**), for everyone or for one department | copy them into `~/agentco/client-acme/knowledge/` |
| A law changed | the lawyer reads lex.uz's list of changes; save the new version of that code from lex.uz and add it again: the monitor → **Knowledge** → **For: Laws** (it replaces the old file) | copy it into `~/agentco/client-acme/knowledge/law/` |
| Web accounts for their managers | the monitor → **Accounts** → **Add account** | `./bin/agentco users add NAME --role viewer --temporary` |
| A new employee in the bot | they press Start in the bot; the monitor → **Bot users** → **Give access** (check the @username) | `/invite` in the bot, or `./bin/agentco invite NAME --can-ask hr` |
| Change what someone may ask, or take access away | the monitor → **Bot users** → **With access** → **Change** or **Remove access** | `./bin/agentco people set NAME --can-ask hr`, `./bin/agentco people remove NAME` |
| Someone forgot their web password | the monitor → **Accounts** → **Reset password** | `./bin/agentco users passwd NAME --temporary` |
| Their own app needs the AI company | setup page → **More bots and an API → Add an API** (who it may act for), then **Make an API reachable from the internet**: the domain, and it sets up HTTPS by itself | `./bin/agentco front public app --domain api.client.uz` |
| The web pages from anywhere (a domain) | setup page → **Web pages on the internet → Put them online** | `./bin/agentco ui public --domain admin.client.uz` (`--off` takes them off) |
| See who asks what | the monitor → **Live**, **People**, **Insights**; **Needs a look** for what looks wrong | or the database in **TablePlus** over SSH (below) |
| Update the platform | when the platform team says a new version is out: in `~/agent-company`, `./bin/agentco backup`, `git pull` (on the client's own computer: copy the new zip and `unzip -o` it over `~/agent-company` instead), `./install.sh --no-setup`, `./bin/agentco restart`. The database is upgraded automatically on start. Never change files in `~/agent-company` on the server: `git pull` would refuse, and the next update would lose them |

**Seeing conversations (TablePlus):** in TablePlus → *Create a new connection* → **PostgreSQL** → **Over SSH**:

- *SSH*: the server's IP, user `root` (or yours), its password.
- *Database*: everything is in one line of the company's settings. On the server run
  `grep DATABASE_URL ~/agentco/client-acme/.env`; it looks like
  `postgresql://agentco_acme:PASSWORD@127.0.0.1:5432/agentco_acme`, which means: user `agentco_acme` (before the
  `:`), password (between `:` and `@`), host `127.0.0.1`, port `5432`, database `agentco_acme` (after the last `/`).
  That password is secret: never send it in a chat.
- Turn on read-only (safe mode) for that connection.

Then open **Views**: `question_answers` (every question next to its answer), `activity` (per month, department, agent
and employee), `flagged_messages` (requests worth a look, with the reason). What each one means:
[conversations.md](conversations.md#monitoring-what-people-ask-how-it-is-answered-what-looks-wrong).

---

## When something goes wrong

Always start with **Full check** on the setup page (or `./bin/agentco doctor`): it names the problem and the fix.

| You see | Do this |
|---|---|
| *"This company has no license, so it does not start."* (only once licenses are switched back on) | `license.json` is missing: get it from the license holder and upload it on the setup page (**License → Upload license…**), then **Check and start** |
| The page does not open: *"This site can't be reached"* | The tunnel is not there: connect with `ssh -L 8200:127.0.0.1:8200 …` (B1). Still nothing? The full check (`./bin/agentco doctor`) says whether the web pages run; `./bin/agentco service install` keeps them running. During B3–B5 keep the window where `agentco setup --web` runs open. *"Open the address printed in the terminal"* on the page: use the whole address, with its `#t=…` key (only before step 6 of B4) |
| `https://admin.client.uz` does not open | The domain's A record must point to the server, and ports 80 and 443 must be open: the full check tests it. Then `./bin/agentco ui public --domain admin.client.uz` again |
| No **Setup** at `https://admin.client.uz` | On purpose: the setup page opens only through the SSH tunnel, at http://127.0.0.1:8200/setup |
| The page asks for a user name and password, and the `#t=…` address no longer works | Normal once web accounts exist (B4, step 6): sign in with yours. No account? On the server: `./bin/agentco users add NAME --role owner,installer --temporary` |
| The Departments page shows every switch off-limits: "Departments are switched on and off by your installer." | The account has no installer role (the client's owner and admins never do). Ours: `./bin/agentco users role OUR_ACCOUNT --role owner,installer` on the server, then reload the page |
| *"Too many wrong passwords. This account is locked for 15 minutes."* | Wait 15 minutes, or on the server: `./bin/agentco users passwd NAME --temporary` (a new one-time password) |
| *"This account is switched off. Ask the owner."* | The owner switches it back on: the **Accounts** page → **Enable**, or on the server `./bin/agentco users enable NAME` |
| The bot does not answer someone | Only invited people get answers in private chats (on purpose). Check `./bin/agentco people`; if they are missing, the owner invites them (Part C). Everyone silent? The setup page says whether it runs — stopped → **Check and start** |
| *"Today's AI spending limit is reached; work continues tomorrow."* in the chat | The day's spending limit was used up. To raise it: **Claude API key** on the setup page asks for the daily limit too |
| A ✗ for the Claude key in the full check | The key was deleted or the account has no credit: a new key / credit, then **Claude API key** on the setup page |
| Not running after the server restarted | `./bin/agentco service install` (switches auto-start on), then `./bin/agentco start` |
| PostgreSQL is not running | `systemctl start postgresql`, then `./bin/agentco restart` |
| Slow answers when many people write at once | Normal under a burst: answers queue. If it happens every day, tell a developer ([load-testing.md](load-testing.md)) |
| Anything else | `./bin/agentco logs` (the last lines say what failed) and send `./bin/agentco doctor`'s output to a developer — it never prints keys or passwords |

## Words used on this page

| Word | Meaning |
|---|---|
| **Server** | a computer in a data center that runs all the time; the client's AI company lives on it |
| **SSH** | the way to type commands on a server from your computer (`ssh root@IP`) |
| **SSH tunnel** | the `-L 8200:127.0.0.1:8200` part of the ssh line: your browser reaches the server's setup page through the encrypted SSH connection, and nobody else can |
| **Setup page** | the page `agentco setup --web` prints the address of: the whole install and its upkeep, by clicking. Later, the web pages' `/setup`, through the SSH tunnel only |
| **Monitor** | the company's web pages, always on (`agentco ui` prints their address): who asks what, live, and the company's connections, spreadsheets, documents, departments and web accounts |
| **Web account** | a user name and password for the web pages (not for Telegram). The owner's is made at the end of setup (B4, step 6); the owner adds the others |
| **Domain**, **HTTPS** | a name like `admin.client.uz` that points to the server; HTTPS is the encrypted way browsers reach it, with a certificate the server gets by itself |
| **One-time password** | a password for the first sign-in only; the page then asks for one's own |
| **Terminal** | the window where you type commands (Terminal on a Mac, PowerShell on Windows) |
| **Platform folder** | `~/agent-company`: our software, the same for every client |
| **Company folder** | `~/agentco/client-<id>`: this client's settings (`company.yaml`), keys (`.env`), documents, backups, license |
| **Claude API key** | the password that lets the company use Claude (the AI); every answer costs a little from it |
| **Bot token** | the password of the Telegram bot |
| **License** | our signed file (`license.json`) saying what this client paid for and until when; switched off since 2026-10-20 (A5) |
| **Database (PostgreSQL)** | where every message, answer and cost is kept; one per client, on their server |
| **Backup** | a nightly copy of the database and the company folder, to restore from after a disaster |
