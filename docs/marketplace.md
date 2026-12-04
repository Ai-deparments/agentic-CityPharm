# Marketplace format

Everything installable is YAML under `marketplace/`. The loader checks every reference (managers, tools, capabilities, pack defaults) and refuses a broken catalog. After editing, run `make test web-catalog docs`.

## Department — `departments/<id>/department.yaml`

```yaml
id: taminot                  # must match the folder name
number: 7                    # position in the org map
name: {en: Procurement, uz: Ta'minot Departamenti}
description: {en: ..., uz: ...}
color: "#2E9657"
category: department         # leadership | department | ai-service | platform
always_on: false             # only leadership is always on
default_enabled: false       # used when neither company.yaml nor the pack says anything
readiness: adapt             # core | ready | adapt | build | adopt
director: {persona: Sardor, title: "Ta'minot Direktori · SCM AI", order: 6}
sources: [retail-taminot/backend/app/agents]
```

## Agent — `departments/<id>/agents/<agent>.yaml`

```yaml
id: head                     # "head" is the department head; others report to it unless reports_to says otherwise
order: 0
name: {en: Procurement head, uz: Ta'minot departamenti rahbari}
persona: Sardor              # default persona; each company can rename
role: {en: ..., uz: ...}
reports_to: null             # local id of the manager, or "leadership.coo"
kind: agent                  # agent | job (code on a schedule, no model)
scope: company               # company | location (one copy per company.locations) | category (one per company.categories)
tier: T2                     # T0 code · T1 one call · T2 agent · T3 deep (for now every tier runs claude-sonnet-5-5)
model: null                  # override the tier default
default: true                # on when the department is on
prompt: {en: "You are {{persona}} … {{company.name}} … {{vocab.item}}", uz: ...}
tools: [builtin:delegate, builtin:request_approval, pos:stock_levels]
needs: []                    # extra capabilities that must be connected
authority: {level: propose, spend_limit_uzs: 0, approver: null}
schedules: [{cron: "daily@08:30", task: {en: ..., uz: ...}}]
usage: {tasks_per_day: 20, steps_per_task: 6, context_tokens: 20000, output_tokens: 600, cache_hit: 0.9, days_per_month: 26}
status: pilot                # live | deployed | pilot | partial | outside | none (coverage in our code)
sources: [retail-taminot/backend/app/agents]
```

Prompt variables: `{{persona}}`, `{{company.name}}`, `{{company.currency}}`, `{{company.timezone}}`, `{{copy}}`, `{{department}}`, `{{vocab.<key>}}` from the pack or company.

## Connector — `connectors/<id>/connector.yaml`

```yaml
id: billz
name: BILLZ (POS / inventory)
capabilities: [pos]          # agents ask for capabilities, never for a vendor
transport: python            # python (tools.py) | mcp_stdio | mcp_http
entry: tools.py
modes: [mock]                # which of mock / real exist today
status: mock-only            # ready | mock-only | stub | planned
env: [BILLZ_API_KEY]
tools:
  - name: sales_summary
    description: {en: ..., uz: ...}
    input_schema: {type: object, properties: {date_from: {type: string}}}
    write: false             # true = changes outside data → needs approval
data_policy: {copies: {en: ..., uz: ...}, personal_data: false, retention_days: null}
sources: [retail-taminot/backend/app/integrations/billz/mock.py]
```

Two connectors that provide the same capability must offer the same tool names (for example `iiko` must implement the `pos` tools of `billz`), so agents never change when a client uses another system.

## Industry template (pack) — `packs/<id>.yaml`

```yaml
id: fast-food
name: {en: Fast food, uz: Fastfud}
departments: {data: true, taminot: true, sifat: true, hr: true, bi: true}
connectors: {pos: iiko, attendance: attendance}          # default connector per capability
packages: [knowledge]                                     # libraries the template brings
agents:
  taminot.category-buyer: {copies: [ingredientlar, qadoq]}
vocabulary: {item: {en: ingredient or menu item, uz: ingredient yoki menyu taomi}}
kpis: [{en: Food cost %, uz: Oziq-ovqat tannarxi %}]
```

## Package — `packages/<id>/package.yaml` + `provider.py`

```yaml
id: knowledge
version: 0.1.0
name: {en: Company knowledge (RAG), uz: ...}
requires: []                 # other packages (agentco add installs them too)
core: ">=0.1"                # kernel versions it works with
provider: provider.py        # register(app); null = data only (e.g. a package that only ships departments)
tools: [{name: search, description: ..., input_schema: {...}, write: false}]   # agents call knowledge:search
grants: {"*": [search], leadership: [add]}   # "*", department id or agent id → tools
config: {top_k: 3, auto_context: true}       # defaults; company.yaml overrides
env: []                      # environment variable names
data_policy: {copies: ..., personal_data: false}
```

Optional `departments/`, `connectors/` and `packs/` folders inside a package join the catalog only for companies that install it.
Packages in `client-<id>/packages/` are that company's only. Hooks: see [framework.md](framework.md).

## Company — `clients/<id>/company.yaml`

See `clients/_template/company.yaml`. Priority when deciding what is on: `company.yaml` > pack > catalog default. Copies of an agent: its own `copies` in company.yaml > one per `company.locations` / `company.categories` (by the agent's `scope`) > the pack's example copies. Agent overrides accept `enabled`, `persona`, `copies`, `authority`, `model`, `telegram_chat`, `schedules`, `prompt_extra`. Connector choices accept `use` and `mode` (`mock`, `real`, `off`). Packages: `packages: {knowledge: true}`, `{knowledge: false}` (off even if the template brings it), or `{knowledge: {config: {top_k: 5}, grants: {taminot: [search]}}}`.
