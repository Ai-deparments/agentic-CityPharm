# HR app

A company's HR department as one self-contained application (a template for any company: the company itself is
set in its install file, `deploy/kompaniyalar/<id>.yaml`): the HR cabinet (web), the HR bots in Telegram
and five HR agents.

- **Web cabinet** (`frontend/`, React): employees, attendance and shifts, time off, payroll (rules, KPI, fines,
  advances, closed months, archive), hiring (vacancies, candidates, interview bot, reserve, outreach), documents and
  checklists, materials and lessons with tests, messages and news, settings — Uzbek (Latin) and Russian.
- **Server** (`hrapp/`, Django + PostgreSQL): the HR module (`hrapp/apps/hr`), web accounts and roles
  (`hrapp/apps/accounts`), the agents' runtime (`hrapp/runtime`: Telegram fronts, tools, approvals, schedules).
- **Agents** (`marketplace/departments/hr`): HR head (HBB), recruiter, onboarding, payroll, analyst. They run through
  Claude Code (`claude -p`, the company's subscription), isolated: no MCP servers, no settings but our own, only the
  tools the code gives them, a clean environment. Scores, money and permissions are counted in code; hiring and
  rejecting are a person's button; closed months never change; personal data never goes to the model.
- **Telegram Mini App** (`tma/`): check-in / check-out for staff, HR's board.
- **hh.uz** (`hrapp/hh`, `marketplace/connectors/hh`): the employer's account through hh's official API, read only.

## Commands

```
hrapp migrate | web --port N | bots | scheduler | owner --login NAME | users … | ask "…" | check | seed-demo --yes-demo
hrapp hh login | status | logout
```

`COMPANY_DIR` is the company's folder (`company.yaml`, `.env` mode 600). Installing on the server: `deploy/README.md`.

## Developing

```
uv venv .venv -p 3.12 && uv pip install -p .venv/bin/python -e '.[runtime,dev,telegram]'
.venv/bin/python -m pytest tests            # needs a local PostgreSQL (HRAPP_TEST_DATABASE_URL)
cd frontend && npm ci && npm run build      # → hrapp/apps/pages/static/app/hr
cd tma && npm ci && npm run build           # → hrapp/apps/pages/static/app/tma
```

A local stand: a folder with `company.yaml` (from `deploy/company.yaml.example`), `.env` (`DATABASE_URL=…`) and an
empty file `DEMO-STEND` (demo data is refused in a folder without it, and next to real employees), then
`COMPANY_DIR=… hrapp migrate && hrapp owner --login NAME && hrapp seed-demo --yes-demo && hrapp web --port 8245`.
