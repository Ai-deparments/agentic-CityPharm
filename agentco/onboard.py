"""Fast onboarding of ANY company: describe it (or answer a few questions) → a checked company.yaml in its own repo.

    agentco new ../clients/client-acme --describe "Chain of 12 pharmacies in Tashkent, 1C for accounting, wants stock and HR"
    agentco new ../clients/client-acme                      # questionnaire in the terminal (no API key needed)

Both paths go through the same `finalize()`: unknown departments/agents are dropped, every capability the chosen
agents need gets a connector, connectors that are not built yet are set to `off` and turned into questions for the
client. The result always passes `agentco plan`.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import companyfile
from .catalog import Catalog
from .resolver import resolve
from .schema import CompanyConfig, slug, text_of

GENERIC_QUESTIONS = [
    "Which POS / accounting / ERP systems do they use, and can we get API access or exports?",
    "Branches, warehouses or sites: names and who runs each one.",
    "Who is the owner, and who approves money in each department (names + Telegram ids)?",
    "Telegram groups per department (the bot will be added to them).",
    "Spending limits per department head (in UZS) before owner approval is needed.",
    "Which department do they want first, and what does success look like in 30 days?",
]




# ------------------------------------------------------------------ catalog summary for the model

def catalog_brief(cat: Catalog) -> Dict[str, Any]:
    return {
        "industry_packs": [{"id": p.id, "name": text_of(p.name, "en"), "industry": text_of(p.industry, "en"),
                            "suggested_departments": [d for d, on in p.departments.items() if on],
                            "default_connectors": p.connectors} for p in cat.packs.values()],
        "departments": [{"id": d.id, "name": text_of(d.name, "en"), "readiness": d.readiness, "always_on": d.always_on,
                         "agents": [{"id": a.id, "name": text_of(a.name, "en"), "role": text_of(a.role, "en")[:90],
                                     "default": a.default, "scope": a.scope} for a in d.agents]}
                        for d in sorted(cat.departments.values(), key=lambda d: d.number)],
        "connectors": [{"id": c.id, "provides": c.capabilities, "built": bool(c.modes), "modes": c.modes} for c in cat.connectors.values()],
        "packages": [{"id": p.id, "name": text_of(p.name, "en"), "what": text_of(p.description, "en")[:200]}
                     for p in cat.packages.values() if p.origin == "platform"],
    }


DRAFT_INSTRUCTIONS = """You configure an installation of our AI-company platform for one client business.
Use ONLY ids from the catalog below. Choose the smallest set of departments that solves what the description asks for;
leadership is always installed. Switch off agents the business clearly does not need. Put branches/stores/sites in
`locations` and product categories in `categories` (agents with scope location/category get one copy each).
For each outside system the business uses, pick the matching connector; if it is unknown or not built yet, set mode "off".
Reply with ONE JSON object and nothing else:
{"company": {"name": str, "industry_pack": str, "language": "uz"|"ru"|"en", "description": str, "locations": [str], "categories": [str]},
 "departments": {"<dept id>": {"enabled": bool, "agents_off": [agent ids], "agents_on": [agent ids]}},
 "connectors": {"<capability>": {"use": "<connector id>", "mode": "mock"|"real"|"off"}},
 "packages": [package ids that fit; "knowledge" is almost always useful],
 "reasons": [short strings: why each choice], "questions": [what we must ask the client before installing]}

CATALOG:
"""


def anthropic_ask(model: str = "claude-sonnet-5-5", api_key: Optional[str] = None) -> Callable[[str], str]:
    import os

    import anthropic
    client = anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))

    def ask(prompt: str) -> str:
        # 16k: adaptive thinking counts against max_tokens; the JSON answer itself is small
        resp = client.messages.create(model=model, max_tokens=16000, messages=[{"role": "user", "content": prompt}])
        return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    return ask


def claude_code_ask(model: str = "sonnet", binary: Optional[str] = None) -> Callable[[str], str]:
    """Same as anthropic_ask, through Claude Code signed in with a subscription on this computer (testing only)."""
    from .runtime.llm import run_claude_code

    def ask(prompt: str) -> str:
        return str(run_claude_code(prompt, "You configure AI-company installations. Answer with the JSON object asked for.",
                                   model, binary=binary).get("result") or "")
    return ask


def draft_from_description(description: str, cat: Catalog, ask: Callable[[str], str]) -> Dict[str, Any]:
    raw = ask(DRAFT_INSTRUCTIONS + json.dumps(catalog_brief(cat), ensure_ascii=False) + "\n\nCLIENT DESCRIPTION:\n" + description)
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        raise ValueError("The model did not return JSON; try again or use the questionnaire")
    draft = json.loads(m.group(0))
    draft.setdefault("company", {}).setdefault("description", description.strip()[:600])
    return draft


# ------------------------------------------------------------------ questionnaire (no API key needed)

def questionnaire(cat: Catalog, ask: Callable[[str], str] = input, show: Callable[[str], None] = print) -> Dict[str, Any]:
    """Only what cannot wait: the departments come from the template, the systems from its connectors (demo data until
    a key is added), the owner links Telegram through the bot; the web pages change all of it later. Branches and
    categories are asked: agents are copied per branch and per category, and no page makes those copies yet."""
    name = ask("Company name: ").strip() or "New Company"
    packs = list(cat.packs.values())
    show("Industry packs: " + "  ".join(f"[{i + 1}] {text_of(p.name, 'en')}" for i, p in enumerate(packs)))
    pick = ask(f"Pack number [1]: ").strip()
    pack = packs[int(pick) - 1] if pick.isdigit() and 0 < int(pick) <= len(packs) else packs[0]
    language = (ask("Language uz/ru/en [uz]: ").strip() or "uz").lower()
    description = ask("What does the business do and what should the AI solve? (one line): ").strip()
    locations = [x.strip() for x in ask("Branches / stores / sites, comma separated (Enter to skip): ").split(",") if x.strip()]
    categories = [x.strip() for x in ask("Product categories, comma separated (Enter to skip): ").split(",") if x.strip()]
    owner = ask("Owner name (Enter to skip): ").strip()
    show("Departments, systems and their keys are changed later on the web pages (Departments, Connections).")
    return {"company": {"name": name, "industry_pack": pack.id, "language": language if language in ("uz", "ru", "en") else "uz",
                        "description": description, "locations": locations, "categories": categories},
            "departments": {}, "connectors": {},                     # finalize(): the template's own
            "people": [{"name": owner or "Owner", "telegram_id": None, "owner": True}],
            "reasons": [], "questions": []}


# ------------------------------------------------------------------ one path to a valid company.yaml

def finalize(draft: Dict[str, Any], cat: Catalog, company_id: Optional[str] = None) -> Tuple[Dict[str, Any], List[str], List[str]]:
    """Turn a draft (from the model or the questionnaire) into a company.yaml dict that plans without errors."""
    notes: List[str] = list(draft.get("reasons") or [])
    questions: List[str] = list(draft.get("questions") or [])
    c = dict(draft.get("company") or {})
    pack_id = c.get("industry_pack") if c.get("industry_pack") in cat.packs else next(iter(cat.packs))
    if c.get("industry_pack") != pack_id:
        notes.append(f"Unknown industry pack '{c.get('industry_pack')}', used '{pack_id}'")
    pack = cat.packs[pack_id]
    company = {"id": company_id or slug(c.get("name") or "company"), "name": c.get("name") or "New Company", "industry_pack": pack_id,
               "language": c.get("language") if c.get("language") in ("uz", "ru", "en") else "uz",
               "description": (c.get("description") or "")[:600],
               "locations": [str(x) for x in c.get("locations") or []], "categories": [str(x) for x in c.get("categories") or []]}

    departments: Dict[str, Any] = {}
    for dept in sorted(cat.departments.values(), key=lambda d: d.number):
        if dept.always_on:
            continue
        d = (draft.get("departments") or {}).get(dept.id)
        if d is None:
            departments[dept.id] = bool(pack.departments.get(dept.id, False))
            continue
        enabled = d if isinstance(d, bool) else bool(d.get("enabled", True))
        if not enabled:
            departments[dept.id] = False
            continue
        ids = {a.id for a in dept.agents}
        agents = {}
        for a in (d.get("agents_off") or []) if isinstance(d, dict) else []:
            if a in ids:
                agents[a] = False
        for a in (d.get("agents_on") or []) if isinstance(d, dict) else []:
            if a in ids:
                agents[a] = True
        departments[dept.id] = {"enabled": True, "agents": agents} if agents else True
    for key in (draft.get("departments") or {}):
        if key not in cat.departments:
            notes.append(f"Ignored unknown department '{key}'")

    packages = [p for p in (draft.get("packages") or []) if p in cat.packages]      # on top of what the template brings
    for key, on in departments.items():               # a department that ships in a package brings its package
        if on and cat.departments[key].package and cat.departments[key].package not in packages:
            packages.append(cat.departments[key].package)
    for pid in list(packages):
        packages += [r for r in cat.packages[pid].requires if r not in packages]
    cfg = {"company": company, "departments": departments, "connectors": {}, **({"packages": {p: True for p in packages}} if packages else {}), "people": draft.get("people") or [{"name": "Owner", "telegram_id": None, "owner": True}]}
    wanted = draft.get("connectors") or {}
    # which outside systems do the chosen agents need? (read from the catalog, independent of connector choices)
    plan = resolve(cat, CompanyConfig(**cfg))
    needed = set()
    for aid in plan.agents:
        agent = cat.agent(aid.split("#")[0])
        needed |= set(agent.needs) | {t.split(":")[0] for t in agent.tools if not t.startswith("builtin:")}
    needed = sorted(needed - set(cat.packages))
    for cap in needed:
        choice = wanted.get(cap) or {}
        conn = cat.connectors.get(choice.get("use", "")) or cat.connectors.get(pack.connectors.get(cap, ""))
        if conn is None or cap not in conn.capabilities:
            options = [x.id for x in cat.connectors_for(cap)]
            if not options:
                continue
            conn = cat.connectors[options[0]]
        asked = choice.get("mode")
        mode = asked if asked in conn.modes else conn.first_mode()      # demo data, or the connector's default_mode
        if mode == "off":
            questions.append(f"'{cap}': which system do they use? (connector '{conn.id}' is {conn.status}; installed switched off)")
        elif asked == "real" and mode != "real":        # their real system cannot be connected yet: demo data until it is
            questions.append(f"'{cap}': {conn.name} has no real connection yet, so it starts with demo data. Ask for their API "
                             f"access and a test key (docs/integrations.md), then ./bin/agentco check {conn.id} --real")
        cfg["connectors"][cap] = {"use": conn.id, "mode": mode}

    final = resolve(cat, CompanyConfig(**cfg))
    if final.errors:
        raise ValueError("Draft still has errors: " + "; ".join(final.errors))
    return cfg, notes, _dedupe(questions + GENERIC_QUESTIONS)


def _dedupe(items: List[str]) -> List[str]:
    seen, out = set(), []
    for i in items:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


# ------------------------------------------------------------------ write the client repository

# What every new client folder gets: its .gitignore, commit hook and Claude Code guard (agentco/client_folder/).
CLIENT_FILES = Path(__file__).resolve().parent / "client_folder"

# What a team's Claude reads when it is opened in a client's folder (docs/teams.md is the long version).
CLIENT_RULES = """# client-{id} — notes for Claude

This is one client's project for the Agentic platform. The platform is its own folder, usually ../Agentic: read its
CLAUDE.md and docs/teams.md before you plan anything. Only this client's things live here:
- `company.yaml`: what is on: departments, agents' settings, systems, packages' settings. It is the company's, so it
  never goes into git: it is the draft on this machine until the install (it travels in the installer's zip), and
  after that it is changed only on the company's server (`agentco add/remove`, the web pages), each version kept
  there. Check it after every change: `cd ../Agentic && ./bin/agentco plan ../client-{id}/company.yaml`
- `packages/`: code only this client needs (`./bin/agentco make package <name> --into ../client-{id}/packages`).
- Several department teams may work here: change only your department's part (its `packages/<department>-*`), on a
  branch, through a pull request.

The company's own data is never in git, only on its server: its settings (`company.yaml`), its people, Telegram groups,
roles and branches (`company.private.yaml`, edited on the web pages), its documents (`knowledge/`, uploaded on the Knowledge page), its
spreadsheets (`sheets/`), keys (`.env`). `.gitignore` and the commit hook (`.githooks/pre-commit`) refuse them: never
force past them, and never write people or documents into `company.yaml` or the code. After cloning this repository:
`git config core.hooksPath .githooks` once.

Rules:
- Never edit the platform (../Agentic) from here, and never copy its code into this folder. A connector for a product
  (a POS, a CRM, accounting) or an agent every client would want goes to the platform's marketplace by pull request;
  something that seems to need the core is an issue for the platform team, not code (docs/teams.md).
- Permissions, approvals, budgets and the personal-data rules are the platform's, enforced in its code: never weaken
  them, work around them, or rely on a prompt for them.
"""

def write_client_repo(target: Path, cfg: Dict[str, Any], notes: List[str], questions: List[str], git: bool = True) -> Path:
    target = Path(target)
    if (target / "company.yaml").exists():
        raise FileExistsError(f"{target}/company.yaml already exists; not overwriting")
    (target / "knowledge").mkdir(parents=True, exist_ok=True)
    (target / "packages").mkdir(exist_ok=True)
    (target / "packages" / "README.md").write_text(
        "This company's own packages: business logic only this company has (its rules, its reports, its integrations).\n"
        "Create one with `agentco make package <id> --into packages`, install it with `agentco add <id>`.\n"
        "They are deployed with this company's bundle and never go into the platform repository.\n", encoding="utf-8")
    (target / "prompts").mkdir(exist_ok=True)
    header = [f"# {cfg['company']['name']} — generated by `agentco new`. Review before installing: agentco plan company.yaml"]
    if notes:
        header += ["#", "# Why these choices:"] + [f"#  - {n}" for n in notes]
    header += ["#", "# Open questions for the client: see questions-for-client.md", ""]
    companyfile.write(target / "company.yaml", header, cfg)                 # the owner's entry: company.private.yaml
    (target / "questions-for-client.md").write_text(
        f"# Questions for {cfg['company']['name']}\n\nAnswer these before a real install; then update company.yaml.\n\n"
        + "".join(f"- [ ] {q}\n" for q in questions), encoding="utf-8")
    (target / ".gitignore").write_text((CLIENT_FILES / "gitignore").read_text(encoding="utf-8"), encoding="utf-8")
    hooks = target / ".githooks"
    hooks.mkdir(exist_ok=True)
    (hooks / "pre-commit").write_text((CLIENT_FILES / "commit_guard.py").read_text(encoding="utf-8"), encoding="utf-8")
    (hooks / "pre-commit").chmod(0o755)
    (target / ".claude").mkdir(exist_ok=True)
    (target / ".claude" / "settings.json").write_text((CLIENT_FILES / "claude_settings.json").read_text(encoding="utf-8"),
                                                      encoding="utf-8")
    (target / ".claude" / "guard.py").write_text((CLIENT_FILES / "claude_guard.py").read_text(encoding="utf-8"),
                                                 encoding="utf-8")
    (target / "knowledge" / "README.md").write_text("This company's own documents: SOPs, price lists, rules, training material. They are\n"
                                                    "uploaded on the Knowledge page and stay on the company's server only: never in git.\n",
                                                    encoding="utf-8")
    (target / "CLAUDE.md").write_text(CLIENT_RULES.format(id=cfg["company"]["id"]), encoding="utf-8")
    (target / "README.md").write_text(f"# client-{cfg['company']['id']}\n\nPrivate install repository for {cfg['company']['name']} only.\n\n"
                                      "```bash\nagentco plan company.yaml\nagentco packages            # what can be added\nagentco add <package|department|dept.agent|connector>\nagentco build company.yaml build\n```\n\n"
                                      "The company's own data (its settings in company.yaml, people, groups, roles, branches, documents, spreadsheets, "
                                      "keys) stays on its server, "
                                      "never in git. After cloning: `git config core.hooksPath .githooks` (the hook that refuses it).\n", encoding="utf-8")
    if git and not (target / ".git").exists():
        try:
            subprocess.run(["git", "init", "-q", str(target)], check=True)
            subprocess.run(["git", "-C", str(target), "config", "core.hooksPath", ".githooks"], check=True)
        except (OSError, subprocess.CalledProcessError):
            pass
    return target
