# Documentation map

Read this first, person or AI: it says which page answers which question. The rules are in
[CLAUDE.md](../CLAUDE.md), step-by-step work in [recipes.md](recipes.md), the usual mistakes and their right moves in
[mistakes.md](mistakes.md). When a page and the code disagree, the code is right: say so, and fix the page.

## Start here

| You are | Read, in this order |
|---|---|
| A team that sells and installs (or its Claude) | [teams.md](teams.md) ([o'zbekcha](uz/README-docs.md)) → [recipes.md](recipes.md) → [mistakes.md](mistakes.md) → the page for your task, below |
| The platform team | [CLAUDE.md](../CLAUDE.md) → [architecture.md](architecture.md) → [developers.md](developers.md) → [decisions/](decisions/) |
| Installing on a client's server | [install-for-a-client.md](install-for-a-client.md) ([in Uzbek](uz/install-for-a-client.md)) → [setup.md](setup.md) → [backups.md](backups.md) |
| Their data on their server, our code on ours | [two-servers.md](two-servers.md), [decisions/016](decisions/016-two-server-installs.md) |

## Where to change what

| Folder | What it is | Who changes it | Read |
|---|---|---|---|
| `agentco/` | the core: engine, permissions, approvals, budgets, fronts, database, web pages' server | the platform team only | [architecture.md](architecture.md), [developers.md](developers.md) |
| `frontend/` | the web pages (React), the same for every client | the platform team only | [web-access.md](web-access.md) |
| `marketplace/departments/` | departments and agents (YAML) | teams, by pull request | [extending.md](extending.md), [departments.md](departments.md), [marketplace.md](marketplace.md) |
| `marketplace/capabilities/` | the contracts: questions and answer shapes per kind of data | teams, by pull request | [integrations.md](integrations.md) |
| `marketplace/connectors/` | one folder per product system (BILLZ, iiko, amoCRM…) | teams, by pull request | [integrations.md](integrations.md), [extending.md](extending.md) |
| `marketplace/packages/` | features any client can switch on | teams, by pull request | [framework.md](framework.md), [extending.md](extending.md) |
| `marketplace/packs/` | industry templates (fast-food, retail-clothing, solar, general) | teams, by pull request | [extending.md](extending.md) |
| `client-<id>/` (its own repository) | what the teams build for one client: `company.yaml`, `packages/` (never the company's own data) | that client's team | [teams.md](teams.md), [recipes.md](recipes.md), [framework.md](framework.md) → Private business logic |
| `clients/` | only `_template` and made-up examples | the platform team | [clients-and-privacy.md](clients-and-privacy.md) |
| `tests/` | the tests | add yours for what you add | [developers.md](developers.md) |
| `web/` | our office's catalog, generated | `make web-catalog` | [marketplace.md](marketplace.md) |
| `.github/`, `scripts/`, `bin/`, `install.sh`, `Makefile` | build, install, checks | the platform team only | [developers.md](developers.md) |

## Questions and their page

**The platform**
- What is it, and how is it put together? [framework.md](framework.md), [architecture.md](architecture.md)
- Why was something decided this way? [decisions/](decisions/)
- What comes next? [roadmap.md](roadmap.md); designs in [superpowers/specs/](superpowers/specs/)
- Where did each part come from? [provenance.md](provenance.md) (generated)

**People and access**
- Who may ask whom; roles; approvals; the freeze: [permissions.md](permissions.md)
- Bots, Telegram groups, the HTTP API for a client's apps, MCP: [fronts.md](fronts.md)
- Web accounts, sign-in, the web roles (owner, admin, installer…): [web-access.md](web-access.md)
- The staff list, branches, working hours: [staff.md](staff.md)
- Attendance by check-in: [attendance.md](attendance.md)
- Voice messages and spoken answers: [voice.md](voice.md)

**Agents and departments**
- Departments and agents, switching them on and off: [departments.md](departments.md)
- Adding an agent, a department, a connector, a package, a template: [extending.md](extending.md), [recipes.md](recipes.md)
- The marketplace's file formats: [marketplace.md](marketplace.md)
- Marketing (ads, images, spending limits, the Marketing pages): [marketing.md](marketing.md)
- The company's YouTube channel (uploads, Shorts, playlists, public or private; connecting it): [youtube.md](youtube.md)
- Videos and films of a real person in their own cloned voice (Ammor; the Higgsfield and ElevenLabs cards; screenplays, captions, pronunciation): [talking-video.md](talking-video.md)
- The owner's own LinkedIn profile (posts, polls, comments; what LinkedIn gives, connecting it, the 60-day token): [linkedin.md](linkedin.md)
- Customers' Telegram, Instagram and amoCRM conversations with the seller, staff answering them (Marketing → Messages): [seller-desk.md](seller-desk.md); the seller's guide: [seller-guide.md](seller-guide.md)
- Open Executive: [openexecutive.md](openexecutive.md)

**Data**
- Connecting a company's systems; contracts; explore; the business page's numbers: [integrations.md](integrations.md)
- Keys, spreadsheets and documents on the web pages: [data.md](data.md)
- What is kept of conversations: [conversations.md](conversations.md)
- Personal data, masking, what the model never sees, security: [data-and-security.md](data-and-security.md)
- Clients never share anything: [clients-and-privacy.md](clients-and-privacy.md)
- The database, its schema and upgrades: [database.md](database.md)
- Backups and restoring: [backups.md](backups.md)

**The owner**
- The owner's business page: [business-home.md](business-home.md)
- How every web page looks and moves (tokens, faces, motion, charts): [design.md](design.md)

**Installing and running**
- Installing for a client: [install-for-a-client.md](install-for-a-client.md); setup, start, status, updating:
  [setup.md](setup.md); other ways to prepare a company: [install-a-company.md](install-a-company.md)
- Licenses and quotes (licenses are switched off): [licenses.md](licenses.md)
- Load testing: [load-testing.md](load-testing.md)

## Keeping this map true

A new page gets a line here in the same pull request. A change that makes a page wrong fixes the page in the same
pull request (`make pr-check` warns when the marketplace changed and no page did).
