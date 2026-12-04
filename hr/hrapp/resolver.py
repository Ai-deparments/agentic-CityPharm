"""Apply one company's switches (company.yaml) to the catalog → the exact org that gets installed.

Rules
- Leadership (CEO, COO) is always installed.
- A department is on if company.yaml says so; otherwise the industry pack decides; otherwise its catalog default.
- Inside an enabled department every agent with `default: true` is on, unless company.yaml switches it off
  (and agents with `default: false` can be switched on).
- If an agent's manager is switched off, it reports to the nearest manager that is still on (with a warning).
  A department with no head left reports straight to the COO.
- Every capability an enabled agent needs must be connected (company.yaml, or the pack's default connector).
- Packages (`packages:`) snap features in: their tools are granted to agents, their departments/connectors become
  available. Departments and connectors that come with a package exist only while the package is installed.
- Voice messages (`voice:`, on for every agent unless the company says otherwise) need the `speech` capability
  connected, like a tool an agent needs; voice answers (`voice.answer: voice`, the default) need `tts` too. A company
  that chose neither hears and speaks through Gemini on OpenRouter (VOICE_DEFAULTS), always for real.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from . import __version__ as KERNEL_VERSION
from .catalog import BUILTIN_TOOLS, WEB_TOOLS, Catalog, tools_for
from .schema import AgentDef, AgentOverride, Authority, CompanyConfig, DepartmentToggle, PackageChoice, Schedule, slug, text_of
from .who import everyone, people_items, person_in

TIER_MODELS = {"T0": None, "T1": "claude-sonnet-5-5", "T2": "claude-sonnet-5-5", "T3": "claude-sonnet-5-5"}   # for now one
                     # model for every agent: Sonnet answers fast enough and well enough (2026-10-09); a model per
                     # agent or tier comes later. An agent's `model:` in company.yaml still overrides it.
COO_ID = "leadership.coo"
CEO_ID = "leadership.ceo"
SPEECH = "speech"         # the capability that turns voice messages into text (docs/voice.md)
TTS = "tts"               # the capability that says answers as voice messages (voice.answer: voice)
FRONT_CAPS = (SPEECH, TTS)  # used by the fronts, not by agents
# Every company hears voice messages and answers them aloud (the owner's decision, 2026-11-02): when it chose no system
# for one, Gemini through OpenRouter, both ways on one key (OPENROUTER_API_KEY), and always real: a demo transcription
# would put made-up words in a person's mouth. Without the key a voice message gets "please type" and doctor says why.
VOICE_DEFAULTS = {SPEECH: "openrouter", TTS: "openrouter-tts"}

# $ per 1M tokens: input, output, cache read, cache write (5 min). Keep in sync with the provider's price list:
# https://platform.claude.com/docs/en/about-claude/pricing (checked 26.09.2026; Haiku 5.5 added 10.10.2026). Opus 5.5
# cache reads are 0.05x input.
PRICES = {
    "claude-opus-5-5": (4.0, 20.0, 0.20, 5.00),
    "claude-opus-5": (5.0, 25.0, 0.50, 6.25),        # kept for companies that pin it in company.yaml
    "claude-sonnet-5-5": (2.0, 10.0, 0.20, 2.50),
    "claude-sonnet-5": (2.0, 10.0, 0.20, 2.50),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),   # prompts up to 100K tokens; longer ones: LONG_PROMPTS
    "claude-haiku-4-5": (1.0, 5.0, 0.10, 1.25),
}
# Models with a second rate card for long prompts: above this many input tokens (new, cache read and written) the
# whole call is priced on it.
LONG_PROMPTS = {"claude-haiku-5-5": (100_000, (0.50, 2.50, 0.05, 0.625))}
NO_EFFORT = ("claude-haiku-4-5",)     # models that take no effort setting (a 400 if sent)
WEB_SEARCH_PRICE = 0.01   # $ per web search on the API ($10 per 1,000, same price list); web fetch costs only its tokens
TIER_USAGE = {  # default workload when an agent file gives none
    "T1": dict(tasks_per_day=10, steps_per_task=1, context_tokens=12000, output_tokens=1000, cache_hit=0.5, days_per_month=30),
    "T2": dict(tasks_per_day=20, steps_per_task=6, context_tokens=20000, output_tokens=600, cache_hit=0.9, days_per_month=26),
    "T3": dict(tasks_per_day=8, steps_per_task=8, context_tokens=30000, output_tokens=1500, cache_hit=0.85, days_per_month=26),
}


@dataclass
class ResolvedAgent:
    id: str                       # "taminot.head" or "taminot.buyer#outerwear" for copies
    department: str
    name: str
    persona: Optional[str]
    role: str
    reports_to: Optional[str]     # resolved full id
    kind: str
    tier: str
    model: Optional[str]
    prompt: str
    tools: List[str]
    needs: List[str]
    authority: dict
    schedules: List[dict]
    telegram_chat: Optional[str]
    status: str
    sources: List[str]
    monthly_cost_usd: float = 0.0
    answers_from: str = "company"     # company | law | web: what its answers may come from (decisions/014)
    routed: bool = True               # AgentDef.routed: false = never a router's choice


@dataclass
class ResolvedDepartment:
    id: str
    name: str
    color: str
    category: str
    readiness: str
    telegram_chat: Optional[str]
    agents: List[str] = field(default_factory=list)
    settings: Dict[str, Any] = field(default_factory=dict)     # company.yaml departments: <id>: settings:


@dataclass
class ResolvedConnector:
    capability: str
    connector: str
    name: str
    mode: str
    transport: str
    entry: str
    env: List[str]
    status: str
    tools: List[dict]
    data_policy: dict
    package: Optional[str] = None   # connector shipped by a package: its code is in packages/<id>/connectors/
    fresh_hours: Optional[float] = None   # the capability's contract: older `as_of` is said out loud (None = 24 h)


@dataclass
class ResolvedPackage:
    id: str
    version: str
    origin: str                   # platform | client
    path: str                     # where the runtime finds it: "packages/<id>" (platform image or the bundle)
    provider: Optional[str]
    config: dict
    tools: List[dict]
    env: List[str]
    data_policy: dict


@dataclass
class Plan:
    company: dict
    language: str
    pack: str
    executive: str
    departments: Dict[str, ResolvedDepartment]
    agents: Dict[str, ResolvedAgent]
    connectors: Dict[str, ResolvedConnector]
    packages: Dict[str, ResolvedPackage]
    people: List[dict]
    llm: dict
    channels: dict
    fronts: Dict[str, dict]                 # the doors into the company: {"main": {type, entry, reach, access, …}, …}
    disabled: Dict[str, List[str]]          # department → agents switched off (for the report)
    errors: List[str]
    warnings: List[str]
    voice: dict = field(default_factory=dict)   # {} = off; else {"agents": [ids], "language", "terms", "max_seconds", …}
    backup: dict = field(default_factory=dict)   # company.yaml `backup:` (schema.Backup), for the runtime's daily backup
    conversations: dict = field(default_factory=dict)   # company.yaml `conversations:` (schema.Conversations)
    retention: dict = field(default_factory=dict)       # company.yaml `retention:` (schema.Retention)
    license: dict = field(default_factory=dict)  # {} = this platform checks no licenses; else licensing.License.summary() or {state: missing|invalid, …}
    roles: dict = field(default_factory=dict)    # company.yaml `roles:` (schema.Role): what people hold (hrapp/roles.py)
    approvals: dict = field(default_factory=dict)   # company.yaml `approvals:` (schema.Approvals): the owner's line
    privacy: dict = field(default_factory=dict)     # company.yaml `privacy:` (schema.Privacy): masking before the model

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def monthly_cost_usd(self) -> float:
        return round(sum(a.monthly_cost_usd for a in self.agents.values()), 2)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["monthly_cost_usd"] = self.monthly_cost_usd
        return d


def load_company(path: Union[str, Path]) -> CompanyConfig:
    """company.yaml with its private file (people, groups, roles, branches: hrapp/companyfile.py)."""
    from .companyfile import load
    return CompanyConfig(**load(path))


def monthly_cost(model: Optional[str], usage: dict) -> float:
    if not model or model not in PRICES:
        return 0.0
    pin, pout, pread, pwrite = PRICES[model]
    ctx, hit = usage["context_tokens"], usage["cache_hit"]
    per_request = (ctx * hit * pread + ctx * (1 - hit) * pwrite + usage["output_tokens"] * pout) / 1e6
    return per_request * usage["steps_per_task"] * usage["tasks_per_day"] * usage["days_per_month"]


def _render(template: str, values: Dict[str, str]) -> str:
    return re.sub(r"\{\{\s*([\w.]+)\s*\}\}", lambda m: values.get(m.group(1), m.group(0)), template)


def resolve_company(catalog: Catalog, cfg: CompanyConfig, company_dir: Union[str, Path]) -> Plan:
    """The plan of a company folder: with its license applied, when this platform checks licenses (docs/licenses.md)."""
    from .licensing import for_company
    lic, info = for_company(Path(company_dir), cfg.company.id)
    return resolve(catalog, cfg, license=lic, license_info=info)


def resolve(catalog: Catalog, cfg: CompanyConfig, license=None, license_info: Optional[dict] = None) -> Plan:
    """`license` (a licensing.License) switches off whatever it does not cover; `license_info` is reported as is."""
    errors: List[str] = []
    warnings: List[str] = []
    lang = cfg.company.language
    pack = catalog.packs.get(cfg.company.industry_pack)
    if pack is None:
        errors.append(f"Unknown industry pack '{cfg.company.industry_pack}'. Available: {', '.join(sorted(catalog.packs))}")

    # ---- packages: what is installed, with requirements and kernel version checked
    installed: Dict[str, PackageChoice] = {}
    wanted = {p: PackageChoice() for p in (pack.packages if pack else []) if p in catalog.packages}   # the template's libraries
    wanted.update(cfg.packages)                                                                    # the company decides last
    for pid, raw in wanted.items():
        choice = PackageChoice(enabled=raw) if isinstance(raw, bool) else raw
        if pid not in catalog.packages:
            errors.append(f"company.yaml: unknown package '{pid}'. Available: {', '.join(sorted(catalog.packages)) or 'none'}")
        elif choice.enabled:
            installed[pid] = choice
    unlicensed_packages = [p for p in installed if license is not None and not license.covers_package(p)]
    for pid in unlicensed_packages:
        del installed[pid]
        warnings.append(f"Package '{pid}' is not in the license: switched off (./bin/hrapp license show)")
    for pid in installed:
        pkg = catalog.packages[pid]
        for req in pkg.requires:
            if req not in installed:
                errors.append(f"Package '{pid}' requires '{req}': run `hrapp add {req}`")
        if not version_ok(KERNEL_VERSION, pkg.core):
            errors.append(f"Package '{pid}' needs kernel {pkg.core}; this is {KERNEL_VERSION}")
    available = {d for d, dept in catalog.departments.items() if dept.package is None or dept.package in installed}

    for dept_id in cfg.departments:
        if dept_id not in catalog.departments:
            errors.append(f"company.yaml: unknown department '{dept_id}'. Available: {', '.join(sorted(available))}")
        elif dept_id not in available and cfg.departments[dept_id] not in (False, None) and \
                catalog.departments[dept_id].package not in unlicensed_packages and \
                not (isinstance(cfg.departments[dept_id], DepartmentToggle) and not cfg.departments[dept_id].enabled):
            errors.append(f"Department '{dept_id}' comes with package '{catalog.departments[dept_id].package}': run `hrapp add {catalog.departments[dept_id].package}`")

    vocab = {k: text_of(v, lang) for k, v in (pack.vocabulary if pack else {}).items()}
    vocab.update({k: text_of(v, lang) for k, v in cfg.vocabulary.items()})
    base_values = {"company.name": cfg.company.name, "company.currency": cfg.company.currency,
                   "company.description": cfg.company.description,
                   "company.timezone": cfg.company.timezone, **{f"vocab.{k}": v for k, v in vocab.items()}}

    # ---- which departments are on
    toggles: Dict[str, DepartmentToggle] = {}
    for dept in catalog.departments.values():
        if dept.id not in available:
            toggles[dept.id] = DepartmentToggle(enabled=False)
            continue
        raw = cfg.departments.get(dept.id)
        if dept.always_on:
            if raw is False or (isinstance(raw, DepartmentToggle) and not raw.enabled):
                warnings.append(f"{dept.id} is always installed; the 'off' switch is ignored")
            raw = raw if isinstance(raw, DepartmentToggle) else DepartmentToggle(enabled=True)
            raw.enabled = True
        if raw is None:
            default = pack.departments.get(dept.id, dept.default_enabled) if pack else dept.default_enabled
            raw = DepartmentToggle(enabled=default)
        elif isinstance(raw, bool):
            raw = DepartmentToggle(enabled=raw)
        toggles[dept.id] = raw

    # ---- which agents are on (with copies)
    agents: Dict[str, ResolvedAgent] = {}
    disabled: Dict[str, List[str]] = {}
    unlicensed: Dict[str, List[str]] = {}            # department → agents switched on but not in the license
    extra_copies: List[str] = []
    local_of: Dict[str, Dict[str, List[str]]] = {}   # dept → local id → full ids (copies)
    for dept in catalog.departments.values():
        tog = toggles[dept.id]
        if not tog.enabled:
            continue
        local_ids = {a.id for a in dept.agents}
        for key in tog.agents:
            if key not in local_ids:
                errors.append(f"company.yaml: department '{dept.id}' has no agent '{key}'. Available: {', '.join(sorted(local_ids))}")
        for a in dept.agents:
            company_ov = tog.agents.get(a.id)
            if isinstance(company_ov, bool):
                company_ov = AgentOverride(enabled=company_ov)
            pack_ov = pack.agents.get(f"{dept.id}.{a.id}") if pack is not None else None
            ov = company_ov or pack_ov
            enabled = ov.enabled if ov is not None else a.default
            if not enabled:
                disabled.setdefault(dept.id, []).append(a.id)
                continue
            # copies: explicit in company.yaml > the company's own branches/categories > the pack's example list
            if company_ov and company_ov.copies:
                copies = company_ov.copies
            elif a.scope == "location" and cfg.company.locations:
                copies = [_slug(x) for x in cfg.company.locations]
            elif a.scope == "category" and cfg.company.categories:
                copies = [_slug(x) for x in cfg.company.categories]
            elif pack_ov and pack_ov.copies:
                copies = pack_ov.copies
            else:
                copies = [None]
            if license is not None:
                base = f"{dept.id}.{a.id}"
                if not license.covers(base):
                    unlicensed.setdefault(dept.id, []).append(a.id)
                    continue
                if len(copies) > license.copies(base):
                    extra_copies.append(f"{base} {len(copies)} → {license.copies(base)}")
                    copies = copies[:license.copies(base)]
            explicit = ((company_ov.answers_from if company_ov else None) or tog.answers_from
                        or (pack_ov.answers_from if pack_ov else None) or a.answers_from)
            for i, copy in enumerate(copies):
                full = f"{dept.id}.{a.id}" + (f"#{copy}" if copy else "")
                agents[full] = _resolve_agent(a, dept.id, full, ov, tog, base_values, lang, copy)
                _answers_from(agents[full], explicit, warnings if i == 0 else [])
                local_of.setdefault(dept.id, {}).setdefault(a.id, []).append(full)

    license_off = {d for d in unlicensed if not any(ra.department == d for ra in agents.values())}
    if unlicensed:
        left = [f"{d} ({len(ids)} agents)" if d in license_off else ", ".join(f"{d}.{a}" for a in ids) for d, ids in unlicensed.items()]
        warnings.append(f"Not in the license, switched off: {'; '.join(left)} (./bin/hrapp license show)")
    if extra_copies:
        warnings.append(f"More copies than the license allows; the extra ones are off: {', '.join(extra_copies)}")
    _license_warnings(license_info or {}, warnings)

    # ---- reporting lines
    for full, ra in agents.items():
        dept = catalog.departments[ra.department]
        a = next(x for x in dept.agents if x.id == full.split(".", 1)[1].split("#")[0])
        ra.reports_to = _manager(a, dept, local_of, agents, warnings, full)
    if COO_ID in agents:
        agents[COO_ID].reports_to = CEO_ID if CEO_ID in agents else None
    if CEO_ID in agents:
        agents[CEO_ID].reports_to = None

    # ---- package tools: granted to agents; tools of packages that are not installed are removed
    packages: Dict[str, ResolvedPackage] = {}
    for pid, choice in installed.items():
        pkg = catalog.packages[pid]
        grants = choice.grants if choice.grants is not None else pkg.grants
        for target, names in grants.items():
            hits = [ra for ra in agents.values() if ra.kind == "agent" and
                    (target == "*" or ra.department == target or ra.id == target or ra.id.split("#")[0] == target)]
            known = target in catalog.departments or any(f"{d.id}.{a.id}" == target.split("#")[0]
                                                           for d in catalog.departments.values() for a in d.agents)
            if not hits and target != "*" and not known:     # a department this company simply did not install is fine
                warnings.append(f"Package '{pid}' grants tools to '{target}', which does not exist")
            for ra in hits:
                ra.tools += [f"{pid}:{n}" for n in names if f"{pid}:{n}" not in ra.tools]
        packages[pid] = ResolvedPackage(pid, pkg.version, pkg.origin, f"packages/{pid}", pkg.provider,
                                        {**pkg.config, **choice.config}, [t.model_dump() for t in pkg.tools], pkg.env,
                                        pkg.data_policy.model_dump())
    for ra in agents.values():
        dropped = [t for t in ra.tools if t.split(":")[0] in catalog.packages and t.split(":")[0] not in installed]
        if dropped:
            ra.tools = [t for t in ra.tools if t not in dropped]
            warnings.append(f"{ra.id}: {', '.join(dropped)} removed (package not installed)")
    pkg_caps = set(catalog.packages)

    # ---- authority approvers default to the manager; spend limits are numbers checked in code. A defaulted approver
    # is marked: such an agent's approvals belong to its own department (docs/permissions.md → Approvals); one the
    # company or the catalog named keeps it.
    for ra in agents.values():
        if not ra.authority.get("approver"):
            ra.authority["approver"] = ra.reports_to or "owner"
            ra.authority["approver_default"] = True
        elif ra.authority["approver"] not in agents and ra.authority["approver"] != "owner":
            warnings.append(f"{ra.id}: approver '{ra.authority['approver']}' is not installed; approvals go to the owner")
            ra.authority["approver"] = "owner"

    # ---- voice messages: the agents that take them need speech recognition connected
    voice = _resolve_voice(cfg, agents, errors, warnings)

    # ---- connectors
    needed: Dict[str, List[str]] = {}
    for ra in agents.values():
        for cap in ra.needs + [t.split(":")[0] for t in ra.tools if not t.startswith("builtin:")]:
            if cap not in pkg_caps:
                needed.setdefault(cap, []).append(ra.id)
    if voice:
        needed.setdefault(SPEECH, []).extend(voice["agents"])
        if voice.get("answer") == "voice":
            needed.setdefault(TTS, []).extend(voice["agents"])
    connectors: Dict[str, ResolvedConnector] = {}
    for cap, users in sorted(needed.items()):
        choice = cfg.connectors.get(cap)
        if choice is None:                           # a system the company already chose that also does this (BILLZ: sales and stock)
            choice = next((c for c in cfg.connectors.values() if c.mode != "off" and c.use in catalog.connectors
                           and cap in catalog.connectors[c.use].capabilities), None)
        conn_id = choice.use if choice else (pack.connectors.get(cap) if pack else None)
        if not conn_id and cap not in FRONT_CAPS and len(catalog.connectors_for(cap)) == 1:   # only one can: no choice to make
            conn_id = catalog.connectors_for(cap)[0].id
        default = catalog.connectors.get(conn_id or "")
        # no explicit choice: demo data where the default connector has it, otherwise install now and connect later
        mode = choice.mode if choice else ("mock" if default is None else default.first_mode())   # connector.yaml default_mode
        if not conn_id and cap in VOICE_DEFAULTS:
            conn_id, mode = VOICE_DEFAULTS[cap], "real"
        options = ", ".join(c.id for c in catalog.connectors_for(cap)) or "none yet"
        if not conn_id:
            errors.append(f"Capability '{cap}' is needed by {', '.join(sorted(set(users))[:4])}… but no connector is chosen. "
                          f"Add `connectors: {{{cap}: {{use: <id>}}}}`. Options: {options}")
            continue
        conn = catalog.connectors.get(conn_id)
        if mode == "off" and cap == SPEECH:
            warnings.append(f"Speech recognition is switched off: voice messages to {', '.join(voice['agents'][:4])} are "
                            f"answered with a request to type until it is connected")
            continue
        if mode == "off" and cap == TTS:
            warnings.append("Text-to-speech is switched off: voice messages are answered in text until it is connected")
            continue
        if mode == "off":
            warnings.append(f"Capability '{cap}' is switched off: {', '.join(sorted(set(users))[:4])} run without its tools until it is connected")
            for ra in agents.values():
                ra.tools = [t for t in ra.tools if t.split(":")[0] != cap]
                ra.needs = [n for n in ra.needs if n != cap]
            continue
        if conn is None:
            errors.append(f"Connector '{conn_id}' for '{cap}' does not exist in the marketplace")
            continue
        if conn.package and conn.package not in installed:
            errors.append(f"Connector '{conn_id}' comes with package '{conn.package}': run `hrapp add {conn.package}`")
            continue
        if cap not in conn.capabilities:
            errors.append(f"Connector '{conn_id}' does not provide '{cap}'")
            continue
        if mode not in conn.modes:
            errors.append(f"Connector '{conn_id}' has no '{mode}' mode yet (status: {conn.status}). "
                          f"Build it, pick another connector, or set `connectors: {{{cap}: {{use: {conn_id}, mode: off}}}}` to install without it")
        if conn.status == "planned":
            warnings.append(f"Connector '{conn_id}' is only planned; agents that need '{cap}' will run without it")
        own = tools_for(catalog, conn, cap)              # only this capability's tools (one connector can serve several)
        connectors[cap] = ResolvedConnector(cap, conn.id, conn.name, mode, conn.transport, conn.entry, conn.env, conn.status,
                                            [t.model_dump() for t in own], conn.data_policy.model_dump(), conn.package,
                                            catalog.capabilities[cap].fresh_hours if cap in catalog.capabilities else None)
        tool_names = {t.name for t in own}
        optional = {t.name for t in catalog.capabilities[cap].tools if t.optional} if cap in catalog.capabilities else set()
        for ra in agents.values():
            for tool in list(ra.tools):
                kind, _, name = tool.partition(":")
                if kind == cap and name not in tool_names:
                    if name in optional:             # the contract allows a system without it: that agent works without it
                        ra.tools.remove(tool)
                        warnings.append(f"{ra.id}: {tool} is not available with {conn.name}; it works without it")
                    else:
                        errors.append(f"{ra.id}: tool '{tool}' is not offered by connector '{conn_id}'")

    # ---- people and approvals
    owners = [p for p in cfg.people if p.owner]
    if not owners:
        warnings.append("No owner in `people:`; approvals marked 'owner' have nobody to go to")
    for ra in agents.values():
        if ra.status == "none" and ra.kind == "agent":
            warnings.append(f"{ra.id}: no code exists yet for this role (status: none); it runs on its prompt and tools only")
    for dept_id, tog in toggles.items():
        if tog.enabled and dept_id not in license_off and not any(ra.department == dept_id for ra in agents.values()):
            warnings.append(f"Department '{dept_id}' is on but every agent in it is off")

    departments = {}
    for dept in catalog.departments.values():
        if not toggles[dept.id].enabled or dept.id in license_off:
            continue
        departments[dept.id] = ResolvedDepartment(dept.id, text_of(dept.name, lang), dept.color, dept.category, dept.readiness,
                                                  toggles[dept.id].telegram_chat,
                                                  [a for a in agents if agents[a].department == dept.id],
                                                  dict(toggles[dept.id].settings))

    fronts = _resolve_fronts(cfg, agents, errors, warnings)
    _check_groups(cfg, agents, departments, fronts, errors, warnings)
    _check_features(cfg, catalog, installed, warnings)
    _check_branches(cfg, errors, warnings)
    _check_roles(cfg, catalog, installed, agents, departments, warnings)
    web_url = cfg.web.public_url.strip()
    if web_url and not PUBLIC_URL.match(web_url):
        errors.append("web: public_url must be the HTTPS address of the web pages, like https://admin.client.uz")
    for fid, fr in fronts.items():
        if fr.get("type") == "api" and int(fr.get("port") or 0) == cfg.web.port:
            errors.append(f"Front '{fid}' and the web pages both use port {cfg.web.port}: give one of them another port")

    return Plan(company=cfg.company.model_dump(), language=lang, pack=cfg.company.industry_pack, executive=cfg.executive.provider,
                departments=departments, agents=agents, connectors=connectors, packages=packages, people=[p.model_dump() for p in cfg.people],
                roles={rid: r.model_dump() for rid, r in cfg.roles.items()},
                llm=cfg.llm.model_dump(), channels=cfg.channels.model_dump(), fronts=fronts, disabled=disabled,
                errors=errors, warnings=_dedupe(warnings), voice=voice, license=dict(license_info or {}),
                backup=cfg.backup.model_dump(), conversations=cfg.conversations.model_dump(),
                retention=cfg.retention.model_dump(), approvals=cfg.approvals.model_dump(),
                privacy=cfg.privacy.model_dump())


def _license_warnings(info: dict, warnings: List[str]) -> None:
    state = info.get("state")
    if state == "missing":
        warnings.append("No license yet: the company does not start until one is installed (docs/licenses.md)")
    elif state == "invalid":
        warnings.append(f"The license cannot be used ({info.get('error')}): the company does not start (docs/licenses.md)")
    elif state == "ended":
        warnings.append(f"The license ended on {info['valid_until']}: the company is stopped until it is renewed")
    elif state == "grace":
        warnings.append(f"The license ended on {info['valid_until']}: the company stops on {info['stops_on']} unless it is renewed")
    elif state == "valid" and info.get("days_left", 99) < 7:
        warnings.append(f"The license ends on {info['valid_until']} ({info['days_left']} days)")


FRONT_ID = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
ENV_NAME = re.compile(r"^[A-Z_][A-Z0-9_]*$")
PUBLIC_URL = re.compile(r"^https://[A-Za-z0-9.-]+\.[A-Za-z]{2,63}(:\d{2,5})?/?$")
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def _find_agents(agents: Dict[str, "ResolvedAgent"], who: str) -> List[str]:
    """Agents a front's `entry` / `reach` or a person's `can_ask` item names (hrapp/who.py has the rules)."""
    from .who import find_agents
    return find_agents(agents, who)


def _head(agents: Dict[str, "ResolvedAgent"], dept_agents: List[str]) -> str:
    """Of a department's agents, the one whose manager is outside the department (its head)."""
    return next((a for a in dept_agents if not str(agents[a].reports_to or "").startswith(agents[a].department + ".")), dept_agents[0])


def _resolve_fronts(cfg: CompanyConfig, agents: Dict[str, "ResolvedAgent"], errors: List[str], warnings: List[str]) -> Dict[str, dict]:
    """The doors into the company. The main bot (channels.telegram_bot_env) is the front "main"; `fronts:` adds more.
    Entries and reach become agent ids here, so the runtime never guesses."""
    from .schema import Front
    specs = dict(cfg.fronts)
    if "main" not in specs:
        specs = {"main": Front(label="Main bot", token_env=cfg.channels.telegram_bot_env), **specs}
    default_entry = COO_ID if COO_ID in agents else (CEO_ID if CEO_ID in agents else next(iter(agents), None))
    out: Dict[str, dict] = {}
    secrets_seen: Dict[str, str] = {}
    ports_seen: Dict[tuple, str] = {}
    for fid, fr in specs.items():
        if not FRONT_ID.match(fid):
            errors.append(f"Front '{fid}': the name must be lowercase letters, digits or '-', starting with a letter")
            continue
        var = fr.token_env if fr.type == "telegram" else fr.key_env
        var = var or f"{fid.upper().replace('-', '_')}_{'BOT_TOKEN' if fr.type == 'telegram' else 'API_KEY'}"
        if not ENV_NAME.match(var):
            errors.append(f"Front '{fid}': '{var}' is not a valid .env variable name")
        elif var in secrets_seen:
            errors.append(f"Fronts '{secrets_seen[var]}' and '{fid}' use the same {var}: one bot or key can only be one front")
        secrets_seen.setdefault(var, fid)
        if fr.type == "api":
            if not 1024 <= fr.port <= 65535:
                errors.append(f"Front '{fid}': port {fr.port} must be between 1024 and 65535")
            elif (fr.host, fr.port) in ports_seen:
                errors.append(f"Fronts '{ports_seen[(fr.host, fr.port)]}' and '{fid}' both listen on {fr.host}:{fr.port}")
            ports_seen.setdefault((fr.host, fr.port), fid)
            public = fr.public_url.strip()
            if public and not PUBLIC_URL.match(public):
                errors.append(f"Front '{fid}': public_url must be the HTTPS address the app uses, like https://api.client.uz")
            if fr.host not in LOCAL_HOSTS and not public:      # never plain HTTP to other machines: keys and words in clear
                errors.append(f"Front '{fid}' would listen on {fr.host} in plain HTTP. Keep host 127.0.0.1 and make it public "
                              f"over HTTPS (./bin/hrapp front public {fid} --domain …), or set public_url to the HTTPS "
                              f"address of your own proxy in front of it")
            if fr.access == "owner" and not fr.as_owner:
                errors.append(f"Front '{fid}' is for the owner only, but as_owner is off: its app could act for nobody")
            if not everyone(fr.acts_for):
                listed = [{"name": p.name, "telegram_id": p.telegram_id} for p in cfg.people]
                for name in people_items(fr.acts_for):
                    if not any(person_in([name], p) for p in listed):
                        warnings.append(f"Front '{fid}': acts_for '{name}' is not in people: its app cannot act for them")
        elif fr.acts_for or fr.as_owner or fr.approvals or fr.public_url:
            errors.append(f"Front '{fid}': acts_for, as_owner, approvals and public_url are for API fronts only")
        entry = default_entry
        if fr.entry:
            found = _find_agents(agents, fr.entry)
            depts = {agents[a].department for a in found}
            if not found:
                errors.append(f"Front '{fid}': entry '{fr.entry}' is not an installed department, agent or persona")
                continue
            if len(found) > 1 and len(depts) > 1:
                errors.append(f"Front '{fid}': entry '{fr.entry}' matches several agents: {', '.join(found[:6])}")
                continue
            entry = found[0] if len(found) == 1 else _head(agents, found)
        if entry is None:
            continue
        reach: List[str] = ["*"]
        if fr.reach != "*":
            reach = []
            for item in fr.reach:
                found = _find_agents(agents, item)
                if not found:
                    errors.append(f"Front '{fid}': reach '{item}' is not an installed department, agent or persona")
                reach += [a for a in found if a not in reach]
            if entry not in reach:
                reach.insert(0, entry)
        customers = None
        if fr.customers:
            found = _find_agents(agents, fr.customers)
            if fr.type != "telegram":
                errors.append(f"Front '{fid}': customers is for Telegram fronts only (an API front's app asks as itself)")
            elif fr.access == "owner":
                errors.append(f"Front '{fid}' is for the owner only: it cannot also answer customers")
            elif not found:
                errors.append(f"Front '{fid}': customers '{fr.customers}' is not an installed department, agent or persona")
            else:
                customers = found[0] if len(found) == 1 else _head(agents, found)
                if reach != ["*"] and customers not in reach:
                    reach.append(customers)
        if fr.access == "owner" and not any(p.owner for p in cfg.people):
            warnings.append(f"Front '{fid}' is for the owner only, but no owner is linked yet")
        label = fr.label or ("Main bot" if fid == "main" else fid)
        item = {"id": fid, "type": fr.type, "label": label, "entry": entry, "reach": reach, "access": fr.access,
                "concurrency": fr.concurrency}
        if fr.type == "telegram":
            item["token_env"] = var
            if not fr.bubbles:
                item["bubbles"] = False
            if fr.candidates:
                if "hr.recruiter" not in agents:
                    errors.append(f"Front '{fid}': candidates needs the HR department (its recruiter) installed")
                item["candidates"] = True
            if customers:
                item["customers"] = customers
        else:
            if fr.candidates:
                errors.append(f"Front '{fid}': candidates is for Telegram fronts only")
            item.update({"key_env": var, "host": fr.host, "port": fr.port, "public_url": fr.public_url.strip().rstrip("/"),
                         "acts_for": "*" if everyone(fr.acts_for) else people_items(fr.acts_for),
                         "as_owner": fr.as_owner, "approvals": fr.approvals})
        out[fid] = item
    for p in cfg.people:
        for fid in p.fronts or []:
            if fid not in specs:
                errors.append(f"{p.name}: front '{fid}' in `fronts` does not exist")
    _check_people(cfg, agents, warnings)
    return out


def _check_groups(cfg: CompanyConfig, agents: Dict[str, "ResolvedAgent"], departments: Dict[str, "ResolvedDepartment"],
                  fronts: Dict[str, dict], errors: List[str], warnings: List[str]) -> None:
    """company.yaml `groups:` (docs/fronts.md → Groups). One entry per bot and chat. What a department switched off
    later, or a bot removed, leaves behind is pointed out, never a reason for the company not to start: that group is
    silent until it is given another department (the runtime checks again on every message)."""
    seen = set()
    for g in cfg.groups:
        name = f"Group '{g.title or g.chat}' ({g.chat})"
        if (g.front, g.chat) in seen:
            errors.append(f"{name} is listed twice for the bot '{g.front}': keep one entry")
            continue
        seen.add((g.front, g.chat))
        front = fronts.get(g.front)
        if front is None or front.get("type") != "telegram":
            warnings.append(f"{name}: '{g.front}' is not one of the company's Telegram bots; the group is ignored")
            continue
        if g.status != "approved":
            continue
        if g.department not in departments:
            warnings.append(f"{name}: department '{g.department}' is not installed; the bot stays silent there until "
                            f"the group is given another one (the Groups page, or ./bin/hrapp groups approve)")
            continue
        answers = g.agent if g.agent in agents else _head(agents, departments[g.department].agents) \
            if departments[g.department].agents else None
        if g.agent and g.agent not in agents:
            warnings.append(f"{name}: agent '{g.agent}' is not installed; the head of {g.department} answers there")
        reach = front.get("reach") or ["*"]
        if answers is None or ("*" not in reach and answers not in reach):
            warnings.append(f"{name}: the bot '{g.front}' does not reach {g.department}; it stays silent there")


def _check_branches(cfg: CompanyConfig, errors: List[str], warnings: List[str]) -> None:
    """company.yaml `branches:` (docs/staff.md): one entry per id (the staff list names a branch by it); two branches
    with the same name, or a name in `company.locations` given another id, are pointed out. Each entry's own fields
    (id, position, radius 10–1000 m) are checked by schema.Branch."""
    ids, names = set(), {}
    for b in cfg.branches:
        if b.id in ids:
            errors.append(f"Branch '{b.id}' is listed twice in branches: keep one entry")
        ids.add(b.id)
        key = slug(b.name, "")
        if key in names:
            warnings.append(f"Branches '{names[key]}' and '{b.id}' have the same name '{b.name}': rename one")
        names[key] = b.id
    for name in cfg.company.locations:
        key = slug(name, "")
        if key in names and names[key] != key:
            warnings.append(f"Location '{name}' is also branch '{names[key]}' (another id): the staff page lists it once")


def _check_roles(cfg: CompanyConfig, catalog: Catalog, installed: dict, agents: Dict[str, "ResolvedAgent"],
                 departments: Dict[str, "ResolvedDepartment"], warnings: List[str]) -> None:
    """company.yaml `roles:` (docs/permissions.md → Roles): what a role names that the company does not have — an agent
    or department not installed, approvals of a department not installed, a feature no installed package offers — is
    pointed out and ignored (like a person's can_ask), never a reason for the company not to start; so is a role a
    person holds that is not defined."""
    from .who import unknown
    offered = {name for pid in installed for name in catalog.packages[pid].features}
    for rid, role in cfg.roles.items():
        for item in unknown(agents, role.can_ask):
            warnings.append(f"Role '{rid}': can_ask '{item}' is not an installed department, agent or persona (ignored)")
        bases = {a.split("#", 1)[0] for a in agents}
        for dept in ([] if everyone(role.approver_for) else
                     [role.approver_for] if isinstance(role.approver_for, str) else role.approver_for):
            if dept not in departments and dept not in bases:          # a department, or one agent ("marketing.ads")
                warnings.append(f"Role '{rid}': approver_for '{dept}' is not an installed department or agent (ignored)")
        for name in role.features:
            if name in offered:
                continue
            owners = sorted(pid for pid, p in catalog.packages.items() if name in p.features)
            warnings.append(f"Role '{rid}': the feature '{name}' "
                            + (f"comes with the package {owners[0]}, which is not installed (./bin/hrapp add {owners[0]})"
                               if owners else "is not offered by any package") + "; it does nothing yet")
    for p in cfg.people:
        for rid in p.roles:
            if rid not in cfg.roles:
                warnings.append(f"{p.name}: role '{rid}' is not in `roles:` (ignored)")


def _check_features(cfg: CompanyConfig, catalog: Catalog, installed: dict, warnings: List[str]) -> None:
    """A group's feature (`features:`, what a package's chat commands do there) that no installed package offers does
    nothing: pointed out, with the package that would bring it."""
    from .groups import feature_on
    offered = {name for pid in installed for name in catalog.packages[pid].features}
    for g in cfg.groups:
        for name in g.features:
            if name in offered or feature_on({"features": g.features}, name) is None:
                continue
            owners = sorted(pid for pid, p in catalog.packages.items() if name in p.features)
            warnings.append(f"Group '{g.title or g.chat}' ({g.chat}): the feature '{name}' "
                            + (f"comes with the package {owners[0]}, which is not installed (./bin/hrapp add {owners[0]})"
                               if owners else "is not offered by any package") + "; it does nothing there")


def voice_systems(data: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """The voice systems a company uses without naming them (VOICE_DEFAULTS), as company.yaml `connectors:` entries:
    speech recognition while voice is on, text to speech while answers are spoken too. For the pages that list and
    switch a company's systems (Connections, the setup), so these show like the ones it named."""
    voice = data.get("voice") or {}
    if not voice.get("agents", "*"):
        return {}
    named = data.get("connectors") or {}
    caps = [SPEECH] + ([TTS] if voice.get("answer", "voice") == "voice" else [])
    return {cap: {"use": VOICE_DEFAULTS[cap], "mode": "real"} for cap in caps if cap not in named}


def _resolve_voice(cfg: CompanyConfig, agents: Dict[str, "ResolvedAgent"], errors: List[str], warnings: List[str]) -> dict:
    """`voice:` for the runtime: the agents that take voice messages as agent ids, in the order company.yaml gives them
    (the first one a person may ask takes voice nobody was named in). {} = voice is off."""
    from .who import everyone, find_agents, items
    v = cfg.voice
    if not 5 <= v.max_seconds <= 1800:
        errors.append(f"voice.max_seconds is {v.max_seconds}: it must be between 5 and 1800")
    if not 100 <= v.answer_max_chars <= 5000:
        errors.append(f"voice.answer_max_chars is {v.answer_max_chars}: it must be between 100 and 5000")
    ids: List[str] = []
    for item in (["*"] if everyone(v.agents) else items(v.agents)):
        found = [a for a in agents if agents[a].kind == "agent"] if item == "*" else find_agents(agents, item)
        if not found:
            warnings.append(f"voice: '{item}' is not an installed department, agent or persona (ignored)")
        ids += [a for a in found if a not in ids and agents[a].kind == "agent"]
    if not ids:
        return {}
    long_terms = [t for t in v.terms if len(t) > 50 or len(t.split()) > 5]
    if long_terms:
        warnings.append(f"voice.terms: {', '.join(long_terms[:3])} … are too long to help the transcription "
                        f"(at most 50 characters and 5 words each)")
    return {"agents": ids, "language": v.language, "terms": [t.strip() for t in v.terms if t.strip()],
            "max_seconds": v.max_seconds, "show_transcript": v.show_transcript, "answer": v.answer,
            "answer_max_chars": v.answer_max_chars, "speaker": (v.speaker or "").strip() or None}


def _check_people(cfg: CompanyConfig, agents: Dict[str, "ResolvedAgent"], warnings: List[str]) -> None:
    """Whom each person may ask: unknown names are ignored (a department switched off later must not stop the company),
    and anyone with no `can_ask` can ask everyone, so both are pointed out."""
    from .who import unknown
    for p in cfg.people:
        if p.owner:
            continue
        if p.can_ask is None and p.roles:
            continue                                  # their roles say whom they may ask (hrapp/roles.py)
        if p.can_ask is None:
            warnings.append(f"{p.name}: no `can_ask`, so they can ask every agent; set it: "
                            f"./bin/hrapp people set \"{p.name}\" --can-ask <departments> (or all)")
            continue
        for item in unknown(agents, p.can_ask):
            warnings.append(f"{p.name}: can_ask '{item}' is not an installed department, agent or persona (ignored)")


def _resolve_agent(a: AgentDef, dept_id: str, full: str, ov: Optional[AgentOverride], tog: DepartmentToggle,
                   base_values: Dict[str, str], lang: str, copy: Optional[str]) -> ResolvedAgent:
    persona = (ov.persona if ov and ov.persona else a.persona)
    values = dict(base_values)
    values.update({"persona": persona or text_of(a.name, lang), "copy": copy or "", "department": dept_id})
    prompt = _render(text_of(a.prompt, lang), values)
    if ov and ov.prompt_extra:
        prompt += "\n\n" + _render(text_of(ov.prompt_extra, lang), values)
    if copy:
        prompt += f"\n\n(You are the copy responsible for: {copy}.)"
    model = (ov.model if ov and ov.model else a.model) or TIER_MODELS[a.tier]
    if a.kind == "job":
        model = None
    usage = a.usage.model_dump() if a.usage else TIER_USAGE.get(a.tier)
    authority: Authority = ov.authority if ov and ov.authority else a.authority
    schedules: List[Schedule] = ov.schedules if ov and ov.schedules is not None else a.schedules
    return ResolvedAgent(
        id=full, department=dept_id, name=text_of(a.name, lang), persona=persona, role=_render(text_of(a.role, lang), values),
        reports_to=None, kind=a.kind, tier=a.tier, model=model, prompt=prompt, tools=list(a.tools), needs=list(a.needs),
        authority=authority.model_dump(), schedules=[{"cron": s.cron, "task": _render(text_of(s.task, lang), values)} for s in schedules],
        telegram_chat=(ov.telegram_chat if ov and ov.telegram_chat else tog.telegram_chat), status=a.status, sources=list(a.sources),
        monthly_cost_usd=round(monthly_cost(model, usage) if usage else 0.0, 2), routed=a.routed)


LEGAL_TOOLS = ("legal:search_law", "legal:get_article", "legal:law_updates")


def _answers_from(ra: ResolvedAgent, explicit: Optional[str], warnings: List[str]) -> None:
    """What an agent's answers may come from (docs/decisions/014): `company` (its tools, documents, conversation),
    `law` (+ the official law) or `web` (+ the internet). Without a setting, what its tools already give. A setting
    takes away the tools beyond it (a warning names them) and gives what it adds."""
    derived = ("web" if any(t in WEB_TOOLS for t in ra.tools)
               else "law" if any(t.startswith("legal:") for t in ra.tools) else "company")
    policy = explicit or derived
    if explicit:
        drop = [t for t in ra.tools if (t in WEB_TOOLS and policy != "web") or (t.startswith("legal:") and policy == "company")]
        add = [t for t in (WEB_TOOLS if policy == "web" else LEGAL_TOOLS if policy == "law" else ()) if t not in ra.tools]
        ra.tools = [t for t in ra.tools if t not in drop] + add
        if drop:
            warnings.append(f"{ra.id.split('#')[0]}: answers from {policy} only, so it works without {', '.join(drop)}")
    ra.answers_from = policy


def _manager(a: AgentDef, dept, local_of, agents, warnings, full) -> Optional[str]:
    """Walk up the catalog reporting line until an installed agent is found."""
    if full in (CEO_ID, COO_ID):
        return None
    installed = local_of.get(dept.id, {})
    by_id = {x.id: x for x in dept.agents}
    head = next((x for x in dept.agents if x.id == "head"), None)
    step = a.reports_to if a.reports_to is not None else ("head" if head is not None and a.id != "head" else None)
    seen = set()
    while step and step not in seen:
        seen.add(step)
        if "." in step:  # cross-department manager, e.g. "leadership.coo"
            return step if step in agents else COO_ID
        if step in installed:
            return installed[step][0]
        warnings.append(f"{full}: its manager '{dept.id}.{step}' is switched off; reporting one level up")
        nxt = by_id.get(step)
        step = (nxt.reports_to if nxt and nxt.reports_to is not None else ("head" if step != "head" and head else None))
    return COO_ID if COO_ID in agents else None


def version_ok(version: str, spec: str) -> bool:
    """Tiny version check for package `core:` specs: ">=0.1", "<2", ">=0.1,<1" or "*"."""
    def t(v: str):
        return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)
    for part in [p.strip() for p in spec.split(",") if p.strip() and p.strip() != "*"]:
        op = re.match(r"(>=|<=|==|>|<)?", part).group(1) or "=="
        a, b = t(version), t(part[len(op):] if part.startswith(op) else part)
        if not {">=": a >= b, "<=": a <= b, ">": a > b, "<": a < b, "==": a[:len(b)] == b}[op]:
            return False
    return True


def _slug(s: str) -> str:
    return slug(s, "x")


def _dedupe(items: List[str]) -> List[str]:
    out, seen = [], set()
    for i in items:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def builtin_tool_names() -> List[str]:
    return sorted(BUILTIN_TOOLS)
