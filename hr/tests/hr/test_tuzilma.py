"""Tashkiliy tuzilma (hrapp/apps/hr/tuzilma): the canvas answer and who may change it, department formulas through the
payroll sheet's safe parser (money only with hr.payroll.view), the saved drawing (version check, cleaning), and the
Odoo import on a fake Odoo — read-only calls only, a dry run that writes nothing, an idempotent apply. Every person
here is fictional."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from django.test import Client

from hrapp.apps.accounts.backends import LOGIN_THROTTLE
from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.core.models import Department, EmployeeProfile, Office, RoleScope
from hrapp.apps.hr.employees.models import EmployeeCard
from hrapp.apps.hr.payroll.models import PayrollProfile
from hrapp.apps.hr.tuzilma import odoo
from hrapp.apps.hr.tuzilma.models import ExternalRef, OrgCanvas
from hrapp.apps.staff.models import Employee

pytestmark = pytest.mark.django_db

GOOD = "plov-va-choy-har-kuni"
GRANTS: dict[str, frozenset[str]] = {}


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    """As tests/hr/test_employees.py: three-part grants given at the one place a role's grants are read."""
    LOGIN_THROTTLE.hits.clear()
    GRANTS.clear()
    manager = type(Role.objects)
    real = manager.grants_of

    def grants_of(self, user_id):
        roles, grants = real(self, user_id)
        return roles, frozenset(grants).union(*(GRANTS.get(k, frozenset()) for k in roles))

    monkeypatch.setattr(manager, "grants_of", grants_of)
    from hrapp.apps.accounts import permissions
    real_allows = permissions.allows

    def allows(grants, permission):
        if permission in ("*", "hr.*"):
            return "*" in grants or permission in grants
        return real_allows(grants, permission)

    monkeypatch.setattr(permissions, "allows", allows)


def account(name: str, permissions: list[str], scope: str = "ALL", profile: EmployeeProfile | None = None) -> WebUser:
    role = Role.objects.create(key=f"hr-{name}", name=name)
    for p in permissions:
        if p.count(".") == 1:
            RolePermission.objects.create(role=role, permission=p)
    GRANTS[role.key] = frozenset(p for p in permissions if p.count(".") > 1)
    RoleScope.objects.create(role=role, scope=scope)
    user = WebUser.objects.create_user(name, GOOD, roles=[role.key])
    if profile is not None:
        profile.web_user = user
        profile.save(update_fields=["web_user"])
    return user


class Browser:
    def __init__(self, login: str):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
        r = self.client.post("/api/auth/login", data=json.dumps({"login": login, "password": GOOD}), content_type="application/json")
        assert r.status_code == 200, r.content
        self.csrf = r.json()["csrf"]

    def get(self, path: str, **q):
        return self.client.get(f"/api/hr/{path}", q)

    def post(self, path: str, body: dict | None = None):
        return self.client.post(f"/api/hr/{path}", data=json.dumps(body or {}), content_type="application/json",
                                HTTP_X_CSRF_TOKEN=self.csrf)


def person(first: str, last: str, dept: Department | None = None, manager: EmployeeProfile | None = None,
           salary: int = 0, hired: date | None = None, office: Office | None = None) -> EmployeeProfile:
    reg = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    p = EmployeeProfile.objects.create(employee=reg, first_name=first, last_name=last, department=dept, manager=manager,
                                       hired_at=hired, office=office)
    EmployeeCard.objects.create(profile=p, employee_no=f"T{p.id}")
    if salary:
        PayrollProfile.objects.create(employee=p, base_salary=salary * 100)
    return p


VIEW = ["hr.pages", "hr.job_information.view"]
EDIT = VIEW + ["hr.job_information.edit"]
PAY = ["hr.payroll.view"]


@pytest.fixture
def org():
    sotuv = Department.objects.create(key="sotuv", name="Sotuv")
    ombor = Department.objects.create(key="ombor", name="Ombor")
    hq = Office.objects.create(name="Bosh ofis")
    boss = person("Bahodir", "Rahbar", None, None, 20_000_000, date.today() - timedelta(days=3 * 365), hq)
    lead = person("Lola", "Yetakchi", sotuv, boss, 10_000_000, date.today() - timedelta(days=365), hq)
    a = person("Rustam", "Sotuvchi", sotuv, lead, 6_000_000, date.today() - timedelta(days=30), hq)
    b = person("Olim", "Omborchi", ombor, boss, 5_000_000, None)
    return {"sotuv": sotuv, "ombor": ombor, "boss": boss, "lead": lead, "a": a, "b": b, "hq": hq}


# ------------------------------------------------------------------ the canvas answer
def test_canvas_lists_departments_people_and_default_formulas(org):
    account("hr", EDIT + PAY)
    body = Browser("hr").get("tuzilma").json()
    assert {p["name"] for p in body["people"]} == {"Bahodir Rahbar", "Lola Yetakchi", "Rustam Sotuvchi", "Olim Omborchi"}
    lola = next(p for p in body["people"] if p["name"] == "Lola Yetakchi")
    assert lola["managerId"] == org["boss"].id and lola["departmentId"] == org["sotuv"].id and lola["office"] == "Bosh ofis"
    sotuv = next(d for d in body["departments"] if d["name"] == "Sotuv")
    assert sotuv["stats"]["count"] == 2 and sotuv["stats"]["payroll_sum"] == 16_000_000 and sotuv["stats"]["new_90d"] == 1
    values = {f["key"]: f["value"] for f in sotuv["formulas"]}
    assert values["jami"] == 2 and values["fot"] == 16_000_000 and values["vakansiya"] == 0
    assert body["can"] == {"edit": True, "payroll": True, "import": True}
    nobody = next(d for d in body["departments"] if d["id"] is None)            # the boss has no department
    assert nobody["stats"]["count"] == 1
    assert body["total"]["stats"]["count"] == 4 and body["canvas"]["version"] == 0


def test_money_needs_the_payroll_right(org):
    account("viewer", VIEW)
    body = Browser("viewer").get("tuzilma").json()
    sotuv = next(d for d in body["departments"] if d["name"] == "Sotuv")
    assert "payroll_sum" not in sotuv["stats"] and "payroll_sum" not in body["fields"]
    fot = next(f for f in sotuv["formulas"] if f["key"] == "fot")
    assert fot.get("hidden") is True and fot["value"] is None
    assert body["can"] == {"edit": False, "payroll": False, "import": False}


def test_scope_team_sees_only_its_people(org):
    account("lead", VIEW, "TEAM", org["lead"])
    names = {p["name"] for p in Browser("lead").get("tuzilma").json()["people"]}
    assert names == {"Lola Yetakchi", "Rustam Sotuvchi"}
    lola = next(p for p in Browser("lead").get("tuzilma").json()["people"] if p["name"] == "Lola Yetakchi")
    assert lola["managerId"] is None                                       # her boss is outside the scope: a root


def test_signed_out_is_refused():
    assert Client(HTTP_HOST="127.0.0.1").get("/api/hr/tuzilma").status_code == 401


# ------------------------------------------------------------------ saving the drawing
def test_save_needs_the_edit_right(org):
    account("viewer", VIEW)
    r = Browser("viewer").post("tuzilma/save", {"version": 0, "layout": {"p:1": {"x": 1, "y": 2}}})
    assert r.status_code == 403 and OrgCanvas.objects.filter(version__gt=0).count() == 0


def test_save_layout_blocks_edges_and_version_check(org):
    account("hr", EDIT)
    br = Browser("hr")
    pid = f"p:{org['lead'].id}"
    r = br.post("tuzilma/save", {"version": 0, "layout": {pid: {"x": 10.123, "y": -20}, "d:" + str(org["sotuv"].id): {"x": 0, "y": 0}},
                                 "blocks": [{"id": "b:n1", "kind": "note", "text": "Yangi filial 2027", "color": "yellow", "x": 5, "y": 6},
                                            {"id": "b:v1", "kind": "vacancy", "text": "Sotuv menejeri", "count": 2,
                                             "departmentId": org["sotuv"].id, "x": 0, "y": 0},
                                            {"id": "b:f1", "kind": "frame", "text": "Toshkent", "x": 0, "y": 0, "w": 50, "h": 9000}],
                                 "edges": [{"id": "e1", "source": "b:n1", "target": pid, "label": "rejalashtirilgan", "color": "blue"},
                                           {"id": "e2", "source": "b:gone", "target": pid}],
                                 "colors": {pid: "violet", "b:n1": "none"}})
    assert r.status_code == 200 and r.json()["version"] == 1
    canvas = OrgCanvas.objects.get(key="main")
    assert canvas.layout[pid] == {"x": 10.1, "y": -20.0}
    frame = next(b for b in canvas.blocks if b["id"] == "b:f1")
    assert frame["w"] == 120.0 and frame["h"] == 8000.0                    # clamped
    assert [e["id"] for e in canvas.edges] == ["e1"]                         # the arrow to a missing block dropped
    assert canvas.colors == {pid: "violet"}
    body = br.get("tuzilma").json()
    sotuv = next(d for d in body["departments"] if d["name"] == "Sotuv")
    assert sotuv["stats"]["planned"] == 2 and {f["key"]: f["value"] for f in sotuv["formulas"]}["vakansiya"] == 2
    stale = br.post("tuzilma/save", {"version": 0, "layout": {}})
    assert stale.status_code == 409 and OrgCanvas.objects.get(key="main").layout[pid]


@pytest.mark.parametrize("bad", [
    {"layout": {"x:1": {"x": 0, "y": 0}}},
    {"layout": {"p:1": {"x": "a", "y": 0}}},
    {"layout": {"p:1": {"x": 1e9, "y": 0}}},
    {"blocks": [{"id": "b:1", "kind": "script", "x": 0, "y": 0}]},
    {"blocks": [{"id": "p:1", "kind": "note", "x": 0, "y": 0}]},
    {"edges": [{"source": "p:1", "target": "p:1"}]},
    {"colors": {"p:1": "url(javascript:1)"}},
    {"formulas": [{"key": "x", "label": "X", "expr": "=__import__('os')"}]},
    {"formulas": [{"key": "x", "label": "X", "expr": "=unknown_field*2"}]},
])
def test_save_refuses_bad_input(org, bad):
    account("hr", EDIT + PAY)
    r = Browser("hr").post("tuzilma/save", {"version": 0, **bad})
    assert r.status_code == 400, r.content
    assert OrgCanvas.objects.filter(version__gt=0).count() == 0


def test_formulas_safe_and_money_guarded(org):
    account("hr", EDIT + PAY)
    account("hr2", EDIT)
    br, br2 = Browser("hr"), Browser("hr2")
    formulas = [{"key": "ortacha", "label": "Oʻrtacha oylik", "expr": "=ROUND(payroll_sum/count, 0)", "money": True},
                {"key": "yuk", "label": "Rahbarga", "expr": "IF(managers>0, count/managers, 0)"}]
    assert br.post("tuzilma/save", {"version": 0, "formulas": formulas}).status_code == 200
    sotuv = next(d for d in br.get("tuzilma").json()["departments"] if d["name"] == "Sotuv")
    got = {f["key"]: f["value"] for f in sotuv["formulas"]}
    assert got == {"ortacha": 8_000_000, "yuk": 2}
    # without the payroll right: the money line is hidden, and it may not be written anew
    sotuv2 = next(d for d in br2.get("tuzilma").json()["departments"] if d["name"] == "Sotuv")
    assert next(f for f in sotuv2["formulas"] if f["key"] == "ortacha").get("hidden")
    kept = br2.post("tuzilma/save", {"version": 1, "formulas": formulas})            # unchanged lines stay
    assert kept.status_code == 200
    new = br2.post("tuzilma/save", {"version": 2, "formulas": [{"key": "pul", "label": "Pul", "expr": "=payroll_max"}]})
    assert new.status_code == 403
    assert br2.post("tuzilma/formula-check", {"expr": "=payroll_sum"}).json()["ok"] is False
    assert br.post("tuzilma/formula-check", {"expr": "=payroll_sum*2"}).json() == {"ok": True, "reads": ["payroll_sum"]}
    assert br.post("tuzilma/formula-check", {"expr": "=open('x')"}).json()["ok"] is False


def test_empty_department_division_is_empty_not_error(org):
    account("hr", EDIT + PAY)
    br = Browser("hr")
    br.post("tuzilma/save", {"version": 0, "formulas": [{"key": "x", "label": "X", "expr": "=payroll_sum/count"}]})
    empty = Department.objects.create(key="bosh", name="Boʻsh")
    d = next(d for d in br.get("tuzilma").json()["departments"] if d["id"] == empty.id)
    assert d["formulas"][0]["value"] is None and d["formulas"][0]["error"] == ""


# ------------------------------------------------------------------ the Odoo import
SNAP = {
    "departments": [
        {"id": 1, "name": "Boshqaruv", "parent_id": False, "manager_id": [10, "Aziz Karimov"], "company_id": [1, "NAMUNA-SAVDO"], "active": True},
        {"id": 2, "name": "Sotuv", "parent_id": [1, "Boshqaruv"], "manager_id": [11, "Dilnoza Rahimova"], "company_id": [1, "NAMUNA-SAVDO"], "active": True},
        {"id": 3, "name": "Eski boʻlim", "parent_id": False, "manager_id": False, "company_id": [1, "NAMUNA-SAVDO"], "active": False},
    ],
    "employees": [
        {"id": 10, "name": "Aziz Karimov", "job_title": "Direktor", "department_id": [1, "Boshqaruv"], "parent_id": False,
         "work_email": "aziz@example.uz", "work_location_id": [5, "Bosh ofis"], "company_id": [1, "NAMUNA-SAVDO"], "active": True},
        {"id": 11, "name": "Dilnoza Rahimova", "job_title": False, "job_id": [7, "Sotuv boshligʻi"], "department_id": [2, "Sotuv"],
         "parent_id": [10, "Aziz Karimov"], "work_email": False, "work_location_id": False, "company_id": [1, "NAMUNA-SAVDO"], "active": True},
        {"id": 12, "name": "Jasur  Toshmatov", "job_title": "Menejer", "department_id": [2, "Sotuv"], "parent_id": [11, "Dilnoza Rahimova"],
         "work_location_id": [6, "Chilonzor filiali"], "company_id": [1, "NAMUNA-SAVDO"], "active": True, "first_contract_date": "2025-03-01"},
        {"id": 13, "name": "Ketgan Xodim", "job_title": "Kassir", "department_id": [2, "Sotuv"], "parent_id": [11, "Dilnoza Rahimova"],
         "company_id": [1, "NAMUNA-SAVDO"], "active": False},
    ],
}


def _counts():
    return (EmployeeProfile.objects.count(), Department.objects.count(), Office.objects.count(), ExternalRef.objects.count())


def test_dry_run_writes_nothing_and_counts():
    before = _counts()
    p = odoo.plan(SNAP)
    assert _counts() == before
    assert p.employees["create"] == 3 and p.employees["archived_skipped"] == 1
    assert p.departments["create"] == 2 and p.offices["create"] == 3            # Bosh ofis, NAMUNA-SAVDO, Chilonzor
    assert p.managers["set"] == 2 and p.in_odoo == {"departments": 3, "employees": 4, "active_employees": 3, "with_manager": 2}
    assert not p.applied and "changes" not in p.as_dict()


def test_apply_is_idempotent_and_links_by_odoo_id():
    calls = []
    p = odoo.apply(SNAP, backup=lambda: calls.append("backup") or "x.tar.gz")
    assert calls == ["backup"] and p.applied and p.backup == "x.tar.gz"
    dilnoza = EmployeeProfile.objects.get(first_name="Dilnoza")
    jasur = EmployeeProfile.objects.get(first_name="Jasur")
    assert jasur.last_name == "Toshmatov" and jasur.manager_id == dilnoza.id and jasur.office.name == "Chilonzor filiali"
    assert jasur.hired_at == date(2025, 3, 1) and jasur.employee.department == jasur.department.key
    assert dilnoza.job_title.name == "Sotuv boshligʻi" and dilnoza.office.name == "NAMUNA-SAVDO"
    assert Department.objects.get(name="Sotuv").head_id == dilnoza.id
    assert not EmployeeProfile.objects.filter(first_name="Ketgan").exists()
    before = _counts()
    again = odoo.plan(SNAP)
    assert again.employees == {"create": 0, "update": 0, "same": 3, "link_by_name": 0, "archived_skipped": 1, "archived_in_hr": 0,
                               "gone": 0}
    assert again.managers["set"] == 0 and again.departments["create"] == 0
    odoo.apply(SNAP)
    assert _counts() == before
    moved = json.loads(json.dumps(SNAP))
    moved["employees"][2]["job_title"] = "Katta menejer"
    p3 = odoo.plan(moved)
    assert p3.employees["update"] == 1 and p3.job_titles["create"] == 1


def test_apply_links_a_hand_typed_person_by_name():
    hand = person("Aziz", "Karimov")
    p = odoo.plan(SNAP)
    assert p.employees["link_by_name"] == 1 and p.employees["create"] == 2
    odoo.apply(SNAP)
    assert ExternalRef.objects.get(model="hr.employee", external_id="10").object_id == hand.id
    assert EmployeeProfile.objects.filter(first_name="Aziz").count() == 1


class FakeOdoo:
    def __init__(self):
        self.calls = []

    def __call__(self, url, headers, body):
        self.calls.append((url, headers, body))
        model, method = url.split("/json/2/")[1].split("/")
        if method == "fields_get":
            return {f: {"type": "char"} for f in (*odoo.EMPLOYEE_FIELDS, *odoo.DEPARTMENT_FIELDS) if f != "first_contract_date"}
        return {"hr.department": SNAP["departments"], "hr.employee": SNAP["employees"]}.get(model, [])


def test_reader_only_reads():
    fake = FakeOdoo()
    cfg = odoo.OdooConfig.from_env({"ODOO_URL": "https://odoo.example/", "ODOO_DB": "db", "ODOO_API_KEY": "k", "ODOO_COMPANY_IDS": "1"})
    snap = odoo.OdooReader(cfg, fake).snapshot()
    assert len(snap["employees"]) == 4
    methods = {c[0].rsplit("/", 1)[1] for c in fake.calls}
    assert methods == {"fields_get", "search_read"}
    read = next(c for c in fake.calls if c[0].endswith("hr.employee/search_read"))
    assert "first_contract_date" not in read[2]["fields"] and read[2]["domain"] == [["company_id", "in", [1]]]
    assert read[2]["context"] == {"active_test": False} and read[1]["X-Odoo-Database"] == "db"
    with pytest.raises(odoo.OdooError) as e:
        odoo.OdooReader(cfg, fake)._call("hr.employee", "write", {})
    assert e.value.code == "odoo.write_refused"


def test_not_configured_is_explained(monkeypatch):
    for k in ("ODOO_URL", "ODOO_DB", "ODOO_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert odoo.OdooConfig.configured() is False
    account("hr", EDIT)
    r = Browser("hr").post("tuzilma/import", {})
    assert r.status_code == 400 and r.json()["code"] == "odoo.not_configured" and "ODOO_URL" in r.json()["error"]
    account("viewer", VIEW)
    assert Browser("viewer").post("tuzilma/import", {}).status_code == 403


def test_import_endpoint_dry_run_then_apply(monkeypatch):
    monkeypatch.setenv("ODOO_URL", "https://odoo.example")
    monkeypatch.setenv("ODOO_DB", "db")
    monkeypatch.setenv("ODOO_API_KEY", "k")
    monkeypatch.setattr(odoo, "_http", FakeOdoo())             # the reader takes the module's transport when it is made
    monkeypatch.setattr(odoo, "company_backup", lambda: "hr-test.tar.gz")
    account("hr", EDIT)
    br = Browser("hr")
    dry = br.post("tuzilma/import", {}).json()
    assert dry["applied"] is False and dry["employees"]["create"] == 3 and EmployeeProfile.objects.count() == 0
    done = br.post("tuzilma/import", {"apply": True}).json()
    assert done["applied"] is True and done["backup"] == "hr-test.tar.gz" and EmployeeProfile.objects.count() == 3
    assert len(br.get("tuzilma").json()["people"]) == 3


class FakeMcp:
    """The Odoo "MCP Server" module: tools/call, at most MCP_PAGE rows, no offset (we walk by id)."""

    def __init__(self, employees):
        self.calls, self.employees = [], employees

    def __call__(self, url, headers, body):
        self.calls.append((url, headers, body))
        assert url == "https://odoo.example/mcp" and headers["Authorization"] == "Bearer k" and body["method"] == "tools/call"
        tool, args = body["params"]["name"], body["params"]["arguments"]
        if tool == "odoo_fields_get":
            return {"result": {"structuredContent": {"fields": {f: {} for f in (*odoo.EMPLOYEE_FIELDS, *odoo.DEPARTMENT_FIELDS)}}}}
        assert tool == "odoo_search_read" and args["limit"] <= odoo.MCP_PAGE and "offset" not in args
        last = args["domain"][0][2]
        rows = {"hr.employee": self.employees, "hr.department": SNAP["departments"]}.get(args["model"], [])
        page = [r for r in rows if r["id"] > last][: args["limit"]]
        return {"result": {"structuredContent": {"records": page}}}


def test_reader_by_mcp_walks_by_id_without_a_database_name_and_only_reads():
    many = [{**SNAP["employees"][0], "id": i, "name": f"Xodim {i}"} for i in range(1, 251)]
    fake = FakeMcp(many)
    cfg = odoo.OdooConfig.from_env({"ODOO_URL": "https://odoo.example/", "ODOO_API_KEY": "k", "ODOO_PROTOCOL": "mcp"})
    slept = []
    snap = odoo.OdooReader(cfg, fake, sleep=slept.append).snapshot()
    assert [e["id"] for e in snap["employees"]] == list(range(1, 251))
    reads = [c for c in fake.calls if c[2]["params"]["arguments"]["model"] == "hr.employee"
             and c[2]["params"]["name"] == "odoo_search_read"]
    assert [c[2]["params"]["arguments"]["domain"][0] for c in reads] == [["id", ">", 0], ["id", ">", 100], ["id", ">", 200]]
    assert {c[2]["params"]["name"] for c in fake.calls} == {"odoo_fields_get", "odoo_search_read"}
    with pytest.raises(odoo.OdooError) as e:
        odoo.OdooReader(cfg, fake)._call("hr.employee", "write", {})
    assert e.value.code == "odoo.write_refused"


def test_reader_by_mcp_out_of_scope_is_a_refusal_not_an_empty_list():
    cfg = odoo.OdooConfig.from_env({"ODOO_URL": "https://odoo.example", "ODOO_API_KEY": "k", "ODOO_PROTOCOL": "mcp"})
    refused = lambda url, h, b: {"jsonrpc": "2.0", "id": 1, "error": {"message": "Model hr.employee out of scope"}}  # noqa: E731
    with pytest.raises(odoo.OdooError) as e:
        odoo.OdooReader(cfg, refused, sleep=lambda s: None).snapshot()
    assert e.value.code == "odoo.denied"
    with pytest.raises(odoo.OdooError):
        odoo.OdooConfig.from_env({"ODOO_URL": "https://odoo.example", "ODOO_PROTOCOL": "mcp"})
