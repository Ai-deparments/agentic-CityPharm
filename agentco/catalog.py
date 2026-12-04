"""Load the marketplace (everything that can be installed) from YAML files.

Capability contracts (capabilities/*.yaml) fix the questions every connector of a capability answers: a connector
lists contract tools by name, and each capability gets only its own tools (tools_for), so one connector (BILLZ) can
serve sales and stock while another company takes stock from a different one (MoySklad). docs/integrations.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml

from .schema import AgentDef, CapabilityDef, ConnectorDef, ConnectorTool, DepartmentDef, PackageDef, PackDef

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MARKETPLACE = REPO_ROOT / "marketplace"

BUILTIN_TOOLS = {
    "delegate": ("Give a task to one of your direct reports and get their result. Several delegations in one reply "
                 "work at the same time"),
    "report": "Send a short report to your manager",
    "request_approval": ("Ask a person to approve what only people may allow: spending the company's money, a commitment. "
                         "Not for tools: a tool that changes something asks for approval by itself, and making images or "
                         "videos runs within limits the platform checks. A tool you lack: delegate to the report whose "
                         "team reads it. Once approved, you are told so and do it."),
    "notify": "Send a message to a person or a department Telegram group",
    "remember": "Save a fact to the company memory",
    "recall": "Search the company memory: notes someone once said, each with its date (never a source for a number)",
    "schedule_followup": "Create a reminder or a follow-up for a date and time",
    "explore": ("Read data from one of your connected systems that your other tools do not give (only reading: nothing "
                "can be changed). First call it with only `capability` to see what can be read there, then with "
                "`endpoint` and `params`. Use your other tools first; ask for few rows (filters, dates, limits)."),
    # model-side tools: the model searches and reads the web itself (API server tools / Claude Code), always with sources
    "web_search": "Search the internet; every result comes with its source link",
    "web_fetch": "Read a web page (one found by search or given in the conversation)",
}
WEB_TOOLS = ("builtin:web_search", "builtin:web_fetch")


class CatalogError(ValueError):
    pass


# LibYAML's safe loader when PyYAML has it: the same data, a few times faster (the catalog is read on every page that
# shows departments or roles, and the Marketing department made it much larger); the pure-Python one otherwise.
_SAFE_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        data = yaml.load(f, Loader=_SAFE_LOADER) or {}
    if not isinstance(data, dict):
        raise CatalogError(f"{path}: expected a mapping at the top level")
    return data


@dataclass
class Catalog:
    departments: Dict[str, DepartmentDef] = field(default_factory=dict)
    connectors: Dict[str, ConnectorDef] = field(default_factory=dict)
    packs: Dict[str, PackDef] = field(default_factory=dict)
    packages: Dict[str, PackageDef] = field(default_factory=dict)
    capabilities: Dict[str, CapabilityDef] = field(default_factory=dict)   # the contracts
    root: Path = DEFAULT_MARKETPLACE

    def agent(self, full_id: str) -> AgentDef:
        dept, _, local = full_id.partition(".")
        for a in self.departments[dept].agents:
            if a.id == local:
                return a
        raise KeyError(full_id)

    def connectors_for(self, capability: str):
        return [c for c in self.connectors.values() if capability in c.capabilities]

    def stats(self) -> dict:
        agents = [a for d in self.departments.values() for a in d.agents]
        by_status: Dict[str, int] = {}
        for a in agents:
            by_status[a.status] = by_status.get(a.status, 0) + 1
        return {"departments": len(self.departments), "agents": len(agents), "connectors": len(self.connectors),
                "packs": len(self.packs), "packages": len(self.packages), "agents_by_status": by_status}


def package_dirs(root: Path, company_dir: Optional[Path] = None) -> List[Tuple[Path, str]]:
    """Where packages come from: the platform marketplace, then the company's own private repository."""
    out = [(d, "platform") for d in sorted((Path(root) / "packages").glob("*/package.yaml"))]
    if company_dir is not None:
        out += [(d, "client") for d in sorted((Path(company_dir) / "packages").glob("*/package.yaml"))]
    return [(f.parent, origin) for f, origin in out]


def load_catalog(root: Path = DEFAULT_MARKETPLACE, company_dir: Optional[Path] = None) -> Catalog:
    """The marketplace, plus every package (platform packages, and the company's own when company_dir is given).
    A package may ship departments/, connectors/ and packs/ folders; they join the catalog tagged with the package id."""
    root = Path(root)
    cat = Catalog(root=root)
    _load_tree(cat, root, None)
    for pkg_dir, origin in package_dirs(root, company_dir):
        f = pkg_dir / "package.yaml"
        try:
            pkg = PackageDef(**{**_load_yaml(f), "path": str(pkg_dir), "origin": origin})
        except Exception as exc:  # noqa: BLE001
            raise CatalogError(f"{f}: {exc}") from exc
        if pkg.id != pkg_dir.name:
            raise CatalogError(f"{f}: id '{pkg.id}' must match its folder name")
        if pkg.id in cat.packages:
            raise CatalogError(f"{f}: package '{pkg.id}' already exists in {cat.packages[pkg.id].path}; pick another id")
        if pkg.id in cat.departments or pkg.id in cat.connectors or pkg.id == "builtin":
            raise CatalogError(f"{f}: package id '{pkg.id}' clashes with a department, connector or 'builtin'")
        cat.packages[pkg.id] = pkg
        _load_tree(cat, pkg_dir, pkg.id)
    _apply_contracts(cat)
    _check_references(cat)
    return cat


def tools_for(cat: Catalog, conn: ConnectorDef, cap: str) -> List[ConnectorTool]:
    """A connector's tools for one capability: the tools of that capability's contract it implements, plus its own
    extra tools (in no contract), which belong to every capability it provides."""
    contracted = {t.name for c in conn.capabilities if c in cat.capabilities for t in cat.capabilities[c].tools}
    mine = {t.name for t in cat.capabilities[cap].tools} if cap in cat.capabilities else set()
    return [t for t in conn.tools if isinstance(t, ConnectorTool) and (t.name in mine or t.name not in contracted)]


def _apply_contracts(cat: Catalog) -> None:
    """A tool a connector names (or defines) that its capabilities' contract has is taken from the contract, so every
    connector of a capability is asked the same way."""
    problems = []
    for conn in cat.connectors.values():
        contract = {t.name: t for c in conn.capabilities if c in cat.capabilities for t in cat.capabilities[c].tools}
        tools: List[ConnectorTool] = []
        for t in conn.tools:
            name = t if isinstance(t, str) else t.name
            if name in contract:
                spec = contract[name].model_dump(include=set(ConnectorTool.model_fields))
                tools.append(ConnectorTool(**spec))
            elif isinstance(t, str):
                problems.append(f"connector {conn.id}: tool '{t}' is in no contract of {', '.join(conn.capabilities)}")
            else:
                tools.append(t)
        conn.tools = tools
        for var in sorted(set(conn.env_help) - set(conn.keys())):              # help for a key it does not use
            problems.append(f"connector {conn.id}: env_help names '{var}', which is not in its env or env_optional")
    if problems:
        raise CatalogError("Catalog has broken references:\n  " + "\n  ".join(problems))


def _load_tree(cat: Catalog, root: Path, package: Optional[str]) -> None:
    for dept_file in sorted((root / "departments").glob("*/department.yaml")):
        data = _load_yaml(dept_file)
        try:
            dept = DepartmentDef(**data)
        except Exception as exc:  # noqa: BLE001 — surface the file that is wrong
            raise CatalogError(f"{dept_file}: {exc}") from exc
        agents = []
        for agent_file in sorted((dept_file.parent / "agents").glob("*.yaml")):
            try:
                agents.append(AgentDef(**_load_yaml(agent_file)))
            except Exception as exc:  # noqa: BLE001
                raise CatalogError(f"{agent_file}: {exc}") from exc
        agents.sort(key=lambda a: (a.order, a.id))
        ids = [a.id for a in agents]
        if len(ids) != len(set(ids)):
            raise CatalogError(f"{dept_file.parent}: duplicate agent ids")
        if dept.id != dept_file.parent.name:
            raise CatalogError(f"{dept_file}: id '{dept.id}' must match its folder name")
        if dept.id in cat.departments:
            raise CatalogError(f"{dept_file}: department '{dept.id}' already exists")
        dept.agents = agents
        dept.package = package
        cat.departments[dept.id] = dept
    for conn_file in sorted((root / "connectors").glob("*/connector.yaml")):
        try:
            c = ConnectorDef(**_load_yaml(conn_file))
        except Exception as exc:  # noqa: BLE001
            raise CatalogError(f"{conn_file}: {exc}") from exc
        if c.id in cat.connectors:
            raise CatalogError(f"{conn_file}: connector '{c.id}' already exists")
        c.package = package
        cat.connectors[c.id] = c
    for cap_file in sorted((root / "capabilities").glob("*.yaml")):
        try:
            cap = CapabilityDef(**_load_yaml(cap_file))
        except Exception as exc:  # noqa: BLE001
            raise CatalogError(f"{cap_file}: {exc}") from exc
        if cap.id != cap_file.stem:
            raise CatalogError(f"{cap_file}: id '{cap.id}' must match its file name")
        cat.capabilities[cap.id] = cap
    for pack_file in sorted((root / "packs").glob("*.yaml"), key=lambda f: (f.stem == "general", f.name)):   # "none of these" last
        try:
            p = PackDef(**_load_yaml(pack_file))
        except Exception as exc:  # noqa: BLE001
            raise CatalogError(f"{pack_file}: {exc}") from exc
        cat.packs[p.id] = p


def _check_references(cat: Catalog) -> None:
    """Catch broken catalog links early: unknown managers, tools or capabilities."""
    caps = {cap for c in cat.connectors.values() for cap in c.capabilities} | set(cat.packages)
    tools_by_cap: Dict[str, set] = {}
    for c in cat.connectors.values():
        for cap in c.capabilities:
            tools_by_cap.setdefault(cap, set()).update(t.name for t in tools_for(cat, c, cap))
    for pkg in cat.packages.values():          # package tools are called "<package>:<tool>"
        tools_by_cap[pkg.id] = {t.name for t in pkg.tools}
    problems = []
    owned = [(f"connector {c.id}", t) for c in cat.connectors.values() for t in c.tools]
    owned += [(f"package {pkg.id}", t) for pkg in cat.packages.values() for t in pkg.tools]
    for owner, tool in owned:                  # a comma in an unquoted YAML description splits it into junk keys
        for prop, spec in ((tool.input_schema or {}).get("properties") or {}).items():
            if not isinstance(spec, dict) or any(v is None for v in spec.values()):
                problems.append(f"{owner}: tool '{tool.name}' input '{prop}' is malformed (quote its description)")
    for pkg in cat.packages.values():
        for req in pkg.requires:
            if req not in cat.packages:
                problems.append(f"package {pkg.id}: requires unknown package '{req}'")
        for target, names in pkg.grants.items():
            for n in names:
                if n not in tools_by_cap[pkg.id]:
                    problems.append(f"package {pkg.id}: grants '{n}' to {target} but has no such tool")
    for d in cat.departments.values():
        local = {a.id for a in d.agents}
        for a in d.agents:
            if a.reports_to and a.reports_to not in local and "." not in a.reports_to:
                problems.append(f"{d.id}.{a.id}: reports_to '{a.reports_to}' is not an agent in {d.id}")
            for need in a.needs:
                if need not in caps:
                    problems.append(f"{d.id}.{a.id}: needs '{need}' but no connector provides it")
            for tool in a.tools:
                kind, _, name = tool.partition(":")
                if kind == "builtin":
                    if name not in BUILTIN_TOOLS:
                        problems.append(f"{d.id}.{a.id}: unknown builtin tool '{name}'")
                elif kind not in caps:
                    problems.append(f"{d.id}.{a.id}: tool '{tool}' uses capability '{kind}' that no connector provides")
                elif name not in tools_by_cap.get(kind, set()):
                    problems.append(f"{d.id}.{a.id}: no connector for '{kind}' has a tool '{name}'")
    for p in cat.packs.values():
        for dept in p.departments:
            if dept not in cat.departments:
                problems.append(f"pack {p.id}: unknown department '{dept}'")
        for pid in p.packages:
            if pid not in cat.packages:
                problems.append(f"pack {p.id}: unknown package '{pid}'")
        for cap, conn in p.connectors.items():
            if conn not in cat.connectors:
                problems.append(f"pack {p.id}: unknown connector '{conn}' for '{cap}'")
            elif cap not in cat.connectors[conn].capabilities:
                problems.append(f"pack {p.id}: connector '{conn}' does not provide '{cap}'")
    if problems:
        raise CatalogError("Catalog has broken references:\n  " + "\n  ".join(problems))
