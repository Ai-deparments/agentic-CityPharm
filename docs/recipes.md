# Recipes: each kind of work, step by step

For the teams and for their Claude. Each recipe says the steps, what you change, what you never change, and how you
check it. Commands run from the `Agentic` folder (your fork) unless the recipe says otherwise; `<id>` is the client's
short id, `<x>` the thing you make. Not sure which recipe? Ask your Claude: "which recipe in docs/recipes.md is
this?" The rules behind them: [teams.md](teams.md); the usual mistakes: [mistakes.md](mistakes.md).

Every recipe ends the same way: `make pr-check` before a pull request (the checks, then every test).

## Take the platform's latest

Before every task. A fork never updates itself.

1. `git checkout main && git pull upstream main && git push origin main` (or **Sync fork** on GitHub).
2. An open branch: `git checkout <branch> && git merge main`.

Never: commit on `main`. Check: `make test` still passes.

## A new client

1. `./bin/agentco new ../client-<id>`: 7 questions (name, template, language, description, branches, categories,
   owner). It writes `../client-<id>/` with `company.yaml`, `packages/`, `CLAUDE.md` and the guards that keep the
   company's own data out of git.
2. `cd ../client-<id> && git add -A && git commit -m "client-<id>: first plan"` (the code only: `company.yaml`
   is the company's and never committed), then
   `gh repo create Ai-deparments/client-<id> --private --source . --push`. On GitHub: Settings → Collaborators and
   teams: your teammates (Write), `platform` (Read).
3. Fill in `company.yaml` with what the client bought: departments, agents' settings, systems
   ([departments.md](departments.md)). Their people, whom each may ask, groups, roles and branches are set later on
   the server's web pages ([permissions.md](permissions.md), [staff.md](staff.md)): never in git.
4. `cd ../Agentic && ./bin/agentco plan ../client-<id>/company.yaml` until it shows no error.

Change: only `client-<id>/`. Never: a key in `company.yaml`, the client's folder inside `Agentic`, `company.yaml`,
people or documents in git (the draft goes to the server in the installer's zip; the rest is set on its web pages).
Check: `agentco plan`.

## Change how an agent behaves for one client

Their words, their rules, a different name, a stricter limit: all in their `company.yaml`, never in the agent's file.

```yaml
departments:
  savdo:
    agents:
      head:
        persona: Dilnoza                # the name it uses
        prompt_extra: "Prices are in UZS; never promise delivery the same day."
        authority: {spend_limit_uzs: 2000000}   # alone up to this; above it, a person approves
        schedules: [...]                # its own regular reports
        answers_from: company           # company | law | web
```

Long rules, price lists, SOPs: documents uploaded on the server's Knowledge page, never in git ([data.md](data.md)).
Never: edit `marketplace/departments/…` for one client (every client would change). Check: `agentco plan`.
(Copying an agent into the client project to change it freely is designed, not built yet.)

## Switch departments or agents on or off

Only our `installer` web account does this, on the Departments page, or in the terminal:
`./bin/agentco add <department|dept.agent> --company ../client-<id>/company.yaml` (`remove` to switch off).
The client's own accounts cannot ([departments.md](departments.md)). Check: `agentco plan`.

## Connect a product (a POS, CRM, accounting… even a little-known one)

Could another company buy this system? Yes → this recipe. No → the next one.

1. Is it there already? `ls marketplace/connectors/`, [integrations.md](integrations.md) → The systems, one by one.
2. `git checkout -b connector-<x>`
3. `./bin/agentco make connector <x> --capability crm --base-url https://api.<x>.com --auth bearer`: a skeleton
   with demo answers already working.
4. With your Claude, write the real calls from the vendor's official API docs into `tools.py`. Each tool answers its
   contract's shape (`marketplace/capabilities/<cap>.yaml`). Add `EXPLORE` (its read-only endpoints) and
   `env_help` (what the setup page asks for each key) in `connector.yaml`.
5. With the client's key on your machine: `./bin/agentco check <x> --real`. Every question is asked once.
6. `make web-catalog docs`, then a pull request to `Ai-deparments/Agentic`.

Change: `marketplace/connectors/<x>/`, and its line in [integrations.md](integrations.md).
Never: a write tool without `write: true`, `preview: true` and `dry_run`; scraping or logging in to a site; the key in
the code. Check: `agentco check <x> --real`, `make pr-check`.

## Connect a system only this client has (their own in-house API)

1. `./bin/agentco make package <id>-<x> --into ../client-<id>/packages`
2. Put the connector inside the package, like `marketplace/packages/spreadsheets/connectors/sheets/` (the package's
   settings reach it as `<ID>_CONFIG`, the company folder as `COMPANY_DIR`).
3. `./bin/agentco add <id>-<x> --company ../client-<id>/company.yaml`

Change: only `client-<id>/packages/`. Check: `agentco plan`, `agentco check <x> --real --company ../client-<id>/company.yaml`.

## A kind of data no contract covers (clinic appointments, vehicles…)

1. A contract first: `marketplace/capabilities/<cap>.yaml`: its questions, their arguments, the answer shapes, demo
   answers, `fresh_hours`. Copy a sibling.
2. Then a connector for it (the product recipe above).

Check: `tests/test_contracts.py` (in `make test`) checks the contract and every connector's answers against it.

## A new agent in an existing department

1. `./bin/agentco make agent <dept>.<x>` (or copy a sibling in `marketplace/departments/<dept>/agents/`).
2. Its prompt in `en` and `uz`, its persona, `reports_to` if its manager is not the head, only the tools it needs
   (capability questions, builtins).
3. `make web-catalog docs`, a pull request.

A client gets it with `departments: {<dept>: {agents: {<x>: on}}}` (if it is not on by default).
Never: tools for a capability no connector serves. Check: `make test` (the catalog check) ([extending.md](extending.md)).

## A new department

1. `./bin/agentco make department <x>`: `department.yaml`, `agents/head.yaml`, workers.
2. Suggest it in the industry templates where it fits (`marketplace/packs/*.yaml`).
3. `make web-catalog docs`, a pull request. ([extending.md](extending.md), [marketplace.md](marketplace.md))

## A feature only this client needs (their report, a bot command, a daily job, their own tables)

1. `./bin/agentco make package <id>-<x> --into ../client-<id>/packages`
2. `package.yaml` declares its tools, settings and `features:`; `provider.py` implements them with the hooks
   (tools, schedules, bot commands, tables, posts to approved groups): [framework.md](framework.md).
3. `./bin/agentco add <id>-<x> --company ../client-<id>/company.yaml`

Change: only `client-<id>/packages/`. When a second client needs it: move it to `marketplace/packages/` without the
first client's parts, by pull request. Check: `agentco plan`.

## A feature every client would want

The same as above with `./bin/agentco make package <x>` (into `marketplace/packages/`), a branch and a pull request.
Add it to the industry templates that should bring it (`packs/*.yaml` → `packages:`).

## A client's own UI

Our web pages (`frontend/`) are the same for every client: never change them for one. A client's own app, site or
dashboard lives in their repo and talks to the platform through an API front:

1. `./bin/agentco front add <app> --api --entry cx --reach cx,taminot --label "Website" --company ../client-<id>/company.yaml`
   (a key goes into that company's `.env`).
2. Whom the app may speak for: `--acts-for` on that command, or `acts_for` under the front in `company.yaml`. On the internet:
   `./bin/agentco front public` (HTTPS through Caddy).
3. The app uses the API: the agents, asking, conversations, approvals ([fronts.md](fronts.md)).

The API has no raw business numbers; a new endpoint is a core change (an issue).
(Pages and widgets of a client inside our web pages are designed, not built yet.)

## Install on the client's server

[install-for-a-client.md](install-for-a-client.md) ([in Uzbek](uz/install-for-a-client.md)). In short: the plan to
the platform team; on the server a deploy key (the platform team adds it, read-only), `git clone` of `Agentic` into
`~/agent-company`, `install.sh --yes --web`; on the setup page the company's zip, the keys, Telegram, start; then
`./bin/agentco doctor` and hand over the owner's web account, the bot users and the business page. On the client's own computer (not our server): no git at
all, the platform team's zip from `make template` instead of the clone. Never install from a fork, and never with a
person's GitHub login.

## Update a client's server

When the platform team says a new version is out, in `~/agent-company` on the server: `./bin/agentco backup`,
`git pull` (on a client's own computer: the new zip, `unzip -o` over the folder), `./install.sh --no-setup`,
`./bin/agentco restart` (the companies live elsewhere and are not touched).
Never change files in `~/agent-company` on a server. The database upgrades
itself on start ([setup.md](setup.md) → Updating the platform).

## The core seems to need a change

Do not build it. Open an issue in `Ai-deparments/Agentic` (Issues → New issue):

- What the client needs, in their words.
- Why a package, a connector, a contract or `company.yaml` cannot do it.
- What you tried.

The platform team answers with the hook, setting or page that makes it possible for every client.

## Before a pull request

1. `make pr-check`. It refuses platform files, keys, `.env` files, real company folders and an out-of-date catalog,
   warns about English without Uzbek and changes with no doc, then runs every test.
2. `git push -u origin <branch>`, then `gh pr create --repo Ai-deparments/Agentic --base main`.
3. In the description: what the client asked for, which recipe, how you checked it.
