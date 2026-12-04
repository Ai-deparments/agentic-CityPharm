# The usual mistakes, and the right move

For the teams and for their Claude. Before finishing any task, check the work against this list. When a person asks
for one of these, say which line it is and do the right move instead. Most of them are also caught by a machine
(the last column): the Claude Code hook (`.claude/settings.json`), the commit hook (`make install` sets it up),
`make pr-check`, the tests, or `agentco plan`.

## Where things go

| The mistake | The right move | Caught by |
|---|---|---|
| Changing `agentco/` (the core) for a client | Find its layer ([recipes.md](recipes.md)). If the core really must change: an issue for the platform team (what the client needs, why a package, a connector or the marketplace cannot do it) | hook, commit hook, pr-check |
| Changing `frontend/` (our web pages) for one client | Every client would get it. A client's own UI is an app on the HTTP API, in their repo ([recipes.md](recipes.md#a-clients-own-ui)) | hook, commit hook, pr-check |
| Changing `.github/`, `scripts/`, `bin/`, `install.sh`, `Makefile`, `pyproject.toml`, `CLAUDE.md` | They are the platform team's: an issue | hook, commit hook, pr-check |
| A connector for a product (a POS, a CRM, accounting) put in `client-<id>/packages/` because only this client uses it now | Ask: could another company buy this system? Yes → `marketplace/connectors/`, by pull request | review |
| A system built only for this company put in the marketplace | Its connector goes in a package in `client-<id>/packages/` | review |
| Copying platform code into a client's repo, or a client's code into the platform | The client repo holds only `company.yaml`, `packages/`. Generic code moves to the marketplace without the client's parts | review |
| Editing the platform from a Claude opened in `client-<id>` | Open Claude in the `Agentic` folder for marketplace work | the client folder's own hook |
| A new kind of data squeezed into an existing contract's answer | A new capability contract first (`marketplace/capabilities/`), then the connector | tests (contracts) |
| An agent that asks a vendor (`billz:…`) | Agents ask capabilities (`pos:sales_summary`); the company picks the system | catalog check, tests |

## Data, keys and privacy

| The mistake | The right move | Caught by |
|---|---|---|
| A key, token or password in a file in git (`company.yaml`, code, a doc, a test) | Keys live only in the server's `.env` (`envfile.write_env`, the setup, the Connections page). In code: the variable's name only | pr-check |
| Committing a `.env` file | Never; it is ignored on purpose | `.gitignore`, pr-check |
| `company.yaml` in a client's repository (one made before 2026-10-30 still tracks it) | It is the company's: `git rm --cached company.yaml`, then copy `.gitignore` and `.githooks/pre-commit` again from the platform's `agentco/client_folder/` (`gitignore`, `commit_guard.py`). The draft goes to the server in the installer's zip | the client folder's `.gitignore` and commit hook |
| The company's people, groups, roles, branches, documents or spreadsheets in git (`client-<id>` included) | Never: they stay on its server (`company.private.yaml`, `knowledge/`, `sheets/`), set on the web pages ([clients-and-privacy.md](clients-and-privacy.md)) | the client folder's `.gitignore` and commit hook |
| A real client's name, phone, numbers or documents in `Agentic` (a test, an example, a doc) | Only made-up names (`Kitob Uyi`, `Shifo`). The client's real data lives in `client-<id>` and on their server | tests (`clients/`), pr-check |
| A real company folder under `clients/` | Only `clients/_template` and fictional `clients/examples/*`; a real one is its own repository | tests, pr-check |
| Showing an agent people's personal data on purpose (passport, salary, address, health) | Never: masking and `explore.redact` remove it; never add a field that bypasses them ([data-and-security.md](data-and-security.md)) | review |
| Demo data shown as real | A connector without its real calls answers `"demo": true`; never in real mode | tests (contracts) |

## Safety

| The mistake | The right move | Caught by |
|---|---|---|
| Making an agent safe by writing it into its prompt ("always ask before paying") | Approvals, budgets, the freeze and permissions are in the platform's code already; use them | review |
| A connector tool that changes the outside world without `write: true`, `preview: true` and a `dry_run` | Every write tool has them; the engine then asks a person before it runs ([integrations.md](integrations.md)) | tests, review |
| A connector that scrapes a site, logs in as a person, or uses an unofficial API | Official APIs only | review |
| Weakening a test to make a change pass | Fix the change. A failing test is usually a rule doing its job | review |
| Setting `AGENTCO_PLATFORM=1` yourself | Only the platform team's own machines have it | — |

## Working

| The mistake | The right move | Caught by |
|---|---|---|
| Committing on your fork's `main` | Branches only; `main` only takes the platform's updates (`git pull upstream main`) | — |
| Starting work on an old platform | `git checkout main && git pull upstream main && git push origin main` first | — |
| Installing a client's server from a fork | A server clones only `Agentic`'s `main` | — |
| A person's GitHub login or token on a client's server | A read-only deploy key for that server alone ([install-for-a-client.md](install-for-a-client.md) B2) | — |
| Changing files in the platform folder on a server | Never: `git pull` refuses, the next update loses them; the company's folder is the place for its things | `git pull` |
| A pull request without `make pr-check` | `make pr-check` (the checks above, then every test) | the platform team's review |
| Marketplace edited, catalog not refreshed | `make web-catalog docs`, commit what it changes | pr-check |
| An English text without its Uzbek (`{en: …}` without `uz:`) | Every text a person sees has `en` and `uz` (bots also `ru`) | pr-check (marketplace YAML) |
| A change with no doc | The page for what you changed ([README.md](README.md) says which) says what it does now | pr-check (a warning) |
| `datetime.now()` or `date.today()` for the company's day | The company's clock: `agentco/runtime/clock.py` | review |
| Running `scripts/bootstrap/build_catalog.py --force` | Never casually: it overwrites hand edits in `marketplace/` | — |
