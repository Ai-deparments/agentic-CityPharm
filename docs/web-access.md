# Web access: accounts, roles and sign-in

The company's web pages (`./bin/agentco ui`: the monitor, the test-question board, the setup page) are for staff
only, and each person signs in with a web account of their own. What they may open depends on their role. They run
all the time next to the company, and a company with a domain for them opens them from anywhere over HTTPS. Decisions
and alternatives: [decisions/011](decisions/011-web-accounts-and-access.md) (accounts and sign-in) and
[decisions/013](decisions/013-the-web-pages-always-on-and-online.md) (always on, on the internet). Code: `agentco/apps/accounts/` (sign-in,
permissions), `agentco/apps/pages/` (the pages).

## The first account: seeded, never signed up

The pages have a sign-in page and no sign-up page. The owner's account is **seeded** into the company's database:

```bash
./bin/agentco users seed
```

It makes one account with the owner role, named after the person marked `owner: true` in company.yaml (`Otabek` →
user name `otabek`; `--username` and `--name` choose others), and prints a **one-time password**. The first sign-in
with it asks for a password of the owner's own. Seeding does nothing when the company already has web accounts.

Setup makes it by itself:
- **The terminal setup** seeds it as soon as the company has started, and prints the same two lines.
- **The setup page** (`agentco setup --web`) has a step of its own, **Web pages** → **Make the accounts**. It makes the
  owner's account (role owner) and, if the installer types a user name and password, an account for the installer
  too (roles owner and **installer**: see [Departments and agents are ours](#departments-and-agents-are-ours)), and
  signs the installer in with it. Everything is checked before anything is made. The owner's one-time password is
  shown once, on the installer's page, to give to the owner privately. **Only the owner's** makes just that one; to come
  back later, the installer makes their own in the server's terminal
  (`./bin/agentco users add YOUR_NAME --role owner,installer --temporary`).

Until the first account exists, the pages open with the one-time key that `./bin/agentco ui` (or the setup page)
prints in the server's terminal. Whoever sees that terminal already controls the server, so this is safe, but the key
cannot make accounts, and it works only on the server itself (through the SSH tunnel), never at the public address.
From the first account on, everyone signs in, and the key opens nothing. That is why the setup page makes the
installer's own account in the same click: the installer is signed in before the key closes.

## Always on, and at the company's own address

The auto-start (`./bin/agentco service install`, which setup offers when it starts the company) runs the web pages as
a second service next to the company. With systemd it is `agentco-<id>-web`; with launchd it is
`uz.agentco.<id>.web`, which logs to `logs/web.log`. They:
- listen on port 8200 (company.yaml `web.port`);
- start at boot;
- come back by themselves 10 seconds after they stop, or once another program frees their port.

While they run, `./bin/agentco ui` only prints their address.

**Without a domain** they are reached through an SSH tunnel from the installer's or owner's own computer:

```bash
ssh -L 8200:127.0.0.1:8200 user@SERVER_IP          # then open http://127.0.0.1:8200
```

**With a domain** (Linux), they open from anywhere, a phone included:

```bash
./bin/agentco ui public --domain admin.client.uz    # the pages at https://admin.client.uz
./bin/agentco ui public --off                       # back to the SSH tunnel only
```

You can also do it from `./bin/agentco setup` → **Telegram and other fronts** → **Make the web pages reachable from
the internet**, or from the setup page's step **Web pages on the internet**.

It needs a DNS A record for the domain pointing to the server, and ports 80 and 443 open. The same Caddy that puts an
API on the internet (`agentco front public`, docs/fronts.md) gets a Let's Encrypt certificate and forwards to the
pages. One Caddyfile holds every site, and each change rewrites them all together. The address is kept in
company.yaml:

```yaml
web:
  public_url: https://admin.client.uz
  # port: 8200        (the plan refuses a port an API front uses, and an address that is not https://)
```

At that address:
- **everyone signs in.** The one-time key never works there, and no page opens while the company has no account.
- **The setup page is not there.** `/setup` goes to the monitor, and its requests are refused. Setup stays on the
  server, through the SSH tunnel, where opening it already means controlling the server.
- **Only Caddy's HTTPS is accepted.** The pages accept their domain only when Caddy says the request came over HTTPS,
  and they tell browsers to use HTTPS only (HSTS). The session cookie is `__Host-agentco_session`, `Secure`.

`./bin/agentco doctor` (and the setup page's full check) says whether the company has web accounts, whether the pages
are always on and answering, and whether the public address answers over HTTPS.

## Adding people

**On the page:** the monitor → **Accounts** (the owner sees it) → **Add account**: name, user name, e-mail (optional),
role. The page shows a one-time password once; give it to the person privately. At their first sign-in they must
choose their own. **Role**, **Reset password** (a new one-time password; signs them out everywhere), **Sign out**
(ends their sessions) and **Disable** (signs them out; they cannot sign in until enabled again) are on each row.

**In the terminal:**

```bash
./bin/agentco users                                    # who has an account, their roles, last sign-in
./bin/agentco users add malika --name "Malika Yusupova" --email malika@company.uz --role viewer --temporary
./bin/agentco users passwd malika                      # a new password, typed twice (or --temporary)
./bin/agentco users role malika --role admin
./bin/agentco users disable malika                     # enable to undo
./bin/agentco users signout malika                     # end every session of the account
./bin/agentco users roles                              # the roles and what each permission means
```

Passwords are typed without echo, never given on the command line (`--password-stdin` reads one line, for scripts).
The first account made in the terminal is the owner; later ones are viewers unless `--role` says otherwise.

## Roles and permissions

Every page and action checks a **permission**; a **role** is a set of permissions.

| Permission | Lets them |
|---|---|
| `monitor.view` | see the monitor: every question and answer, people, insights and costs |
| `agents.ask` | ask the agents test questions from the board (spends the company's budget) |
| `agents.manage` | change departments and agents: switch them on and off (the Departments page, the setup page's Departments step). Installer-only: below |
| `company.edit` | change the company's information and the documents the agents read |
| `settings.view` | see the setup page: the checklist, the full check, the log and backups |
| `settings.manage` | change keys, bots and connections; start and stop the company; backups; the license |
| `users.manage` | add web accounts and change their roles |
| `people.manage` | let people use the company's bots and choose whom each may ask (the Bot users page, docs/permissions.md); make, change and remove roles (the Roles page, docs/permissions.md → Roles); approve, block or remove the Telegram groups the bots are in (the Groups page, docs/fronts.md) |
| `business.view` | see the owner's business page: sales, money, people and what needs attention (docs/business-home.md); with it alone, home opens on it and the conversations stay closed |
| `staff.view` | see the staff list: who works at which branch, their phones and whether their Telegram is bound (the Staff page, docs/staff.md) |
| `staff.manage` | add, change and mark staff as left, give them roles, import them from Excel, invite them to bind their Telegram, and change the branches |
| `marketing.view` | see the Marketing pages: each brand's Instagram numbers by day, its best posts, its ads and its Direct conversations, and Marketing → Connections (docs/marketing.md → Marketing pages); with it alone, home opens on them |
| `seller.view` | see Marketing → Messages, the seller desk (docs/seller-desk.md): every customer conversation of the seller on Telegram, Instagram and amoCRM's chats, its orders, leads and handoffs, demand, the channels' state; take a list away as an Excel file |
| `seller.answer` | answer customers there, take a customer from the AI seller and give them back, mark the stage, move orders, leads and handoffs |
| `seller.manage` | stop or start the AI seller on a channel, and connect its Telegram bot (Marketing → Connections) |

| Role | Permissions |
|---|---|
| **owner** | everything (`*`), including permissions added later, except `agents.manage` |
| **admin** | everything except `users.manage` and `agents.manage` (`people.manage`, `staff.view`, `staff.manage`, `business.view`, `marketing.view` and `seller.*` included) |
| **viewer** | `monitor.view`, `business.view` |
| **installer** | our team: `*` and `agents.manage`. Our own accounts hold it next to owner (owner + installer); never a client's |

A role's change applies at the person's next click: permissions are read on every request. The last active owner can
be neither disabled nor lose the owner role, so the company cannot lock itself out. A new role is rows in the
database (`web_roles`, `web_role_permissions`), not code; a new permission is one line in `agentco/apps/accounts/permissions.py`
plus the check where it is needed.

### Departments and agents are ours

Which departments and agents a company runs is what it bought from us (the owner's decision, 2026-10-23; licenses are
switched off, docs/licenses.md). So `agents.manage` is **installer-only** (`permissions.INSTALLER_ONLY`): `*` and
`agents.*` never give it, only a grant of the key itself, which only the built-in role **installer** has (accounts
migration 0002 made it and took the permission from admin). The client's owner and admins see the Departments page and
change nothing on it: its switches are off-limits and a line says that the installer switches them; the apply request
and the setup page's Departments step answer 403 (`auth.installer_only`).

Nor can the owner give it to themselves: Accounts (`users.manage`) gives no role that grants what the person giving it
does not hold, and does not change, reset, sign out or disable an account that holds it (403 `user.installer_only`).
Only an installer's account, or the server's terminal, does.

The terminal is unchanged: `agentco add/remove` and `agentco setup` → Change departments are run by whoever has the
server, which is us. On a company set up before this, give our account the role on the server:

```bash
./bin/agentco users role OUR_ACCOUNT --role owner,installer --company <folder>
```

### Departments: an account that sees only some

An account sees every department unless it is limited to some: on **Manage → Accounts**, **Departments** on its row
(or when adding it), tick **Only some departments** and the departments it may see (`web_users.departments`, accounts
migration 0003; NULL is every department). It applies at the account's next click, like a role.

What a limited account keeps of its roles (`permissions.within`): only `monitor.view` and the permissions of its
departments' own pages (`permissions.DEPARTMENT_PAGES`: the Marketing pages and the seller desk, `marketing.view` and
`seller.*`, are the `marketing` department's; a company's build that adds such pages adds theirs, e.g. a sales
dashboard). So, whatever its role:
- its menu is its department's panel: on top the company and "HR panel" (with the company's logo, in a client
  project's build that has one: docs/design.md), then its department's own page (its AI staff and the questions asked
  of them), where it opens, then the department's own pages that the company's build adds; no Conversations, Needs
  attention or AI staff group, which show the whole company. The conversations, the work in progress, the live stream
  and the numbers are those departments' alone (a question belongs to the department of the agent it was asked of);
  another department's question answers 404, as if there were none;
- People, Insights and Costs (the whole company's) are not in its menu and answer 403 `auth.departments`, as do the
  board's `/api/org` and `/api/status`;
- the business page, the board, Manage (bot users, groups, roles, staff, accounts, settings, data) and the back office
  are closed: their permissions are not kept.

The last active owner who sees every department can be neither limited nor lose the owner role (`owner.last`): the
company keeps someone who manages accounts. A limited account never holds `users.manage`, so it limits nobody else.
Every change is audited (`auth.departments_changed`, with who).

## How it is protected

The pages' API is Django ([decisions/015](decisions/015-django.md)): its middleware, session store and sign-in keep
each rule below, including the ones Django has no setting for, and `tests/test_django_security.py` holds them.

- **Passwords:** Argon2id (RFC 9106: 64 MiB, 3 passes, 4 lanes) with a random salt, stored as a PHC string; never
  stored, logged or shown in clear. At least 10 characters, not one of the most common, not the user name. A sign-in
  with a hash made under older settings stores a new one.
- **Wrong passwords:** after 5 in a row the account waits 15 minutes; more than 10 attempts a minute from one address
  are refused. "Wrong user name or password" is the same answer for a wrong password and a name with no account, and
  takes the same time.
- **Sessions:** a random 256-bit token in a cookie that page scripts cannot read (`HttpOnly`) and that other sites'
  requests do not carry (`SameSite=Strict`); behind HTTPS also `Secure` and `__Host-`. The database keeps only the
  token's SHA-256. A session ends after 7 days, after 12 hours without use, at sign-out, at a password change (the
  person's other sessions) and when the account is disabled.
- **Requests from other sites:** every change also carries the session's CSRF value in a header, its `Origin` must be
  this site, and JSON is accepted only as `application/json`.
- **Audit:** sign-ins, failed sign-ins, sign-outs, new accounts, role, status and password changes go to the `audit`
  table (agent `web`, kinds `auth.*`) with who did it and from where — never a password.
- **Where the pages listen:** only on this computer (127.0.0.1). From outside they are reached either through an SSH
  tunnel (a localhost `Host`) or through Caddy over HTTPS at the company's domain (above). Sign-ins record the address
  Caddy saw, the last `X-Forwarded-For` entry, and not what a client claims.
- **Slow clients:** a connection that stalls for 2 minutes is closed (the server's socket timeout, as for the APIs).
  At the public address Caddy also waits at most 10 s for a request's headers, closes connections idle for 2 minutes,
  and reads a small request (every JSON request) whole before passing it on, so a client that sends slowly holds one
  of Caddy's cheap connections, not one of the server's threads. Nothing limits the time of a whole request or
  response: that would also cut the monitor's live events and answers that take minutes.
- **Big requests:** Caddy refuses a body over 21 MiB at the public address (the largest upload there, a document or a
  spreadsheet, is 20 MB) before it reaches the server; the server caps every body too, and each address takes only
  its own size (a change as JSON: 16 KB; the setup page's company zip: 64 MB, on the server only).
- **Requests on one connection:** a browser or Caddy sends the next request on the same connection. When the server
  answers without reading a request's body (a refusal), it closes the connection, so those bytes are never read as
  the next request — someone else's, behind Caddy.
- **Threads:** the pages are served by a fixed pool of 32 threads (cheroot, `agentco/config/wsgi.py`). A live page
  (the monitor's events, the test board, a setup step) holds one while it is open, so at most 24 are open at once (the
  next is refused with a sentence, the other pages keep answering); stopping the server ends them.

## People who talk to the agents

They are not web accounts. They are the company's `people:` (`participants` in the database), known by their Telegram
account, and what they may ask is their `can_ask` — the same on every bot and app. When the agents get a web chat, its
users will sign in through Telegram into the same session table (realm `member`): one sign-in mechanism, two kinds of
people, and a member session never carries staff permissions.

## Forgot a password, or the owner left

From the server's terminal (being able to open it is the root of trust):

```bash
./bin/agentco users passwd bekzod --temporary          # a one-time password to sign in and replace
./bin/agentco users add new-owner --role owner          # another owner
```
