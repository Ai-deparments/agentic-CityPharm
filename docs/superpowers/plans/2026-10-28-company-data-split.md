# The company's data never leaves its server: plan

Status: approved by the owner, 2026-10-28 ("yes go with it").

## Why

A client's folder will be a GitHub repository (`client-<id>`) that several department teams work in. What the teams
build may go there; the company's own data never: "those things never must see face of the github at all".

| In git (`client-<id>`): the teams' work | Never in git: only on the company's server, in its backup |
|---|---|
| `company.yaml`: company, departments, agents' settings, connectors (no keys), packages' settings, fronts, voice, privacy, approvals | `company.private.yaml`: `people:`, `groups:`, `roles:`, `branches:` (everything the web pages edit) |
| `packages/`, `CLAUDE.md`, `README.md`, `tests/` | `knowledge/` (documents), `sheets/` (spreadsheets), `quotes/`, `.env`, the database |

## Steps (TDD: each one a failing test first)

1. **One place that knows the split** (`agentco/companyfile.py`): `PRIVATE = ("people", "groups", "roles",
   "branches")`, `private_path(company_yaml)` → `company.private.yaml` beside it, `read(path) → (header, data)`
   merged (the private file's sections win; a section still in `company.yaml` is read until it is moved),
   `write(path, header, data)`: the private sections to the private file, the rest to `company.yaml`, each whole or
   not at all; the private file is written only when it exists or has something to hold (a team's laptop never gets
   an empty one). `mtime(path)`: the newer of the two.
2. **Every reader and writer goes through it.** `switch.read_company/write_company` delegate to it (people.py,
   groups.py, roles.py, branches.py, fronts.py, public.py, pages' data.py keep their code); `resolver.load_company`
   merges; `runtime/api.py _reload` watches `companyfile.mtime`; `service.py`'s direct reads (lines 158, 199) checked.
   The first write of an existing company moves its sections into the private file.
3. **Backups**: `backup.FOLDER_ITEMS` gets `company.private.yaml` and `sheets`; `check` and `restore` cover them.
4. **A new client folder refuses company data in git** (`onboard.write_client_repo`):
   - `.gitignore`: `company.private.yaml`, `knowledge/*` (but `knowledge/README.md`), `sheets/`, `quotes/`, as now
     `.env`, `build/`, `data/`, `logs/`, `backups/`, `run/`.
   - `.githooks/pre-commit` + `git config core.hooksPath .githooks`: refuses those paths, and a `company.yaml` that
     holds a private section, even when forced in. Its README and CLAUDE.md say a fresh clone runs
     `git config core.hooksPath .githooks` once; `agentco plan` warns when a client folder's git lacks it.
   - `.claude/settings.json` + `.claude/guard.py`: a Claude opened in the client folder may not edit an Agentic
     checkout (any folder with `agentco/__init__.py` and `marketplace/`).
   - The owner's entry from `agentco new` goes into `company.private.yaml` from the start.
5. **Deploying is `git pull`**: on our server the company folder is a clone of `client-<id>` (its own read-only
   deploy key), the private file, documents, spreadsheets and `.env` beside it, untouched by a pull. The setup page
   still takes a company zip (a client's own computer).
6. **Docs**: teams.md, recipes.md, mistakes.md, install-for-a-client.md (EN + UZ: B steps for the company folder),
   clients-and-privacy.md, permissions.md, fronts.md, staff.md, data.md, CLAUDE.md ("company.yaml `people:`" →
   "company.private.yaml"), both PDFs for the teams.

## Also in this branch (found on the way)

- `scripts/guard.py pr` read the regenerated catalog after its temporary folder was gone: compare inside it.
- `CLAUDE.md`: points to docs/README.md, recipes.md, mistakes.md; about 720 tests, not 390.

## Not in it

- Moving existing client folders: none is in a repository yet.
- `agentco deploy` with page edits committed back: not needed once the pages and git never share a file.
