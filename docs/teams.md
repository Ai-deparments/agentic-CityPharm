# Working with Agent Company — for the teams that sell and install it

You talk to the businesses, you know what they need, and you build with Claude. This page is how to do that without
breaking anything for the other clients. Give it to your Claude too: it reads `CLAUDE.md` by itself, and `CLAUDE.md`
points here. Then: [recipes.md](recipes.md) (each kind of work, step by step), [mistakes.md](mistakes.md) (the usual
mistakes and the right move), and [README.md](README.md) (which page answers which question).

## What it is, in one minute

One platform that installs AI departments (sales, stock, HR, finance, marketing… 19 departments, 100 agent roles) into
any business, talking to its people in Telegram and to its systems (BILLZ, MoySklad, iiko, amoCRM, 1C… 24 connectors
ready, more in demo). Each client runs on its own server with its own database. It is built once and configured per
client: a new client is a file and their keys, never a copy of the code.

It has three layers. Each one only adds to the one below it.

| Layer | Folder | What is in it | Who changes it |
|---|---|---|---|
| **Core** | `agentco/` | the agent loop, permissions, approvals, budgets, Telegram, the database, the web pages | **only the platform team** |
| **Marketplace** | `marketplace/` | departments and agents (YAML), connectors to systems, capability contracts, packages (features), industry templates | you, through a pull request |
| **Your client** | `client-<id>` (its own private repository) | `packages/` and `prompts/` (code only they need). `company.yaml` (what is on: departments, agents' settings, systems) is theirs: a draft on your machine until the install, then only on their server; never in git, like their people, documents, spreadsheets and keys | you |

## The rules (they protect every client, yours included)

1. **Never change the core (`agentco/`).** If something seems to need it, stop: write an issue for the platform team
   (what the client needs, why the marketplace or a package cannot do it). Your Claude is told the same.
2. **Never put a client's data, names or keys in this repository.** Their `company.yaml`, documents and `.env` live
   only in their own `client-<id>` repository and on their server. A test fails if a real company folder appears here.
3. **Every change goes through a branch and a pull request.** `main` is what installers get. `make test` must pass.
4. **Build it once.** Look in the marketplace first (`docs/marketplace.md`, the catalog): BILLZ may already be there.
5. **Rules go in code, not in prompts.** "The agent must ask before paying" is the platform's job (approvals,
   budgets, freeze), already done. Never try to make an agent safe by writing it into its instructions.

## Start here (GitHub)

The platform is one private repository, **`Ai-deparments/Agentic`**. You can read it, open issues and send pull
requests; only the platform team merges. Each client gets its own private repository, `client-<id>`, which your team
owns. You need `git`, the GitHub CLI (`brew install gh`, then `gh auth login`) and PostgreSQL.

**Once**

1. Send your GitHub username to the platform team. They add you to the team `sales-dev`.
2. Make your own copy of the platform (a fork, private, linked to ours) and check that it works:
   ```bash
   brew install postgresql@17 && brew services start postgresql@17
   gh repo fork Ai-deparments/Agentic --clone && cd Agentic
   ./install.sh --no-setup && make install   # make install also sets up the commit guard
   make test                      # about 8 minutes; it must pass
   ```
3. Before every new task, take the platform's latest (a fork never updates itself; GitHub's **Sync fork** button does
   the same): `git checkout main && git pull upstream main && git push origin main`. Never commit on your fork's
   `main`, only on branches, so this is always clean; to bring the news into an open branch:
   `git checkout <branch> && git merge main`. Your `client-<id>` repositories are separate: an update never touches
   them. A client's server is never updated by itself, and only ever from `Agentic`'s `main`, never from a fork.

**Each new client**

1. From the `Agentic` folder: `./bin/agentco new ../client-<id>` (7 questions). It writes the client's folder next to
   `Agentic`: `company.yaml` (the draft: never committed), `packages/`, a `CLAUDE.md` that tells your Claude the
   rules, and the guards that keep the company's data out of git and your Claude out of the platform. A teammate who clones it later runs
   `git config core.hooksPath .githooks` once in it (`agentco plan` reminds them).
2. Give it its private repository. Only the code you build goes there: the company's own data (its settings in
   `company.yaml`, people, groups, roles, branches in `company.private.yaml`, documents, spreadsheets, keys) stays on
   its server, and the folder's
   `.gitignore` and commit hook refuse it ([clients-and-privacy.md](clients-and-privacy.md)):
   ```bash
   cd ../client-<id> && git add -A && git commit -m "client-<id>: first plan"
   gh repo create Ai-deparments/client-<id> --private --source . --push
   ```
   On GitHub, in that repository's Settings → Collaborators and teams: your teammates (Write) and `platform` (Read).
3. `cd ../Agentic && ./bin/agentco plan ../client-<id>/company.yaml`, and fix every error it shows.

The code for that client is committed and pushed in `client-<id>`, as often as you like. Its `company.yaml` goes
to the server once, in the installer's zip (install-for-a-client.md A6); after the install it is changed only there
(`agentco add/remove`, the web pages), each version kept (`agentco data history`).

**Something for the marketplace** (a connector for a product, an agent or department, a package every client would
want)

```bash
git checkout main && git pull upstream main
git checkout -b connector-<system>        # one branch per thing
# build it with your Claude, then:
make test && make web-catalog docs
git push -u origin connector-<system>
gh pr create --repo Ai-deparments/Agentic --base main
```

The platform team reviews and merges it. Every client gets it with the next update.

**The core seems to need a change**: open an issue in `Agentic` (Issues → New issue): what the client needs, and why
a package, a connector or the marketplace cannot do it. Do not build it.

**Which folder to open Claude in**: `client-<id>` for that client's work, `Agentic` for marketplace work. Each
folder's `CLAUDE.md` tells it what it may change there.

## Install a new business

The full checklist is [install-for-a-client.md](install-for-a-client.md) (also in Uzbek: [uz/install-for-a-client.md](uz/install-for-a-client.md)). In short:

1. **With the client**: which departments, who uses the bot and whom each may ask, branches (with their map
   positions for check-in), which systems they use and who gives the keys.
2. **Their `company.yaml`**: `./bin/agentco new ../client-<id>` and its private repository (Start here, above).
   Then `./bin/agentco plan ../client-<id>/company.yaml` shows what will be installed and any mistake.
3. **To the platform team**: the plan. They price it (`agentco quote`) and add your server's deploy key, so the server can clone the platform
   ([install-for-a-client.md](install-for-a-client.md) B2; licenses are switched off, so there is no license file).
4. **On the client's server**: unpack, `./install.sh`, then `./bin/agentco setup --web` (the setup page: keys,
   Telegram, the database, auto-start). Then `./bin/agentco doctor`.
5. **Hand over**: the owner's web account, the bot users and their access, the business page.

## The client wants something we do not have yet

Find which kind it is. Ask your Claude if unsure ("which layer does this belong to?").

| They need | What you build | Where | Guide |
|---|---|---|---|
| **Their system connected** (a product: a POS, CRM, accounting…) | a connector | `marketplace/connectors/` (pull request), even if only they use it now: the next client with that system gets it free | [integrations.md](integrations.md) |
| a system only they have (their own in-house API) | a connector inside their package | `client-<id>/packages/` | [framework.md](framework.md) |
| a kind of data no contract covers (clinic appointments, vehicles…) | a capability contract first, then the connector | `marketplace/capabilities/` | [integrations.md](integrations.md) |
| **An agent role or department** we lack | YAML files (name, persona, prompt, tools) | `marketplace/departments/` | [extending.md](extending.md) |
| **A feature only this client needs** (their own report, a bot command, a daily job) | a package | `client-<id>/packages/` | [framework.md](framework.md), `./bin/agentco make package` |
| a feature every client would want | a package | `marketplace/packages/` (pull request) | [framework.md](framework.md) |
| their own words, rules, price lists | documents (uploaded on the server's Knowledge page, never in git) and `prompt_extra` | the Knowledge page, their `company.yaml` | [data.md](data.md) |
| it looks like the core must change | **an issue**, not code | the platform team | — |

For a system, ask one question: **could another company buy it?** Yes (even a little-known CRM only this client uses
today) → a connector in `marketplace/connectors/`, by pull request. No (built only for this company) → a connector in
a package in `client-<id>/packages/`.

A connector in a few steps: `./bin/agentco make connector <system> --capability pos,stock --base-url … --auth bearer`
writes it with demo answers already working; fill in the real API calls from the vendor's docs; `make test`; with the
client's key, `./bin/agentco check <system> --real` asks every question once and checks the answers. Never write a
connector that changes data without `preview` and approval: the guide shows how.

## Working with Claude

Start every task like this:

> Read CLAUDE.md and docs/teams.md. Client "<short id>" needs <what, in their words>. Tell me which layer it belongs
> to and plan it before writing code. Do not change agentco/. Run make test before you finish.

Then explain how it must work, as you would to a colleague: who uses it, what they see, what must never happen.
Claude knows the architecture from the repository; you know the business. If Claude says the core must change, that
is your cue to write an issue, not to insist.

## Before a pull request

`make pr-check` checks what your branch changes (platform files, keys, `.env` files, real company folders, the
catalog, English without Uzbek, a change with no doc), then runs every test. It must pass. It covers most of:

- `make test` passes (about 700 tests, 8 minutes, no API key needed).
- After a change in `marketplace/`: `make web-catalog docs`.
- No key, password, phone, client name or client number anywhere in the change.
- Every text a person sees in English and Uzbek.
- The docs page for what you changed says what it does now.

A pull request that touches `agentco/` is reviewed by the platform team. One that only adds to the marketplace is
reviewed faster: the tests check the contracts, the demo answers and the safety rules by themselves.
