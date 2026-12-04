"""hr_api (marketplace/packages/hr-desk/webapi.py): the HR dashboard's own API for HR's agent, as the web account of the
person who asked (the owner, 02.12: «Агент должен уметь всё, что может дашборд — увольнять, отправлять в архив и т.д.»,
«не надо делать для каждой функции отдельный инструмент»).

- the owner dismisses through the real Engine: one confirmation first (an approval offered to them), then the very view
  the page calls runs and the status is the page's (the registry row too);
- an account without hr.offboarding.edit is refused by that same view; a SELF account sees only itself;
- a group, a schedule (nobody asked) and a person with no web account are refused;
- the refused addresses (accounts, roles, keys, integrations, outside /api/hr/) never reach a view;
- the catalog is read from the urlpatterns: the employees' section is there, and a new address appears by itself;
- every change is journaled without personal fields, and acting.by() says «по слову <who>».
Every person here is invented."""

from __future__ import annotations

import contextlib
import importlib.util
import json
from datetime import date
from pathlib import Path
from typing import Any, Dict, Optional

import pytest

from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.core.models import EmployeeProfile, RoleScope
from hrapp.apps.hr.employees.models import EmployeeCard, PersonalInfo
from hrapp.apps.staff.models import Employee
from hrapp.runtime import acting

DB = pytest.mark.django_db           # each test but the Engine's, which runs on the Store's own database like a server

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "marketplace/packages/hr-desk"
GOOD = "plov-va-choy-har-kuni"
SECTIONS = ("personal_info", "address", "emergency_contact", "job_information", "work_schedule", "documents", "offboarding",
            "profile_picture")
VIEW = ["hr.pages"] + [f"hr.{s}.view" for s in SECTIONS]
EDIT = VIEW + [f"hr.{s}.edit" for s in SECTIONS]
OWNER = {"name": "Egasi", "telegram_id": 1001, "owner": True}
SECTION_GRANTS: Dict[str, frozenset] = {}


def _load(name):
    spec = importlib.util.spec_from_file_location(f"test_hr_api_{name}", PKG / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


webapi = _load("webapi")


# ------------------------------------------------------------------ the same stand-ins as tests/hr/test_employees.py
@pytest.fixture(autouse=True)
def _section_grants(monkeypatch):
    """Three-part keys (hr.offboarding.edit) cannot be a role's stored grants yet: given at the one place the platform
    reads a role's grants (as tests/hr/test_employees.py does); everything after that reading is the real code."""
    SECTION_GRANTS.clear()
    manager = type(Role.objects)
    real = manager.grants_of

    def grants_of(self, user_id):
        roles, grants = real(self, user_id)
        return roles, frozenset(grants).union(*(SECTION_GRANTS.get(key, frozenset()) for key in roles))

    monkeypatch.setattr(manager, "grants_of", grants_of)


@pytest.fixture(autouse=True)
def _wildcards_are_askable(monkeypatch):
    from hrapp.apps.accounts import permissions
    real = permissions.allows

    def allows(grants, permission):
        if permission in ("*", "hr.*"):
            return "*" in grants or permission in grants
        return real(grants, permission)

    monkeypatch.setattr(permissions, "allows", allows)


def employee(legacy_id: str, first: str, last: str, manager=None, telegram_id: Optional[int] = None) -> EmployeeProfile:
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active", telegram_id=telegram_id)
    profile = EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last,
                                             manager=manager)
    EmployeeCard.objects.create(profile=profile, employee_no=f"T{profile.id}")
    PersonalInfo.objects.create(profile=profile, phone="+998900000111", gender="Female", birth_date=date(1990, 1, 2))
    return profile


def account(name: str, permissions, scope: Optional[str] = None, profile: Optional[EmployeeProfile] = None) -> WebUser:
    role = Role.objects.create(key=f"hr-{name}", name=name)
    for permission in permissions:
        if permission.count(".") == 1:
            RolePermission.objects.create(role=role, permission=permission)
    SECTION_GRANTS[role.key] = frozenset(p for p in permissions if p.count(".") > 1)
    if scope:
        RoleScope.objects.create(role=role, scope=scope)
    user = WebUser.objects.create_user(name, GOOD, roles=[role.key])
    if profile is not None:
        profile.web_user = user
        profile.save(update_fields=["web_user"])
    return user


@pytest.fixture
def people():
    boss = employee("emp-boss", "Bahodir", "Rahbar")
    kadr = employee("emp-kadr", "Kamola", "Kadrova", boss, telegram_id=2001)
    self_ = employee("emp-self", "Sardor", "Oddiy", boss, telegram_id=2002)
    other = employee("emp-other", "Olim", "Boshqa", boss)
    return {"boss": boss, "kadr": kadr, "self": self_, "other": other}


# ------------------------------------------------------------------ the package wired to a fake engine
class FakeEngine:
    lang = "uz"

    def __init__(self, asker):
        self._asker, self.proposed = asker, []
        self.org = {"people": [OWNER]}

    def asker(self):
        return self._asker

    def current_agent(self):
        return "hr.head"

    def propose(self, ref, args, summary=""):
        self.proposed.append({"ref": ref, "args": args, "summary": summary})
        return {"status": "needs_approval", "approval_id": 77, "message": "Sent to Egasi to confirm as #77."}


class FakeStore:
    @contextlib.contextmanager
    def using(self):
        yield "default"


class FakeApp:
    def __init__(self, asker: Optional[Dict[str, Any]]) -> None:
        self.engine, self.store = FakeEngine(asker), FakeStore()
        self.tools: Dict[str, Any] = {}
        self.logged: list = []
        webapi.register(self)

    def tool(self, name):
        def deco(fn):
            self.tools[name] = fn
            return fn
        return deco

    def log(self, kind, detail):
        self.logged.append((kind, detail))


def _approved(asked_by: str) -> int:
    """An approval row as the engine keeps it, the way run_approved finds who asked."""
    from hrapp.apps.operations.models import Approval
    return Approval.objects.ask("hr.head", "hr", "hr-desk:hr_api", 0, "x", "{}", asked_by)


# ------------------------------------------------------------------ the owner dismisses, through the real Engine
def _org():
    from hrapp.bundle import client_org
    from hrapp.catalog import load_catalog
    from hrapp.onboard import finalize
    from hrapp.resolver import resolve
    from hrapp.schema import CompanyConfig
    cat = load_catalog(ROOT / "marketplace")
    cfg, _, _ = finalize({"company": {"name": "Demo Kompyuter", "industry_pack": "distribution", "language": "uz"}}, cat)
    cfg["departments"] = {**(cfg.get("departments") or {}), "hr": True}
    cfg["packages"] = {"hr-desk": True}
    cfg["people"] = [OWNER]
    cfg["backup"] = {"enabled": False}
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    return json.loads(json.dumps(client_org(plan), default=str))


@pytest.fixture
def server(monkeypatch):
    """The Engine's Store as the company's one database, as on a server: the pages' (Django's) queries go to it too
    (hrapp/config/databases.SiteRouter follows the site this process serves). `default` is pointed at the same server
    only for a service's bare transaction.atomic(), as on a company's server where it is that database."""
    import os
    from types import SimpleNamespace
    from urllib.parse import urlsplit

    from django.db import connections

    from hrapp.apps.core import site
    from hrapp.runtime.store import Store
    store = Store()
    connections["default"].close()
    monkeypatch.setitem(connections["default"].settings_dict, "NAME",
                        urlsplit(os.environ["HRAPP_SCRATCH_DATABASE_URL"]).path.lstrip("/"))
    here = SimpleNamespace(database=lambda: store.alias, accounts_exist=lambda: True, token="-")
    site.install(here)
    try:
        yield store
    finally:
        site.uninstall(here)
        connections["default"].close()


def test_the_owner_dismisses_through_hr_api_once_confirmed_and_the_status_is_the_pages(server):
    from hrapp.runtime.engine import Engine
    from hrapp.runtime.llm import ScriptedLLM
    from hrapp.runtime.packages import search_path
    boss = employee("emp-boss", "Bahodir", "Rahbar")
    people = {"other": employee("emp-other", "Olim", "Boshqa", boss)}
    WebUser.objects.create_user("egasi", GOOD, "Egasi", "egasi@example.uz", ["owner"])   # not bound: the owner's
    org = _org()
    assert "hr-desk:hr_api" in org["agents"]["hr.head"]["tools"]
    assert "hr-desk:hr_api" not in org["agents"]["hr.onboarding"]["tools"]                # new hires' bot
    call = {"tool": "hr-desk:hr_api", "input": {"method": "POST", "path": "employees/emp-other/status",
                                                "body": {"status": "INACTIVE"}}}
    engine = Engine(org, ScriptedLLM([call, "Olim Boshqani ishdan boʻshataymi? (ha / yoʻq)"]), server,
                    packages_path=search_path())
    with engine.asking(OWNER):
        engine.run("hr.head", "Olim Boshqani ishdan boʻshat")
    seen = json.dumps(engine.llm.calls[1]["messages"], ensure_ascii=False)
    assert "needs_approval" in seen and "ishdan boʻshataymi" in seen
    people["other"].refresh_from_db()
    assert people["other"].status != "INACTIVE"                         # asked first: nothing changed yet
    row = engine.store.query("SELECT id, reason, asked_by FROM approvals ORDER BY id DESC LIMIT 1")[0]
    assert row["asked_by"] == "telegram:1001"
    assert row["reason"].startswith("Olim Boshqa") and "ishdan boʻshataymi" in row["reason"], row["reason"]

    engine.store.decide_approval(int(row["id"]), True, "Egasi")
    said = engine.run_approved(int(row["id"]))
    assert said and "Olim Boshqa: INACTIVE (POST /api/hr/employees/emp-other/status)" in said and "+998" not in said, said
    people["other"].refresh_from_db()
    registry = Employee.objects.get(id=people["other"].employee_id)
    assert people["other"].status == "INACTIVE"                         # the page's state machine…
    assert registry.status == "left" and registry.end_date is not None  # …and the registry row, as from the page
    journal = engine.store.query("SELECT detail FROM audit WHERE kind = 'hr_api_write' ORDER BY id DESC LIMIT 1")
    detail = journal[0]["detail"]
    detail = json.loads(detail) if isinstance(detail, str) else detail
    assert detail["method"] == "POST" and detail["path"] == "/api/hr/employees/emp-other/status"
    assert detail["status"] == 200 and detail["body"] == {"status": "INACTIVE"}
    assert detail["by"] == f"agent:hr.head approval #{row['id']} по слову Egasi"
    assert detail["account"] == "egasi" and detail["asked_by"] == "Egasi"
    page = engine.store.query("SELECT detail FROM audit WHERE agent = 'web' AND kind = 'hr.employees.status' "
                              "ORDER BY id DESC LIMIT 1")[0]["detail"]             # the view's own audit, as from the page
    page = json.loads(page) if isinstance(page, str) else page
    assert page["user"] == "egasi" and page["ip"] == detail["by"]


@DB
def test_a_change_it_asked_for_runs_at_once_and_a_dismissal_is_asked_first(people):
    WebUser.objects.create_user("egasi", GOOD, "Egasi", "egasi@example.uz", ["owner"])
    app = FakeApp(OWNER)
    out = app.tools["hr_api"](method="POST", path="employees/emp-other/status", body={"status": "ON_LEAVE"})
    assert out["status"] == 200 and out["done"] and app.engine.proposed == [], out
    assert EmployeeProfile.objects.get(id=people["other"].id).status == "ON_LEAVE"
    kind, entry = app.logged[-1]
    assert kind == "hr_api_write" and entry["by"] == "agent:hr.head по слову Egasi" and entry["status"] == 200
    out = app.tools["hr_api"](method="POST", path="/api/hr/employees/emp-other/status", body={"status": "OFFBOARDING"})
    assert out["status"] == "needs_approval" and out["ask"] == "Olim Boshqani ishdan boʻshataymi? (ha / yoʻq)", out
    assert app.engine.proposed[-1]["args"] == {"method": "POST", "path": "employees/emp-other/status",
                                               "body": {"status": "OFFBOARDING"}}
    assert EmployeeProfile.objects.get(id=people["other"].id).status == "ON_LEAVE"


# ------------------------------------------------------------------ the view's own rights
@DB
def test_an_account_without_offboarding_edit_is_refused_by_the_same_view(people):
    account("kadr", [p for p in EDIT if p != "hr.offboarding.edit"], "ALL", people["kadr"])
    kadr = {"name": "Kamola", "telegram_id": 2001}
    app = FakeApp(kadr)
    with acting.calling("hr.head", _approved("telegram:2001"), "Egasi"):    # even once confirmed
        out = app.tools["hr_api"](method="POST", path="employees/emp-other/status", body={"status": "INACTIVE"})
    assert out["status"] == 403 and out["refused"] and "403" in out["error"], out
    assert EmployeeProfile.objects.get(id=people["other"].id).status != "INACTIVE"
    ok = app.tools["hr_api"](method="POST", path="employees/emp-other/status", body={"status": "ON_LEAVE"})
    assert ok["status"] == 200, ok                                            # what the account may: at once


@DB
def test_a_self_account_sees_only_itself(people):
    account("sardor", VIEW, "SELF", people["self"])
    app = FakeApp({"name": "Sardor", "telegram_id": 2002})
    listed = app.tools["hr_api"](method="GET", path="employees")
    assert listed["status"] == 200 and listed["data"]["total"] == 1, listed
    assert app.tools["hr_api"](method="GET", path="employees/emp-self")["status"] == 200
    other = app.tools["hr_api"](method="GET", path="employees/emp-other")
    assert other["status"] == 404 and "error" in other                       # outside the scope: 404, as on the page
    refused = app.tools["hr_api"](method="POST", path="employees/emp-self/update", body={"firstName": "X"})
    assert refused["status"] in (403, 400), refused


@DB
def test_a_group_a_schedule_and_nobody_with_an_account_are_refused(people):
    WebUser.objects.create_user("egasi", GOOD, "Egasi", "egasi@example.uz", ["owner"])
    for asker in (dict(OWNER, in_group=True), None, {"name": "Begona", "telegram_id": 3003, "approver_for": ["hr"]}):
        app = FakeApp(asker)
        for kw in ({"method": "GET", "path": "employees"}, {"method": "LIST", "path": "employees"},
                   {"method": "POST", "path": "employees/emp-other/status", "body": {"status": "ON_LEAVE"}}):
            out = app.tools["hr_api"](**kw)
            assert out.get("refused") and "data" not in out, (asker, kw, out)
        assert app.engine.proposed == [] and app.logged == []
    assert EmployeeProfile.objects.get(id=people["other"].id).status != "ON_LEAVE"


# ------------------------------------------------------------------ never
REFUSED = [("GET", "me"), ("POST", "roles/1/permissions"), ("POST", "roles/1/scope"), ("GET", "users"),
           ("POST", "hh/keys"), ("POST", "hh/start"), ("POST", "hh/disconnect"), ("GET", "hh"),
           ("GET", "settings/integrations"), ("POST", "settings/integrations/connect"),
           ("POST", "settings/subscription/subscribe"), ("POST", "payroll/finance-mcp/token"), ("GET", "finance/mcp"),
           ("POST", "tuzilma/import"), ("POST", "tuzilma/sync"), ("POST", "odoo/sync"), ("GET", "tma/hr/today"),
           ("GET", "recruitment/live/stream"), ("GET", "/api/auth/users"), ("POST", "/api/auth/login"),
           ("GET", "../auth/users"), ("GET", "https://example.com/api/hr/employees"), ("GET", "/admin/"),
           ("GET", "api/auth/me"), ("POST", "employees//status")]


@DB
def test_refused_addresses_never_reach_a_view(people, monkeypatch):
    WebUser.objects.create_user("egasi", GOOD, "Egasi", "egasi@example.uz", ["owner"])
    ran = []
    monkeypatch.setattr(webapi, "run_view", lambda *a, **k: ran.append(a) or (200, {}))
    app = FakeApp(OWNER)
    for method, path in REFUSED:
        out = app.tools["hr_api"](method=method, path=path, body={"x": 1} if method == "POST" else None)
        assert out.get("refused") and out.get("error"), (method, path, out)
    assert ran == [] and app.engine.proposed == []
    # the one list, against the real urlpatterns: nothing refused is in the catalog, the rest is reachable
    listed = {e["path"] for e in webapi.endpoints()}
    assert not {p for p in listed if p.split("/")[0] in ("me", "roles", "users", "hh", "tma")}
    assert not {p for p in listed if "integrations" in p or "finance-mcp" in p or p == "tuzilma/import"}
    assert {"employees", "employees/<ref>/status", "time-off/requests/create"} <= listed


def test_danger_is_asked_first_and_nothing_else():
    d = webapi.danger
    assert d("POST", "employees/emp-1/status", {"status": "INACTIVE"}) == "offboard"
    assert d("POST", "employees/emp-1/status", {"status": "OFFBOARDING"}) == "offboard"
    assert d("POST", "employees/emp-1/status", {"status": "ON_LEAVE"}) is None
    assert d("POST", "employees/emp-1/delete", {}) == "delete"
    assert d("POST", "departments/remove", {"id": 3}) == "delete"
    assert d("DELETE", "employees/emp-1", None) == "delete"
    assert d("POST", "recruitment/jobs/4/status", {"status": "ARCHIVED"}) == "archive"
    assert d("POST", "payroll/adjustments", {"amount": 1}) == "payroll"
    assert d("POST", "payslips/3", {}) == "payroll"
    assert d("POST", "time-off/requests/bulk-approve", {"ids": list(range(11))}) == "bulk"
    assert d("POST", "time-off/requests/bulk-approve", {"ids": list(range(10))}) is None
    assert d("POST", "time-off/requests/create", {"type": "annual"}) is None
    assert d("GET", "payroll/sheet", None) is None


# ------------------------------------------------------------------ the catalog
@DB
def test_the_catalog_has_the_employees_section_and_follows_the_urlpatterns(people, monkeypatch):
    WebUser.objects.create_user("egasi", GOOD, "Egasi", "egasi@example.uz", ["owner"])
    app = FakeApp(OWNER)
    whole = app.tools["hr_api"](method="LIST", path="")
    assert whole["sections"]["employees"] >= 10 and "POST employees/<ref>/status" in whole["endpoints"]
    assert len(json.dumps(whole, ensure_ascii=False)) <= webapi.CATALOG_CHARS
    emp = app.tools["hr_api"](method="LIST", path="employees")
    status = next(e for e in emp["endpoints"] if e["path"] == "employees/<ref>/status")
    assert status["methods"] == ["POST"] and status["needs"] == "hr.pages" and status["you_may"] is True
    assert "OFFBOARDING" in status["does"] and "state machine" in status["does"]

    from django.http import JsonResponse
    from django.urls import path as url

    from hrapp.apps.core.http import methods
    from hrapp.apps.hr import api

    @methods("GET", "POST")
    def yangi_bolim(request):
        """Yangi boʻlim: dashboardga keyin qoʻshilgan sahifa."""
        return JsonResponse({"ok": True})

    monkeypatch.setattr(api, "urlpatterns", api.urlpatterns + [url("yangi-bolim/<int:pk>/ish", yangi_bolim)])
    new = app.tools["hr_api"](method="LIST", path="yangi-bolim")
    assert new["found"] == 1 and new["endpoints"][0] == {"path": "yangi-bolim/<pk>/ish", "methods": ["GET", "POST"],
                                                         "needs": "", "does": "Yangi boʻlim: dashboardga keyin "
                                                                                 "qoʻshilgan sahifa."}


# ------------------------------------------------------------------ the journal and the size
def test_the_journal_hides_personal_fields_and_answers_are_cut():
    body = {"status": "ON_LEAVE", "phone": "+998901112233", "firstName": "Olim", "email": "o@x.uz",
            "note": "x" * 200, "ids": list(range(30))}
    safe = webapi.safe_body(body)
    assert safe["status"] == "ON_LEAVE" and safe["phone"] == safe["firstName"] == safe["email"] == "•••"
    assert len(safe["note"]) <= 61 and len(safe["ids"]) == webapi.BULK + 3
    big = {"items": [{"id": i, "text": "y" * 200} for i in range(500)], "total": 500}
    data, was_cut = webapi.cut(big)
    assert was_cut and data["total"] == 500 and len(json.dumps(data)) <= webapi.ANSWER_CHARS


def test_acting_by_names_whose_word_it_is():
    with acting.calling("hr.head"):
        assert acting.by() == "agent:hr.head"
    with acting.calling("hr.head", 12, "Egasi", word="Kamola"):
        assert acting.by() == "agent:hr.head approval #12 по слову Kamola"
