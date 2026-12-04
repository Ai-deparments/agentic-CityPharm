"""`agentco make …`: generate a working skeleton, like `php artisan make:*`.

    agentco make package loyalty                               marketplace/packages/loyalty (for every client)
    agentco make package acme-rules --into ../clients/client-acme/packages   one company's private package
    agentco make department logistika                         marketplace/departments/logistika + its head
    agentco make department ops --into ../clients/client-acme/packages/acme-ops   a department inside a package
    agentco make agent logistika.dispatcher                   a new agent in an existing department
    agentco make connector moysklad --capability pos,stock    answers the pos and stock contracts; demo mode works
    agentco make connector amocrm --capability crm            (no contract yet) connector.yaml + tools.py with one tool

Every skeleton loads and plans as generated; `make test` stays green.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import List

from .catalog import Catalog
from .schema import text_of

ID = re.compile(r"^[a-z][a-z0-9-]*$")


class ScaffoldError(ValueError):
    pass


def _check(id_: str) -> None:
    if not ID.match(id_):
        raise ScaffoldError(f"'{id_}': use lowercase letters, digits and dashes, starting with a letter")


def _write(path: Path, text: str, made: List[str]) -> None:
    if path.exists():
        raise ScaffoldError(f"{path} already exists")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    made.append(str(path))


def make_package(id_: str, into: Path) -> List[str]:
    _check(id_)
    d, made = Path(into) / id_, []
    title = id_.replace("-", " ").capitalize()
    _write(d / "package.yaml", f"""id: {id_}
version: 0.1.0
name: {{en: {title}, uz: {title}}}
description: {{en: "What this package adds, in one or two sentences.", uz: "Bu paket nima qo'shadi, bir-ikki gapda."}}
category: feature
core: ">=0.1"
provider: provider.py
tools:                         # agents call them as {id_}:<tool>; implement each in provider.py
  - name: hello
    description: {{en: "Say hello (replace with a real tool)", uz: "Salom berish (haqiqiy vosita bilan almashtiring)"}}
    input_schema: {{type: object, properties: {{name: {{type: string}}}}, required: [name]}}
    write: false               # true = changes outside data → the engine asks for approval first
grants:                        # who gets which tools: "*", a department id, or an agent id
  leadership: [hello]
config:                        # defaults; a company overrides them with: agentco add {id_} --set greeting=Salom
  greeting: Hello
""", made)
    _write(d / "provider.py", f'''"""{title}: registered into the kernel at start-up. See agentco/runtime/packages.py for every hook."""


def register(app):
    # app.config: package.yaml config merged with company.yaml · app.store: the company database · app.company_dir

    @app.tool("hello")
    def hello(name: str):
        return {{"text": f"{{app.config.get('greeting', 'Hello')}}, {{name}}!"}}

    # @app.context                       # text added to every agent turn
    # def ctx(agent, task): return None
    # @app.on("turn_end")                # startup, turn_start, turn_end, tool_call
    # def after(**event): ...
    # @app.command("sync")               # python -m agentco.runtime --org … --run {id_}:sync
    # def sync(args): return "ok"
    # @app.schedule("daily@03:00")
    # def nightly(): ...
    # app.migrate("CREATE TABLE IF NOT EXISTS {id_.replace('-', '_')}_items (id BIGSERIAL PRIMARY KEY, text TEXT)")  # PostgreSQL; then app.store.execute / app.store.query with %s
''', made)
    _write(d / "README.md", f"# {title}\n\nWhat it adds, which tools, which settings, what it stores.\n\n"
                            f"Install for a company: `agentco add {id_} --company path/to/company.yaml`\n\n"
                            "A package can also ship `departments/`, `connectors/` and `packs/` folders; they exist only for companies that install it.\n", made)
    return made


def make_department(id_: str, into: Path) -> List[str]:
    _check(id_)
    d, made = Path(into) / "departments" / id_, []
    title = id_.replace("-", " ").capitalize()
    _write(d / "department.yaml", f"""id: {id_}
number: 50
name: {{en: {title}, uz: {title}}}
description: {{en: "What this department is responsible for.", uz: "Bu bo'lim nima uchun javobgar."}}
category: department
default_enabled: false
readiness: build
""", made)
    made += _agent_file(d / "agents" / "head.yaml", "head", f"Head of {title}", "T2", None, 0)
    return made


def _agent_file(path: Path, id_: str, name: str, tier: str, reports_to, order: int) -> List[str]:
    made: List[str] = []
    tools = "[builtin:delegate, builtin:report, builtin:request_approval, builtin:notify]" if id_ == "head" else "[builtin:report, builtin:remember, builtin:recall]"
    _write(path, f"""id: {id_}
order: {order}
name: {{en: {name}, uz: {name}}}
role: {{en: "One line: what it is responsible for.", uz: "Bir qator: nima uchun javobgar."}}
reports_to: {reports_to or 'null'}
kind: agent
tier: {tier}
default: true
prompt:
  en: "You are {{{{persona}}}}, {name} at {{{{company.name}}}}. Describe the job, the rules and what a good answer looks like."
  uz: "Sen {{{{persona}}}}, {{{{company.name}}}} kompaniyasida {name}. Vazifa, qoidalar va yaxshi javob qanday bo'lishini yozing."
tools: {tools}
authority: {{level: propose, spend_limit_uzs: 0}}
status: none
""", made)
    return made


def make_agent(full_id: str, cat: Catalog, tier: str = "T1") -> List[str]:
    dept_id, _, id_ = full_id.partition(".")
    _check(id_ or "?")
    if dept_id not in cat.departments:
        raise ScaffoldError(f"No department '{dept_id}'")
    root = Path(cat.packages[cat.departments[dept_id].package].path) if cat.departments[dept_id].package else cat.root
    order = max([a.order for a in cat.departments[dept_id].agents] + [0]) + 1
    return _agent_file(root / "departments" / dept_id / "agents" / f"{id_}.yaml", id_, id_.replace("-", " ").capitalize(), tier, None, order)


def make_connector(id_: str, capability: str, into: Path, base_url: str = "", auth: str = "bearer") -> List[str]:
    """A connector for one outside system. For capabilities with a contract (marketplace/capabilities) every contract
    question becomes a function that already answers in demo mode, with the key handling, retries and safe errors
    written; only the real API calls are left, as `_real_*` functions to fill in from the vendor's docs
    (docs/integrations.md). A capability without a contract gets a one-tool skeleton."""
    from . import contracts
    from .catalog import DEFAULT_MARKETPLACE
    _check(id_)
    caps = [c.strip() for c in str(capability).split(",") if c.strip()]
    if not caps:
        raise ScaffoldError("a connector needs --capability (e.g. pos, stock or pos,stock)")
    if auth not in ("bearer", "header", "query"):
        raise ScaffoldError("--auth is bearer, header or query")
    found = {c: contracts.load(c, str(DEFAULT_MARKETPLACE)) for c in caps}
    if not all(found.values()):
        if len(caps) > 1:
            raise ScaffoldError(f"no contract for {', '.join(c for c, v in found.items() if not v)}: make it one capability at a time")
        return _plain_connector(id_, caps[0], into)
    d, made = Path(into) / "connectors" / id_, []
    env = id_.upper().replace("-", "_")
    title = id_.replace("-", " ").title()
    tools = [(c, t) for c in caps for t in found[c].tools if not t.optional]
    optional = [t.name for c in caps for t in found[c].tools if t.optional]
    _write(d / "connector.yaml", f"""id: {id_}
name: {title}
capabilities: [{', '.join(caps)}]
transport: python
entry: tools.py
modes: [mock]                  # add real once the _real_* functions work and `./bin/agentco check {id_} --real` passes
status: mock-only
env: [{env}_TOKEN]
tools: [{', '.join(t.name for _, t in tools)}]   # the {' and '.join(caps)} contract{'s' if len(caps) > 1 else ''}{'; optional: ' + ', '.join(optional) if optional else ''}
data_policy: {{copies: {{en: nothing, uz: hech narsa}}, personal_data: false}}
notes:
  en: "{title} API at {base_url or '<base URL>'}; the company's key goes in {env}_TOKEN."
  uz: "{title} API: {base_url or '<asosiy manzil>'}; kompaniya kaliti {env}_TOKEN ga yoziladi."
""", made)
    blocks = []
    for cap, t in tools:
        props = list(((t.input_schema or {}).get("properties") or {}))
        required = set((t.input_schema or {}).get("required") or [])
        params = ", ".join([p for p in props if p in required] + [f"{p}=None" for p in props if p not in required])
        args = ", ".join(props)
        shape = json.dumps(t.demo, ensure_ascii=False)[:240] if t.demo is not None else "see the contract"
        if t.write:                                         # changes the outside system: previewed, approved, then run
            asked = ", ".join(f'"{p}": {p}' for p in props)
            blocks.append(f'''def _real_{t.name}({params}):
    # TODO from the {title} API docs: make the change with _call("POST", "/…") and answer like the contract, e.g.
    # {shape}
    raise NotImplementedError


def {t.name}({params + ", " if params else ""}dry_run=False):
    """{text_of(t.description, "en")} Changes the outside system: the engine previews it (dry_run) and a person approves."""
    if dry_run:
        return _preview("{cap}", "{t.name}", {{{asked}}})
    return _answer("{cap}", "{t.name}", _real_{t.name}{", " + args if args else ""})
''')
            continue
        blocks.append(f'''def _real_{t.name}({params}):
    # TODO from the {title} API docs: call it with _call("GET", "/…") and map the fields to the contract's answer, e.g.
    # {shape}
    raise NotImplementedError


def {t.name}({params}):
    """{text_of(t.description, "en")}"""
    return _answer("{cap}", "{t.name}", _real_{t.name}{", " + args if args else ""})
''')
    body = "\n\n".join(blocks)
    _write(d / "tools.py", f'''"""{title}: answers the {", ".join(caps)} contract{"s" if len(caps) > 1 else ""} (marketplace/capabilities). Made by `agentco make connector`.

{env}_MODE=mock   the contracts' demo answers, so departments work before the real system is connected.
{env}_MODE=real   the real API with {env}_TOKEN. Fill in every _real_* function from the vendor's API docs (map its fields
                  to the contract's answer), set modes: [mock, real] in connector.yaml, then run
                  ./bin/agentco check {id_} --real with a real key. Nothing is stored.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, Optional

from agentco import contracts

MODE = os.environ.get("{env}_MODE", "mock")
BASE = os.environ.get("{env}_URL", "{base_url or "https://api.example.com"}")
AUTH = "{auth}"          # bearer: Authorization: Bearer <key> · header: X-Api-Key: <key> · query: ?token=<key>


class ApiError(RuntimeError):
    pass


def _missing() -> Optional[Dict[str, Any]]:
    if os.environ.get("{env}_TOKEN"):
        return None
    return {{"error": "{title} is not connected yet: {env}_TOKEN is missing in .env", "needs": ["{env}_TOKEN"]}}


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    """One API call with the company's key: a growing pause and retry when the system answers 429, and errors that
    never carry the key."""
    import httpx
    token = os.environ.get("{env}_TOKEN", "")
    headers = {{"Accept": "application/json"}}
    params = {{k: v for k, v in (params or {{}}).items() if v is not None}}
    if AUTH == "bearer":
        headers["Authorization"] = f"Bearer {{token}}"
    elif AUTH == "header":
        headers["X-Api-Key"] = token
    else:
        params["token"] = token
    r = None
    for attempt in range(4):
        try:
            r = httpx.request(method, BASE.rstrip("/") + path, params=params, json=body, headers=headers, timeout=60)
        except httpx.HTTPError as exc:
            raise ApiError(f"{title} did not answer ({{type(exc).__name__}})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)
    if r.status_code >= 400:
        said = r.text[:200]
        raise ApiError(f"{title} answered {{r.status_code}}: {{said.replace(token, '***') if token else said}}")
    return r.json()


def _answer(capability: str, tool: str, real, *args: Any) -> Any:
    if MODE == "mock":
        return contracts.demo(capability, tool)
    if _missing():
        return _missing()
    try:
        return real(*args)
    except ApiError as exc:
        return {{"error": str(exc)}}
    except NotImplementedError:
        return {{"error": f"{title}: {{tool}} is not built for the real system yet"}}


def _preview(capability: str, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """What a change would do, for the person who approves it. Refuse here what must never be asked for (over a limit,
    a missing field) once the real calls are built: a refusal never reaches an approver."""
    if MODE != "mock" and _missing():
        return _missing()
    said = ", ".join(f"{{k}}: {{v}}" for k, v in args.items() if v not in (None, "", []))
    return {{"ok": True, "preview": f"{title} — {{tool}} ({{said}})" + (" [demo]" if MODE == "mock" else "")}}


{body}

TOOLS = {{{", ".join(f'"{t.name}": {t.name}' for _, t in tools)}}}
''', made)
    return made


def _plain_connector(id_: str, capability: str, into: Path) -> List[str]:
    """A capability with no contract yet: one example tool to replace with the system's own."""
    _check(id_)
    d, made = Path(into) / "connectors" / id_, []
    _write(d / "connector.yaml", f"""id: {id_}
name: {id_.replace('-', ' ').title()}
capabilities: [{capability}]
transport: python
entry: tools.py
modes: [mock]                  # add real once tools.py talks to the real system
status: mock-only
env: [{id_.upper().replace('-', '_')}_API_KEY]
tools:
  - name: ping
    description: {{en: "Check the connection (replace with real tools)", uz: "Ulanishni tekshirish"}}
    input_schema: {{type: object, properties: {{}}}}
data_policy: {{copies: {{en: nothing, uz: hech narsa}}, personal_data: false, retention_days: null}}
""", made)
    env = id_.upper().replace("-", "_")
    _write(d / "tools.py", f'''"""{id_} connector. {env}_MODE=mock returns demo data; real calls the outside system."""

import os


def ping():
    if os.environ.get("{env}_MODE", "mock") == "mock":
        return {{"ok": True, "mode": "mock"}}
    raise NotImplementedError("real mode: call the API with os.environ['{env}_API_KEY']")


TOOLS = {{"ping": ping}}
''', made)
    return made
