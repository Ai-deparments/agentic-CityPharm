"""The Departments page (docs/departments.md): which departments and AI staff the company runs, switched on and off on
a page. A company may start with a few and add more later; what it does not use is switched off, which also saves its
Claude usage.

The page shows every department of the catalog with its agents: what company.yaml switches on, what actually runs (the
plan with the license applied), what each would cost to run (the plan's estimate of Claude usage) and what an agent
needs (a system: sales, stock …). Changes are collected on the page and applied together, the way `agentco add` and
`agentco remove` make them, under the company.yaml lock. They are refused when the plan would get a new error (a bot
that answers through an agent being switched off, for example). Then the running company restarts. Switching off is
always possible; switching on what the license does not cover stays off until a new license is installed, and the page
says so, with whom to ask.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from agentco import licensing
from agentco.catalog import DEFAULT_MARKETPLACE, load_catalog
from agentco.switch import ManageError, add, locked, read_company, remove, write_company
from agentco.resolver import Plan, resolve
from agentco.schema import CompanyConfig, text_of
from agentco.setup_text import capability, text
from .data import Data, DataError


class Org:
    def __init__(self, company_dir: Path, marketplace: Path = DEFAULT_MARKETPLACE,
                 restart: Optional[Callable[[Path], bool]] = None):
        self.company_dir = Path(company_dir)
        self.marketplace = Path(marketplace)
        self.restart = restart or Data._restart

    def _plans(self, data: Dict[str, Any]):
        """(catalog, license summary, contact, the plan company.yaml asks for, the plan that runs under the license,
        the plan with every department on: what each agent would be if its department were switched on)."""
        cat = load_catalog(self.marketplace, company_dir=self.company_dir)
        company_id = str((data.get("company") or {}).get("id") or "")
        lic, info = licensing.for_company(self.company_dir, company_id)
        wanted = resolve(cat, CompanyConfig(**data))
        running = resolve(cat, CompanyConfig(**data), license=lic, license_info=info) if (lic is not None or info) else wanted
        everything = dict(data)
        everything["departments"] = {}
        for dept_id in cat.departments:
            own = (data.get("departments") or {}).get(dept_id)
            entry = dict(own) if isinstance(own, dict) else {}
            entry["enabled"] = True
            everything["departments"][dept_id] = entry
        whole = resolve(cat, CompanyConfig(**everything))
        return cat, lic, info, wanted, running, whole

    @staticmethod
    def _copies(plan: Plan, base: str) -> List[str]:
        return [a for a in plan.agents if a == base or a.startswith(base + "#")]

    # ---------------------------------------------------------------- the page
    def overview(self, lang: str) -> Dict[str, Any]:
        data = read_company(self.company_dir / "company.yaml")[1]
        cat, lic, info, wanted, running, whole = self._plans(data)
        systems = {cap: c.mode for cap, c in wanted.connectors.items()}
        departments = []
        # CATALOG_DEPARTMENTS (the company's settings, a comma list): the only departments this company's catalog shows,
        # the always-installed ones besides (City Pharm: taminot,hr,kamera — the owner, 2026-12-04); empty = every one
        from agentco.config.settings import company_setting
        only = {x.strip() for x in company_setting("CATALOG_DEPARTMENTS").split(",") if x.strip()}
        hidden = {d.id for d in cat.departments.values() if not d.always_on and d.id not in only} if only else set()
        for dept in sorted(cat.departments.values(), key=lambda d: (d.number, d.id)):
            if dept.package and dept.package not in wanted.packages:       # comes with a package this company has not added
                continue
            if hidden and dept.id in hidden:                               # not in this company's catalog at all
                continue
            agents = []
            for a in dept.agents:
                base = f"{dept.id}.{a.id}"
                copies = self._copies(whole, base)
                cost = sum(whole.agents[x].monthly_cost_usd for x in copies)
                agents.append({
                    "id": base, "name": text_of(a.name, lang), "persona": a.persona, "role": text_of(a.role, lang),
                    "kind": a.kind, "tier": a.tier, "copies": len(copies), "per": a.scope if a.scope != "company" else None,
                    "on": bool(copies),                                        # as switched on (when its department is)
                    "running": bool(self._copies(running, base)),
                    "covered": lic is None or lic.covers(base),
                    "cost": round(cost, 2),
                    "needs": [{"id": cap, "name": capability(cap, lang), "mode": systems.get(cap, "none")} for cap in a.needs]})
            on = dept.id in wanted.departments
            director = dept.director or {}
            departments.append({
                "id": dept.id, "number": dept.number, "name": text_of(dept.name, lang), "color": dept.color,
                "persona": director.get("persona"), "title": director.get("title"), "always_on": dept.always_on,
                "on": on, "running": dept.id in running.departments and bool(running.departments[dept.id].agents),
                "covered": lic is None or dept.id in lic.departments,
                "agents": agents,
                "cost": round(sum(x["cost"] for x in agents if x["on"]), 2) if on else 0})
        return {"departments": departments, "license": info, "contact": lic.contact if lic is not None else "",
                "total": {"departments": len([d for d in departments if d["on"]]), "agents": len(wanted.agents),
                          "running": len(running.agents), "cost": round(wanted.monthly_cost_usd, 2)}}

    def apply(self, departments: Dict[str, Any], agents: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """Switch departments and agents on or off, all together: departments first, then agents (switching an agent
        on switches its department on). Leadership is always on."""
        cat = load_catalog(self.marketplace, company_dir=self.company_dir)
        wanted = {str(k): bool(v) for k, v in (departments or {}).items()}
        people = {str(k): bool(v) for k, v in (agents or {}).items()}
        for dept_id in list(wanted) + [a.split(".", 1)[0] for a in people]:
            if dept_id not in cat.departments:
                raise DataError(text("org.unknown", lang, name=dept_id), 400, "org.unknown")
            if cat.departments[dept_id].always_on:
                raise DataError(text("org.locked", lang, name=text_of(cat.departments[dept_id].name, lang)), 409, "org.locked")
        for full in people:
            dept_id, _, local = full.partition(".")
            if local not in {a.id for a in cat.departments[dept_id].agents}:
                raise DataError(text("org.unknown", lang, name=full), 400, "org.unknown")
        if not wanted and not people:
            raise DataError(text("org.nothing", lang), 400, "org.nothing")
        changed: List[Tuple[str, bool]] = []

        @locked
        def change(company_dir: Path) -> None:
            header, data = read_company(company_dir / "company.yaml")
            before = set(resolve(cat, CompanyConfig(**data)).errors)
            try:
                for dept_id, on in wanted.items():
                    (add if on else remove)(cat, data, dept_id)
                    changed.append((dept_id, on))
                for full, on in people.items():
                    (add if on else remove)(cat, data, full)
                    changed.append((full, on))
            except ManageError as exc:
                raise DataError(str(exc), 400, "org.manage") from None
            new = [e for e in resolve(cat, CompanyConfig(**data)).errors if e not in before]
            if new:
                raise DataError(text("org.plan", lang, error=new[0]), 409, "org.plan")
            write_company(company_dir / "company.yaml", header, data)
        change(self.company_dir)
        restarted = self.restart(self.company_dir)
        page = self.overview(lang)
        names = {d["id"]: d["name"] for d in page["departments"]}
        names.update({a["id"]: f"{d['name']} · {a['name']}" for d in page["departments"] for a in d["agents"]})
        waiting = [names.get(d["id"], d["id"]) for d in page["departments"] if d["on"] and not d["covered"]] + \
                  [names.get(a["id"], a["id"]) for d in page["departments"] if d["on"] and d["covered"]
                   for a in d["agents"] if a["on"] and not a["covered"]]
        message = text("org.applied" if restarted else "org.saved", lang, n=len(changed))
        if waiting:
            message += " " + text("org.license_off", lang, names=", ".join(waiting[:6]) + (" …" if len(waiting) > 6 else ""),
                                  contact=page["contact"] or text("org.us", lang))
        return {"message": message, "restarted": bool(restarted), "changed": [{"id": k, "on": v} for k, v in changed],
                "license_off": waiting, "page": page}
