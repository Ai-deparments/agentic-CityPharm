"""The Roles page (docs/permissions.md → Roles): the roles the owner makes for the company's people — whom each role's
holders may ask (everyone, chosen departments and agents, or nobody), which departments' approvals they decide, and
which features of the installed packages apply to them (attendance: they are expected at work and check in) — with how
many people hold each. While the company has none, the page offers the usual two (agentco/roles.py STARTER).

company.yaml `roles:` is the one source of truth: agentco/roles.py writes it under the company.yaml lock, and the running
bots apply a change at once (they re-read the file). People hold roles on the Staff page (employees.roles, staff.manage)
and on Bot users (`people:` roles, people.manage); a role removed here is taken from both. The server audits every
change (`people.role_*`, views/roles.py), names only.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from agentco import roles as registry
from agentco.catalog import DEFAULT_MARKETPLACE, load_catalog
from agentco.resolver import resolve
from agentco.schema import CompanyConfig, text_of
from agentco.setup_text import text
from agentco.switch import read_company

from .people import BotUsers


class RolesError(Exception):
    def __init__(self, message: str, code: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


class Roles:
    def __init__(self, company_dir: Path, store_for: Callable[[], Any], marketplace: Path = DEFAULT_MARKETPLACE):
        self.company_dir = Path(company_dir)
        self.marketplace = Path(marketplace)
        self.store_for = store_for                      # the company's database (the web sign-in's), or an error

    # ---------------------------------------------------------------- reading
    def _context(self, lang: str):
        data = read_company(self.company_dir / "company.yaml")[1]
        cat = load_catalog(self.marketplace, company_dir=self.company_dir)
        plan = resolve(cat, CompanyConfig(**data))
        people = BotUsers(self.company_dir, self.store_for, self.marketplace)
        choices = people._choices(plan, lang)
        features = []
        for pid in sorted(plan.packages):
            pkg = cat.packages.get(pid)
            for name, said in sorted((pkg.features if pkg else {}).items()):
                features.append({"id": name, "name": text_of(said, lang), "package": pid})
        return data, plan, people, choices, features

    def _staff_counts(self) -> Optional[Dict[str, int]]:
        """How many people working here hold each role (the staff list); None when the database cannot say."""
        from agentco.apps.staff.models import Employee
        try:
            store = self.store_for()
            with store.using():
                return store.manager(Employee).role_counts()
        except Exception:  # noqa: BLE001 — no database yet, or away: the page shows the rest
            return None

    def overview(self, lang: str) -> Dict[str, Any]:
        data, plan, people, choices, features = self._context(lang)
        defs = registry.listed(data)
        in_people = registry.holders(data)
        on_staff = self._staff_counts()
        rows = []
        for rid, r in defs.items():
            rows.append({"id": rid, "name": r["name"], "label": registry.name_of(r, lang),
                         "ask": people._ask(r["can_ask"], plan, choices), "approver_for": r["approver_for"],
                         "features": r["features"],
                         "holders": {"staff": None if on_staff is None else on_staff.get(rid, 0),
                                     "people": in_people.get(rid, 0)}})
        offered = {f["id"] for f in features}
        starter = [] if defs else [{"id": rid, "name": r["name"], "label": text_of(r["name"], lang),
                                    "everyone": r["can_ask"] == "*", "approvals": bool(r["approver_for"]),
                                    "features": [f for f in r["features"] if f in offered]}
                                   for rid, r in registry.STARTER.items()]
        return {"roles": rows, "departments": choices["departments"], "features": features, "starter": starter,
                "counts": {"roles": len(rows)}, "staff_counted": on_staff is not None}

    # ---------------------------------------------------------------- changing
    @staticmethod
    def _clean_ask(value: Any, choices: Dict[str, Any], lang: str) -> Any:
        """"*", or the departments and agents ticked ([] = nobody: a role that only gives features)."""
        if value == "*" or (isinstance(value, list) and "*" in value):
            return "*"
        picked = [str(v).strip() for v in (value or []) if str(v).strip()] if isinstance(value, list) else []
        depts = {d["id"] for d in choices["departments"]}
        known = depts | {a["id"] for d in choices["departments"] for a in d["agents"]}
        unknown = [v for v in picked if v not in known]
        if unknown:
            raise RolesError(text("roles.ask_unknown", lang, items=", ".join(unknown[:5])), "roles.ask_unknown")
        chosen = [v for v in picked if v in depts]                      # an agent inside a chosen department is implied
        chosen += [v for v in picked if v not in depts and v.split(".", 1)[0] not in chosen]
        return list(dict.fromkeys(chosen))

    @staticmethod
    def _clean_approver(value: Any, choices: Dict[str, Any]) -> List[str]:
        if value == "*" or (isinstance(value, list) and "*" in value):
            return ["*"]
        known = {d["id"] for d in choices["departments"]} | {a["id"] for d in choices["departments"] for a in d["agents"]}
        return list(dict.fromkeys(str(v) for v in (value or []) if str(v) in known)) if isinstance(value, list) else []

    @staticmethod
    def _clean_features(value: Any, features: List[Dict[str, Any]], lang: str, kept: Any = ()) -> List[str]:
        """The features ticked: each offered by an installed package, or one the role had already (its package may
        come back)."""
        picked = [str(v).strip() for v in (value or []) if str(v).strip()] if isinstance(value, list) else []
        offered = {f["id"] for f in features} | set(kept or ())
        unknown = [v for v in picked if v not in offered]
        if unknown:
            raise RolesError(text("roles.feature", lang, items=", ".join(unknown[:5])), "roles.feature")
        return list(dict.fromkeys(picked))

    def _error(self, exc: registry.RoleError, lang: str) -> RolesError:
        values = dict(exc.values)
        if exc.code == "roles.invalid":
            values["why"] = str(exc)
        return RolesError(text(exc.code, lang, **values) if values else text(exc.code, lang), exc.code,
                          404 if exc.code == "roles.missing" else 409 if exc.code == "roles.taken" else 400)

    def save(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """Make a role (no `id`) or change one: {id?, name: {en, uz}, can_ask: "*" | [departments, agents], approver_for:
        "*" | [departments], features: [ids]}."""
        data, plan, people, choices, features = self._context(lang)
        names = body.get("name") if isinstance(body.get("name"), dict) else {}
        rid = str(body.get("id") or "").strip() or None
        before = registry.listed(data).get(rid or "")
        fields = {"name": {"en": names.get("en") or "", "uz": names.get("uz") or ""},
                  "can_ask": self._clean_ask(body.get("can_ask"), choices, lang),
                  "approver_for": self._clean_approver(body.get("approver_for"), choices),
                  "features": self._clean_features(body.get("features"), features, lang,
                                                   kept=(before or {}).get("features"))}
        try:
            rid, entry, made = registry.save(self.company_dir, rid, fields)
        except registry.RoleError as exc:
            raise self._error(exc, lang) from None
        label = registry.name_of(entry, lang)
        return {"role": {"id": rid, **entry}, "made": made, "before": before,
                "message": text("roles.added" if made else "roles.changed", lang, name=label)}

    def remove(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """Forget a role: company.yaml, every `people:` entry and every person on the staff list lose it."""
        rid = str(body.get("id") or "").strip()
        try:
            role, in_people = registry.remove(self.company_dir, rid)
        except registry.RoleError as exc:
            raise self._error(exc, lang) from None
        on_staff = 0
        from agentco.apps.staff.models import Employee
        try:
            store = self.store_for()
            with store.using():
                on_staff = store.manager(Employee).drop_role(rid)
        except Exception:  # noqa: BLE001 — the role is gone from company.yaml: an id left on a record gives nothing
            on_staff = 0
        return {"role": {"id": rid, **role}, "held": {"people": in_people, "staff": on_staff},
                "message": text("roles.removed", lang, name=registry.name_of(role, lang), n=in_people + on_staff)}

    def starter(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """The usual roles the company does not have yet (Xodim, Rahbar): added, to be changed as it likes."""
        offered = [f["id"] for f in self._context(lang)[4]]
        added = registry.add_starter(self.company_dir, offered)
        names = ", ".join(text_of(registry.STARTER[r]["name"], lang) for r in added)
        now = registry.roles(self.company_dir)
        return {"added": added, "roles": [{"id": r, **now[r]} for r in added if r in now],
                "message": text("roles.starter_added", lang, names=names) if added else text("roles.starter_none", lang)}
