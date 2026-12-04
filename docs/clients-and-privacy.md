# Clients never share anything

Every company we install must be unable to see anything about any other company: not their configuration, not their training material, not their data, and not in git history either.

## Three places, three owners

| Place | Contains | Goes where |
|---|---|---|
| **Platform repository** `Ai-deparments/Agentic` (ours, private) | generic code, the marketplace, `clients/_template`, fictional `clients/examples/*` | our servers clone its `main`, read-only, each with its own deploy key; a client's own computer gets only the zip `make template` builds (no history, no internal notes) |
| **Client repository** `client-<id>` (one per company, private) | the code the teams build for that company: `packages/`, `prompts/`; never the company's own data (below), its `company.yaml` included (departments, agents' settings, systems, packages' settings: the draft goes to the server in the installer's zip, then lives only there) | only that company's server, a read-only clone |
| **Client server** (one per company) | the platform (a clone of `main`) + that company's folder (a clone of `client-<id>`, plus its own data: `company.private.yaml`, `knowledge/`, `sheets/`, `.env`) + its own PostgreSQL database | stays there; backed up per company |

## The company's own data never goes into git

The owner's decision (2026-10-28): what the teams build may go to GitHub, the company's own data never. It lives
only in the company's folder on its server, and in that server's nightly backup:

| The company's own data | Where, on the server | Edited by |
|---|---|---|
| its people (who may ask whom), Telegram groups, roles and branches | `company.private.yaml`, beside `company.yaml` (mode 600) | the web pages (Bot users, Groups, Roles, Staff), the bot, `agentco people/groups/…` |
| its documents | `knowledge/` | the Knowledge page |
| its spreadsheets | `sheets/` | the Spreadsheets page |
| its keys | `.env` | the setup, the Connections page |
| its conversations, staff list, attendance | its PostgreSQL database | the runtime, the pages |

Everything reads `company.yaml` and `company.private.yaml` as one company (`agentco/companyfile.py`); every write of
people, groups, roles or branches goes to the private file. Neither is in git, so a deploy (`git pull` of
`client-<id>`, the code) never touches them. A company from before reads its old sections until the next change moves them.

A client folder refuses that data in git: `agentco new` writes its `.gitignore` and a commit hook
(`.githooks/pre-commit`) that refuses `company.yaml`, `company.private.yaml`, `knowledge/` (but its README),
`sheets/`, `quotes/` and `.env`, even a file forced in past `.gitignore`. A
fresh clone switches the hook on once (`git config core.hooksPath .githooks`; `agentco plan` reminds it).

A real company folder inside the platform repository is a bug. `.gitignore` ignores everything under `clients/` except the template and the examples, and a test fails if a real company folder appears.

## What reaches a client server

- The **platform**, on our own servers: a clone of `Ai-deparments/Agentic`'s `main` (install-for-a-client.md, B2–B3), through a
  read-only deploy key that belongs to that server alone (never a person's login or token), installed natively by
  `install.sh` and updated with `git pull`. So everything committed to the platform repository, its history too, is on
  each of our servers: that is one more reason no client's data, names or keys are ever committed to it. Nobody
  changes files there; the company's folder lives outside it. On a client's own computer, never a clone: the zip from
  `make template`, a `git archive` of committed files without history or our internal notes, checked by
  `scripts/check_template.py`, updated by the next zip. (A container image,
  `services/`, exists but is not the supported way.)
- The company's own **bundle** from `agentco build`: `org.json` holds only that company's installed agents, without our internal provenance (which repository a role comes from, coverage status).
- The company's own `.env` (secrets) and its own PostgreSQL database.

## Where "training" lives

| Kind | Where |
|---|---|
| Role knowledge that is the same for everyone (how a procurement head works) | platform marketplace (agent prompts, shared skills) |
| This company's facts, rules, SOPs, price lists, training sessions | their client repository `knowledge/` and `prompt_extra` in their `company.yaml` |
| What agents learn while working (memory, decisions, conversations) | their server's database only; never in any git repository |

A lesson learned at one client becomes platform knowledge only after it is rewritten in general terms, with every name, number and customer detail removed, and reviewed.

## Day to day

```bash
# a new company
mkdir client-acme && cp agent-company/clients/_template/company.yaml client-acme/ && cd client-acme && git init
agentco plan company.yaml
agentco build company.yaml build          # build/ is git-ignored in the client repository
```

## Internal tools stay internal

The web app in `web/` contains the audit of our projects (Projects page) and pilot plans. Use it inside the team. For a client demo, show the Install page with a fictional example.
