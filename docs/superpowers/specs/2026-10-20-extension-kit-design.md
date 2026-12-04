# The extension kit: every client is extended in its own project

Status: design, approved in direction by the owner ("let's try it"), 2026-10-20.

## Why

The platform is sold to many different businesses, and there is no one template company. Our teams (sales and
install teams, not full developers, working with Claude Code) get each client's wishes and must deliver them fast:
a new agent in an existing department, a whole new department, the client's own system connected, a feature, a page
or widget, or a fix to an existing agent "that does not work as the client wants". The owner: "we don't want to
develop each detail per company … their sales team does it by themselves"; "it should be clever engineered under the
hood, some kind of Open/Closed principle"; "like Laravel: you install it as a dependency and get its updates";
"mini things should take hours to build and ship with Claude"; "when they ask their Claude agent, it should be quick
and easy to implement".

## The principle

**The platform is closed for modification and open for extension.** Nothing specific to one client is ever written
into the platform repository (`agentco/`, `marketplace/`). It is added or overridden **in the client's own project**
(`client-<id>`), the way a Laravel app adds packages and publishes vendor files without editing the framework. The
platform's updates reach every client; what a client changed is explicit, listed, and survives updates.

## Goals

1. Every kind of addition can be made in the client project, by a command that writes the skeleton in the right
   place, and a recipe their Claude follows:
   - a new agent in an existing department; a new department; an in-house connector; a feature (tools, schedules,
     bot commands, its own tables); a page; a widget.
2. Every kind of change to something that exists can be made in the client project, smallest first:
   - **adjust** (`company.yaml`, as today); **override** (`agentco publish …` copies the thing into the client project
     to change freely); **extend** (a new thing based on an existing one, with only the differences).
3. Their Claude can prove its work: `agentco test` runs the client project's own tests with the platform's helpers
   (scripted model, a temporary database, the company loaded), plus the plan's checks.
4. Overrides are visible and safe across updates: `agentco plan` lists every override, and when an update changes
   something a client overrode, the plan says so.
5. The platform is installed as a pinned dependency, upgraded with one command (phase 3), and documented as one
   readable site, Laravel-style (phase 4).

## Non-goals

- Forks of the platform repository per client or team.
- Letting a client project weaken a rule the platform enforces in code: permissions (`can_ask`), approvals, budgets,
  the freeze, the license gate, the answer check, personal-data removal, demo marking. An override changes what an
  agent or page *does*, never these.
- A visual page builder. UI is built by the teams in code (React), with Claude.

## Anti-goals (a failure even if it works)

- A client change that silently disappears on an update, or an update that silently breaks a client change.
- A team needing the platform team to add a field, a hook or a page for an ordinary request.
- Two places to do the same thing, so their Claude has to guess.
- Client code or data entering the platform repository.

## The client project (the "app")

```
client-<id>/
  company.yaml          what is on, people, branches, systems, settings (as today)
  knowledge/            their documents (as today)
  agents/               agents: overrides of platform agents, extensions, new agents in existing departments (YAML)
  departments/          whole new departments (YAML, the marketplace's format)
  packages/<name>/      code: tools, schedules, bot commands, tables, connectors, pages, widgets, tool wrappers
  tests/                tests of their own packages and agents (agentco test)
  CLAUDE.md             what their Claude must know: this is a client project; never edit the platform; a recipe per kind
  README.md, .gitignore (.env, logs/, build/ never in git)
```

`agentco new` writes this skeleton (today it writes only `company.yaml`). Existing client folders keep working; the
new folders are optional.

**What still goes to the marketplace (decided after review; my call, as `docs/teams.md` already says):** a connector
for a *product* (a POS, a CRM: the same API for every client) and an agent role or department that every client would
want go to `marketplace/` by pull request: build once. Only what is specific to one client stays in its project. The
recipes tell their Claude which is which; moving client work into the marketplace later is a pull request by hand
(no tool in phase 1).

**Getting a client-project change onto its running server (decided after review; my call).** The server's company
folder is a git clone of the client's repository. `agentco deploy` on the server: first commits what the web pages
changed there (people, groups, roles, branches, departments) as "server: page edits", then pulls with rebase, runs the
plan's checks, and restarts. On a conflict it stops, changes nothing, and says which file to resolve. So an owner's
edits on the pages are never lost by a deploy.

## Agents: adjust, override, extend, add

| Level | How | Where |
|---|---|---|
| Adjust | `prompt_extra`, persona, model, authority, copies, schedules, answers_from (as today) | `company.yaml` |
| Override | `agentco publish agent hr.head --client <dir>` copies the agent (prompt, tools, manager, tier…) into `agents/hr.head.yaml`, marked `overrides: hr.head` with a fingerprint of the base it was copied from; every field there wins | `agents/` |
| Extend | a new agent file with `extends: hr.head` and only the differences (`prompt_extra`, `tools: {add: […], remove: […]}`, …); it keeps the base's future improvements for everything it does not set | `agents/` |
| Add | `agentco make agent hr.my-agent --client <dir>`: a new agent in an existing department | `agents/` |
| New department | `agentco make department my-dept --client <dir>` | `departments/` |

**Override and extend are told apart by the id (decided after review; my call).** A file whose id is a platform
agent's id (`agents/hr.head.yaml`, with `overrides: hr.head`) changes that agent: same id, same place in the org tree,
same `company.yaml` keys. A file with a new id and `extends: hr.head` is a second agent next to it; the base keeps
running unless switched off. Layering when the plan is built: marketplace agent → client override → `company.yaml`
adjustments; an extension starts from the base, then its own differences, then its own `company.yaml` adjustments. The plan (`agentco plan`) lists each override and extension, and warns when the base's fingerprint changed
since it was published ("hr.head changed in 0.5.0 since you published it: review").

**A tool that answers wrong for this client** (a field their system fills differently): a client package wraps that
one tool (`@app.wraps("pos:sales_summary")`), gets the original answer and returns a corrected one. The contract
shape check and the answer check apply to the corrected answer as to any other.

## UI: settings, slots, pages

| Level | How |
|---|---|
| Settings | `company.yaml` `web:` logo and accent color |
| Widget in a slot | a package declares a widget for a named slot of a platform page: `business.blocks` (the owner's page), `department.panels` (a department's page, when it exists), `nav.links` (the menu) |
| Page | a package ships a page: its own small React/Vite project in the package, **built in the office** (Node never on a client's server, like the platform's own pages) into the package's `dist/`, served by the platform at its own address with the platform's sign-in, permission (named in package.yaml) and CSP `'self'` |
| Replace a page | a package page declares `replaces: home` (or another platform page) for that client only |

A page or widget reads data only through its package's own **page data functions** (`@app.page_data("name")`),
called by the platform for a signed-in person who holds the page's permission; they receive a restricted context
(the person, the package's own settings and tables, its tools and capabilities' read questions). This is a rule of the
API and the recipes, not a sandbox: package code already runs inside the platform, and pull-request review is the
trust boundary (decided after review; my call).

**Writes from a page (decided after review; my call).** A change to the package's own tables runs at once, audited,
with the session's CSRF header (like the Staff page). A change to the outside world (a tool marked `write`) never runs
on a click: it creates the same approval an agent's would, with the tool's preview, under the same rules (the freeze,
money never decided by the person who asked, the owner-only amount).

**Widgets on the owner's business page (decided after review; my call).** That page never calls an outside system
when it opens. A `business.blocks` widget shows only readings the runtime collected: its package declares pulse-style
blocks, collected in the background like the contracts' blocks. Package pages (not the business page) may call read
questions live through their page data functions.

**Permissions for package pages (decided after review; my call).** A package page names an existing permission, or
declares its own key `pkg.<package>.<page>` (EN + UZ text in package.yaml), added to the permission list when the
package is installed; the owner holds it (`*`), others get it like any permission. There is no `web:` per-role page
list: the menu shows a page to whoever holds its permission.

## Proving it: agentco test

`agentco test --client <dir>` runs `client-<id>/tests/` with helpers the platform provides (`agentco.testing`): the
company loaded from that folder, a scripted model (no API key), a temporary database, a fake Telegram, and contract
checks for any connector. It also runs `agentco plan`'s checks and fails on any error. Their Claude runs it before
every commit; the recipes say so.

## Phases (each its own plan, each usable on its own)

1. **Client project and agents:** the skeleton with its `CLAUDE.md` and recipes; `make … --client` for agent,
   department, package, connector; `publish` / override / extend of agents; tool wrappers; `agentco test`; overrides
   listed and checked by the plan.
2. **UI:** web settings, widgets in slots, package pages, page replacement, page data functions.
3. **The platform as a dependency:** the platform (with its marketplace) installable as a pinned version; the client
   project names its version; `agentco upgrade` (backup → the pinned version → database upgrade → restart); refusing
   a version the project was not tested with.
4. **The docs site:** one readable site from `docs/` (EN and UZ), Laravel-style: getting started, installation, the
   client project, each recipe (agent, department, connector, package, page, widget, override), configuration
   reference (`company.yaml`), permissions and approvals, deploying and upgrading. The recipes are the same text their
   Claude reads.

## Constraints (from CLAUDE.md, binding)

- Kernel changes only for what every package needs, with backward-compatible hooks; this design is such a change,
  made once by the platform team.
- EN + UZ for everything a person sees; CSP `'self'`, no CDN; Node only in the office; the company clock; models and
  migrations rules; permissions checked in code; the license gate covers what runs.

## Left to the builder

File formats in detail (field names beyond those named here), how layering is implemented in the catalog and
resolver, the fingerprint method, the widget module interface, page routes, the test helpers' exact API, and each
recipe's wording.
