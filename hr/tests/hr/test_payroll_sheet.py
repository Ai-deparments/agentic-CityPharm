"""The month's payroll sheet (owner 20.11, hrapp/apps/hr/payroll/sheet.py): every employee built from the people and
the rules (never empty), the deduction for an absent day from attendance, the KPI percent, own columns with formulas
(a safe parser, never eval), totals of any column following the filters, a bonus from the row, closing the month in
confirmations into the archive, a closed month changed only after finance approves (never by the one who asked), every
change in the journal, the rights (finance only its methods, an employee 403), and the finance MCP agreeing with the page
to the so'm. Every person and number here is made up."""

from __future__ import annotations

import json
from datetime import date

import pytest
from django.db import connection
from django.test import Client

from hrapp.apps.accounts.backends import LOGIN_THROTTLE
from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.attendance.models import AttendanceRecord
from hrapp.apps.hr.core.models import Department, EmployeeProfile, JobTitle, Office, RoleScope, Scope
from hrapp.apps.hr.payroll import finance_mcp, formula, sheet
from hrapp.apps.hr.payroll.models import PayrollProfile, SheetChange, SheetMonth
from hrapp.apps.hr.time_off.models import Holiday
from hrapp.apps.staff.models import Employee

GOOD = "plov-va-choy-har-kuni"
TOKEN = "fin-" + "k7Qw9xZ2" * 5
ALL = HrCaller(None, None, Scope.ALL, True)
NOV = date(2026, 11, 1)
HR = ["hr.pages", "hr.payroll.view", "hr.payroll.edit", "hr.payroll_admin.view", "hr.payroll_admin.edit"]
FIN = ["hr.pages", "hr.payroll_finance.view", "hr.payroll_finance.edit"]
EMP = ["hr.pages", "hr.time_off.view", "hr.attendance.view"]


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    LOGIN_THROTTLE.hits.clear()
    monkeypatch.setattr(sheet, "_today", lambda: date(2026, 11, 20))
    monkeypatch.setenv("HR_ONEC_MODE", "demo")


def role(key, permissions, scope="ALL"):
    row = Role.objects.create(key=key, name=key)
    for p in permissions:
        RolePermission.objects.create(role=row, permission=p)
    RoleScope.objects.create(role=row, scope=scope)
    return row


def account(username, role_key):
    return WebUser.objects.create_user(username, GOOD, username.title(), f"{username}@example.uz", [role_key])


def person(first, office, dep, job, salary, hired=date(2025, 1, 1)):
    st = Employee.objects.create(full_name=f"{first} Sinov", position="", status="active")
    emp = EmployeeProfile.objects.create(employee=st, first_name=first, last_name="Sinov", hired_at=hired, office=office,
                                         department=dep, job_title=job, status="ACTIVE")
    PayrollProfile.objects.create(employee=emp, base_salary=salary * 100)
    return emp


def present(emp, days, absent=()):
    for d in days:
        AttendanceRecord.objects.create(employee=emp, work_date=date(2026, 11, d), kind="ABSENT" if d in absent else "ON_TIME",
                                        status="APPROVED")


WORKDAYS_BEFORE_20 = [d for d in range(1, 20) if date(2026, 11, d).isoweekday() <= 5]   # Mon–Fri up to the 19th


class Signed:
    def __init__(self, username):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
        r = self.client.post("/api/auth/login", data=json.dumps({"login": username, "password": GOOD}), content_type="application/json")
        assert r.status_code == 200, r.content
        self.csrf = r.json()["csrf"]

    def get(self, path, **query):
        return self.client.get("/api/hr/" + path, query)

    def post(self, path, data=None):
        return self.client.post("/api/hr/" + path, data=json.dumps(data or {}), content_type="application/json", HTTP_X_CSRF_TOKEN=self.csrf)


@pytest.fixture
def world(db):
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE web_role_permissions DROP CONSTRAINT IF EXISTS web_role_permissions_permission_check")
    role("t_hr", HR)
    role("t_hr2", HR)
    role("t_fin", FIN)
    role("t_emp", EMP, "SELF")
    for n, k in (("hrbek", "t_hr"), ("hrjon", "t_hr2"), ("moliya", "t_fin"), ("xodim", "t_emp")):
        account(n, k)
    chil = Office.objects.create(name="Chilonzor")
    yun = Office.objects.create(name="Yunusobod")
    sav = Department.objects.create(key="savdo", name="Savdo")
    mol = Department.objects.create(key="moliyab", name="Moliya")
    sot = JobTitle.objects.create(name="Sotuvchi")
    his = JobTitle.objects.create(name="Hisobchi")
    a = person("Anvar", chil, sav, sot, 8_400_000)
    b = person("Barno", yun, sav, sot, 6_000_000)
    c = person("Charos", yun, mol, his, 7_000_000)
    d = person("Doniyor", chil, mol, his, 9_000_000, hired=date(2026, 11, 16))
    present(a, WORKDAYS_BEFORE_20, absent=(4,))                       # one absent day
    present(b, [x for x in WORKDAYS_BEFORE_20 if x != 12])            # the 12th: no record at all while kept
    # Charos: no attendance kept this month → no deduction, marked
    return {"a": a, "b": b, "c": c, "d": d}


def row(s, emp):
    return next(r for r in s["rows"] if r["employeeId"] == emp.id)


# ------------------------------------------------------------------ the rules
def test_absence_deduction_kpi_and_the_never_empty_table(world):
    s = sheet.sheet(ALL, NOV)
    assert s["countAll"] == 4 and s["status"] == "OPEN"
    a = row(s, world["a"])["values"]
    assert a["ish_kuni"] == 21 and a["kelmagan"] == 1                 # November 2026: 21 working days Mon–Fri
    assert a["oklad_davomat"] == 8_000_000 and a["ushlanma"] == 400_000   # 8 400 000 / 21 per day
    assert a["kpi_foiz"] == 10.0 and a["kpi"] == 800_000              # the default KPI % of the salary earned
    assert a["qolga"] == 8_800_000
    b = row(s, world["b"])["values"]
    assert b["kelmagan"] == 1 and b["oklad_davomat"] == round(6_000_000 * 20 / 21)
    c = row(s, world["c"])
    assert c["noAttendance"] is True and c["values"]["kelmagan"] == 0 and c["values"]["oklad_davomat"] == 7_000_000
    d = row(s, world["d"])["values"]                                  # hired on the 16th: 11 of 21 working days
    assert d["kelmagan"] == 0 and d["oklad_davomat"] == round(9_000_000 * 11 / 21)
    # a holiday is not a working day
    Holiday.objects.create(name="Bayram", date_from=date(2026, 11, 2), date_to=date(2026, 11, 2))
    a2 = row(sheet.sheet(ALL, NOV), world["a"])["values"]
    assert a2["ish_kuni"] == 20 and a2["oklad_davomat"] == 8_400_000 * 19 // 20


def test_a_persons_own_kpi_and_the_setting(world):
    sheet.save_config({"kpiPercent": "5"}, "hrbek", True)
    with pytest.raises(HrError):
        sheet.save_config({"kpiPercent": "5"}, "hrbek", False)        # the default % is a payroll setting
    sheet.set_cell(ALL, NOV, {"employeeId": world["a"].id, "column": "kpi_foiz", "value": "12,5"}, "hrbek")
    s = sheet.sheet(ALL, NOV)
    assert row(s, world["a"])["values"]["kpi"] == 1_000_000 and row(s, world["a"])["kpiOwn"] is True
    assert row(s, world["c"])["values"]["kpi"] == 350_000


def test_the_formula_parser_is_safe_and_computes():
    env = {"oklad": 8_000_000, "bonus": 500_000, "kpi": 800_000, "kelmagan": 2, "zero": 0}
    from decimal import Decimal
    env = {k: Decimal(v) for k, v in env.items()}
    ev = lambda text: formula.evaluate(formula.parse(text), env)
    assert ev("=oklad*0.1") == 800_000
    assert ev("=bonus+kpi") == 1_300_000
    assert ev("=SUM(bonus, kpi, 100)") == 1_300_100
    assert ev("=MIN(oklad, 5000000)") == 5_000_000 and ev("=MAX(1,2,3)") == 3
    assert ev("=IF(kelmagan>1, 0, bonus)") == 0 and ev("=IF(kelmagan<=1; 0; bonus)") == 500_000
    assert ev("=ROUND(oklad/3, -3)") == 2_667_000 and ev("=ROUND(10/4)") == 3
    assert ev("=-ABS(-5)+(2*3)") == 1
    assert ev("=oklad/zero") is None and ev("=yoq+1") is None          # empty, not an error
    for bad in ("=__import__('os')", "=oklad.__class__", "=open(1)", "=eval(1)", "=1+", "=(1", "=oklad oklad", "=", "=1;2",
                "=lambda: 1", "=[1]", "=a**b", "=x" * 200):
        with pytest.raises(formula.FormulaError):
            formula.check(bad, ["oklad", "a", "b", "x"])
    with pytest.raises(formula.FormulaError):
        formula.check("=premiya*2", ["oklad"])


# ------------------------------------------------------------------ the page's API
def test_own_columns_hidden_columns_bonus_from_the_row_and_totals_by_column_and_filter(world):
    hr = Signed("hrbek")
    r = hr.post("payroll/sheet/config", {"customColumns": [
        {"label": "Yoʻl haqi", "kind": "manual", "format": "money", "addToTotal": True},
        {"label": "Oklad 10%", "kind": "formula", "formula": "=oklad*0.1"},
        {"label": "Bonus+KPI", "kind": "formula", "formula": "=bonus+kpi"}], "hidden": ["lavozim", "qolga"]})
    assert r.status_code == 200, r.content
    keys = [c["key"] for c in r.json()["customColumns"]]
    assert keys == ["yol_haqi", "oklad_10", "bonuskpi"]
    assert "qolga" not in r.json()["hidden"] and "lavozim" in r.json()["hidden"]      # the total is never hidden
    assert hr.post("payroll/sheet/config", {"customColumns": [{"label": "X", "kind": "formula", "formula": "=__import__('os')"}]}).status_code == 400
    assert hr.post("payroll/sheet/bonus", {"month": "2026-11", "employeeId": world["a"].id, "amount": 500000}).status_code == 400   # reason
    assert hr.post("payroll/sheet/bonus", {"month": "2026-11", "employeeId": world["a"].id, "amount": "500 000",
                                           "reason": "Reja oshirildi"}).status_code == 201
    assert hr.post("payroll/sheet/cell", {"month": "2026-11", "employeeId": world["a"].id, "column": "yol_haqi", "value": 200000}).status_code == 200
    assert hr.post("payroll/sheet/cell", {"month": "2026-11", "employeeId": world["a"].id, "column": "oklad", "value": 1}).status_code == 400
    s = hr.get("payroll/sheet", month="2026-11").json()
    a = row(s, world["a"])["values"]
    assert a["bonus"] == 500_000 and a["oklad_10"] == 840_000 and a["bonuskpi"] == 500_000 + 800_000 + 0
    assert a["qolga"] == 8_000_000 + 500_000 + 800_000 + 200_000     # the manual column is added to the total
    assert next(c for c in s["columns"] if c["key"] == "lavozim")["hidden"] is True
    # totals: every numeric column, own ones included, and the filters narrow them
    for key in ("oklad", "qolga", "karta", "oklad_10", "bonuskpi", "yol_haqi", "kpi"):
        assert s["totals"][key] == sum(r["values"][key] or 0 for r in s["rows"])
    assert s["totals"]["oklad"] == 8_400_000 + 6_000_000 + 7_000_000 + 9_000_000
    chil = hr.get("payroll/sheet", month="2026-11", filial="Chilonzor").json()
    assert chil["count"] == 2 and chil["totals"]["oklad"] == 8_400_000 + 9_000_000
    both = hr.get("payroll/sheet", month="2026-11", filial="Yunusobod", bolim="Moliya").json()
    assert both["count"] == 1 and both["totals"]["qolga"] == row(s, world["c"])["values"]["qolga"]
    assert sum(g["totals"]["qolga"] for g in s["byFilial"]) == s["totals"]["qolga"]
    # the card: 1C demo, marked, never more than the total; a typed amount wins
    assert all(r["kartaSource"] == "1c_demo" and 0 < r["values"]["karta"] <= r["values"]["qolga"] for r in s["rows"])
    hr.post("payroll/sheet/cell", {"month": "2026-11", "employeeId": world["b"].id, "column": "karta", "value": 3000000})
    b = row(hr.get("payroll/sheet", month="2026-11").json(), world["b"])
    assert b["kartaSource"] == "manual" and b["values"]["naqd"] == b["values"]["qolga"] - 3_000_000
    assert SheetChange.objects.filter(column="bonus", changed_by="hrbek").count() == 1


def test_rights_finance_reads_and_decides_only_an_employee_gets_403(world):
    emp = Signed("xodim")
    for path in ("payroll/sheet", "payroll/sheet/months", "payroll/sheet/requests", "payroll/sheet/changes", "payroll/sheet/close-preview"):
        assert emp.get(path, month="2026-11").status_code == 403, path
    for path in ("payroll/sheet/bonus", "payroll/sheet/cell", "payroll/sheet/config", "payroll/sheet/close", "payroll/sheet/requests",
                 "payroll/sheet/finish", "payroll/sheet/requests/1/decide"):
        assert emp.post(path, {"month": "2026-11"}).status_code == 403, path
    fin = Signed("moliya")
    assert fin.get("payroll/sheet", month="2026-11").status_code == 200
    assert fin.get("payroll/sheet/months").status_code == 200
    for path in ("payroll/sheet/bonus", "payroll/sheet/cell", "payroll/sheet/config", "payroll/sheet/close", "payroll/sheet/requests",
                 "payroll/sheet/finish"):
        assert fin.post(path, {"month": "2026-11", "employeeId": world["a"].id, "amount": 1, "reason": "x"}).status_code == 403, path
    assert fin.get("payroll/sheet/close-preview", month="2026-11").status_code == 403
    hr = Signed("hrbek")
    assert hr.post("payroll/sheet/requests/1/decide", {"decision": "approve"}).status_code == 403   # HR does not approve


# ------------------------------------------------------------------ closing, the archive, finance's approval
def test_closing_in_confirmations_then_changes_only_after_finance_approves(world):
    hr, hr2, fin = Signed("hrbek"), Signed("hrjon"), Signed("moliya")
    hr.post("payroll/sheet/bonus", {"month": "2026-11", "employeeId": world["a"].id, "amount": 300000, "reason": "Sotuv"})
    preview = hr.get("payroll/sheet/close-preview", month="2026-11").json()
    page = hr.get("payroll/sheet", month="2026-11").json()
    assert preview["count"] == 4 and preview["totals"] == page["totals"] and preview["confirmWord"] == "noyabr"
    assert {g["name"] for g in preview["byFilial"]} == {"Chilonzor", "Yunusobod"}
    assert hr.post("payroll/sheet/close", {"month": "2026-11", "confirm": "dekabr", "acknowledged": True}).status_code == 400
    assert hr.post("payroll/sheet/close", {"month": "2026-11", "confirm": "noyabr"}).status_code == 400   # not acknowledged
    assert hr.post("payroll/sheet/close", {"month": "2026-12", "confirm": "dekabr", "acknowledged": True}).status_code == 409   # future
    r = hr.post("payroll/sheet/close", {"month": "2026-11", "confirm": "Noyabr", "acknowledged": True})
    assert r.status_code == 200 and r.json()["qolga"] == page["totals"]["qolga"]
    assert hr.post("payroll/sheet/close", {"month": "2026-11", "confirm": "noyabr", "acknowledged": True}).status_code == 409
    closed = hr.get("payroll/sheet", month="2026-11").json()
    assert closed["status"] == "CLOSED" and closed["totals"] == page["totals"]
    # read-only now: no bonus, no cell, a new attendance mark changes nothing
    assert hr.post("payroll/sheet/bonus", {"month": "2026-11", "employeeId": world["a"].id, "amount": 1, "reason": "x"}).status_code == 409
    assert hr.post("payroll/sheet/cell", {"month": "2026-11", "employeeId": world["a"].id, "column": "bonus", "value": 1}).status_code == 409
    AttendanceRecord.objects.filter(employee=world["a"], work_date=date(2026, 11, 4)).update(kind="ON_TIME")
    assert hr.get("payroll/sheet", month="2026-11").json()["totals"] == page["totals"]
    # a request needs a reason; finance decides, never the one who asked
    assert hr.post("payroll/sheet/requests", {"month": "2026-11", "reason": ""}).status_code == 400
    req = hr.post("payroll/sheet/requests", {"month": "2026-11", "reason": "Anvarga bonus notoʻgʻri kiritilgan"}).json()
    assert req["status"] == "PENDING"
    assert hr.post("payroll/sheet/requests", {"month": "2026-11", "reason": "yana bir soʻrov"}).status_code == 409
    assert hr.post("payroll/sheet/cell", {"month": "2026-11", "employeeId": world["a"].id, "column": "bonus", "value": 1}).status_code == 409
    with pytest.raises(HrError):
        sheet.decide(req["id"], {"decision": "approve"}, "hrbek")       # self-approval
    assert fin.post(f"payroll/sheet/requests/{req['id']}/decide", {"decision": "approve", "note": "mayli"}).json()["status"] == "APPROVED"
    before = row(hr.get("payroll/sheet", month="2026-11").json(), world["a"])["values"]["qolga"]
    r = hr2.post("payroll/sheet/cell", {"month": "2026-11", "employeeId": world["a"].id, "column": "bonus", "value": 500000,
                                        "note": "toʻgʻrilandi"})
    assert r.status_code == 200 and r.json()["qolga"] == before + 200_000
    assert hr2.post("payroll/sheet/cell", {"month": "2026-11", "employeeId": world["a"].id, "column": "ushlanma", "value": 1}).status_code == 400
    s = hr.get("payroll/sheet", month="2026-11").json()
    assert s["edited"] is True and s["editing"] is True and s["totals"]["qolga"] == page["totals"]["qolga"] + 200_000
    assert hr.post("payroll/sheet/finish", {"month": "2026-11"}).json()["status"] == "DONE"
    assert hr.post("payroll/sheet/cell", {"month": "2026-11", "employeeId": world["a"].id, "column": "bonus", "value": 1}).status_code == 409
    # a rejection needs a note; it stays visible
    req2 = hr.post("payroll/sheet/requests", {"month": "2026-11", "reason": "Kartadagi summa 1C bilan mos emas"}).json()
    assert fin.post(f"payroll/sheet/requests/{req2['id']}/decide", {"decision": "reject"}).status_code == 400
    assert fin.post(f"payroll/sheet/requests/{req2['id']}/decide", {"decision": "reject", "note": "1C toʻgʻri"}).json()["status"] == "REJECTED"
    reqs = fin.get("payroll/sheet/requests", month="2026-11").json()["items"]
    assert [x["status"] for x in reqs] == ["REJECTED", "DONE"] and reqs[1]["changes"] == 1
    journal = fin.get("payroll/sheet/changes", month="2026-11").json()["items"]
    change = next(c for c in journal if c["column"] == "bonus" and c["requestId"] == req["id"])
    assert (change["before"], change["after"], change["by"]) == ("300000", "500000", "hrjon")
    assert change["totalAfter"] - change["totalBefore"] == 200_000
    assert {c["column"] for c in journal} >= {"__close__", "__decision__", "__finish__", "bonus"}
    months = fin.get("payroll/sheet/months").json()["items"]
    assert months[0]["month"] == "2026-11" and months[0]["edited"] is True and months[0]["qolga"] == s["totals"]["qolga"]


# ------------------------------------------------------------------ the finance MCP agrees with the page
def mcp(message):
    client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
    return client.post(finance_mcp.PATH, data=json.dumps(message), content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {TOKEN}")


def tool(name, **args):
    r = mcp({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
    assert r.status_code == 200
    return r.json()["result"]


def test_the_finance_mcp_gives_the_pages_figures_to_the_som_and_decides(world, monkeypatch):
    monkeypatch.setenv(finance_mcp.ENV_VAR, TOKEN)
    hr = Signed("hrbek")
    hr.post("payroll/sheet/bonus", {"month": "2026-11", "employeeId": world["b"].id, "amount": 123457, "reason": "Sotuv"})
    hr.post("payroll/sheet/config", {"customColumns": [{"label": "Yarmi", "kind": "formula", "formula": "=qolga/3"}]})
    page = hr.get("payroll/sheet", month="2026-11").json()
    m = tool("sheet_month", month="2026-11")["structuredContent"]
    assert m["totals"] == page["totals"] and m["final"] is False and m["unit"] == "so'm"
    assert {r["employeeNo"]: r["qolga"] for r in m["rows"]} == {r["employeeNo"]: r["values"]["qolga"] for r in page["rows"]}
    assert sum(r["yarmi"] for r in m["rows"]) == page["totals"]["yarmi"]
    by = tool("sheet_totals", month="2026-11", by="filial")["structuredContent"]
    assert sum(g["totals"]["qolga"] for g in by["groups"]) == page["totals"]["qolga"]
    f = tool("sheet_month", month="2026-11", bolim="Savdo")["structuredContent"]
    assert f["count"] == 2 and f["totals"]["qolga"] == hr.get("payroll/sheet", month="2026-11", bolim="Savdo").json()["totals"]["qolga"]
    assert "account" not in json.dumps(m) and "bank" not in json.dumps(m)
    # closed: the archive's figures; a request decided over MCP
    hr.post("payroll/sheet/close", {"month": "2026-11", "confirm": "noyabr", "acknowledged": True})
    months = tool("sheet_months")["structuredContent"]["months"]
    nov = next(x for x in months if x["month"] == "2026-11")
    assert nov["final"] is True and nov["qolga"] == page["totals"]["qolga"]
    assert tool("sheet_month", month="2026-11")["structuredContent"]["totals"] == page["totals"]
    req = hr.post("payroll/sheet/requests", {"month": "2026-11", "reason": "Barnoning bonusi qayta koʻrilsin"}).json()
    pending = tool("sheet_edit_requests", status="PENDING")["structuredContent"]["requests"]
    assert [p["id"] for p in pending] == [req["id"]]
    assert tool("sheet_decide", request=req["id"], decision="reject")["isError"] is True          # a rejection needs a note
    out = tool("sheet_decide", request=req["id"], decision="approve")["structuredContent"]["request"]
    assert out["status"] == "APPROVED" and out["decidedBy"].startswith("moliya-mcp:")
    assert tool("sheet_decide", request=req["id"], decision="approve")["isError"] is True         # once
    assert any(c["column"] == "__decision__" for c in tool("sheet_changes", month="2026-11")["structuredContent"]["changes"])
    assert tool("sheet_month", month="nov")["isError"] is True


def test_an_own_column_belongs_to_its_month_and_a_closed_month_never_gets_it(world):
    """Owner 20.11: a column made in November is November's ("faqat shu oy"); "shu oy va keyingi oylar" carries it on.
    A closed month keeps the columns it was closed with, whatever is added later."""
    hr = Signed("hrbek")
    assert hr.post("payroll/sheet/close", {"month": "2026-10", "confirm": "oktabr", "acknowledged": True}).status_code == 200
    october = hr.get("payroll/sheet", month="2026-10").json()
    keys = lambda month: [c["key"] for c in hr.get("payroll/sheet", month=month).json()["columns"] if c["custom"]]
    r = hr.post("payroll/sheet/config", {"month": "2026-11", "customColumns": [
        {"label": "Yoʻl haqi", "kind": "manual", "format": "money", "addToTotal": True}]})
    assert r.status_code == 200, r.content
    assert r.json()["customColumns"][0]["from"] == "2026-11" and r.json()["customColumns"][0]["scope"] == "month"
    assert keys("2026-11") == ["yol_haqi"]
    assert keys("2026-10") == [] and keys("2026-12") == [] and keys("2026-09") == []
    assert hr.post("payroll/sheet/cell", {"month": "2026-12", "employeeId": world["a"].id, "column": "yol_haqi", "value": 1}).status_code == 400
    # "this month and the next ones"
    cols = r.json()["customColumns"] + [{"label": "Ovqat", "kind": "manual", "format": "money", "scope": "onward"}]
    r = hr.post("payroll/sheet/config", {"month": "2026-11", "customColumns": cols})
    assert r.status_code == 200, r.content
    assert keys("2026-11") == ["yol_haqi", "ovqat"] and keys("2026-12") == ["ovqat"] and keys("2027-01") == ["ovqat"]
    assert keys("2026-10") == [] and keys("2026-09") == []
    # the list shows each column's months and where it is; a closed month cannot be picked
    page = hr.get("payroll/sheet", month="2026-12").json()
    assert [(c["key"], c["from"], c["scope"], c["here"]) for c in page["allCustom"]] == [
        ("yol_haqi", "2026-11", "month", False), ("ovqat", "2026-11", "onward", True)]
    assert hr.post("payroll/sheet/config", {"month": "2026-10", "customColumns": cols + [
        {"label": "Eski", "kind": "manual", "format": "money"}]}).status_code == 409
    # the scope can be changed later: Yoʻl haqi now goes on too
    cols = [dict(c, scope="onward") if c["key"] == "yol_haqi" else c for c in r.json()["customColumns"]]
    assert hr.post("payroll/sheet/config", {"month": "2026-12", "customColumns": cols}).status_code == 200
    assert keys("2026-12") == ["yol_haqi", "ovqat"] and keys("2026-10") == []
    # October, closed before all of this, is exactly as it was
    after = hr.get("payroll/sheet", month="2026-10").json()
    assert after["columns"] == october["columns"] and after["totals"] == october["totals"]
    assert after["allCustom"] == []
    # the finance MCP sees the same months
    out, _ = finance_mcp._sheet_tool("sheet_month", {"month": "2026-10"}, "t")
    assert not any(c.get("custom") for c in out["columns"])


def test_column_order_formula_into_the_total_and_the_preview(world):
    hr = Signed("hrbek")
    r = hr.post("payroll/sheet/config", {"month": "2026-11", "customColumns": [
        {"label": "Ustama", "kind": "formula", "formula": "=oklad*0.05", "addToTotal": True}],
        "order": ["qolga", "bonus", "nope"]})
    assert r.status_code == 200, r.content
    assert r.json()["order"] == ["qolga", "bonus"]
    s = hr.get("payroll/sheet", month="2026-11").json()
    assert [c["key"] for c in s["columns"]][:2] == ["qolga", "bonus"]
    a = row(s, world["a"])["values"]
    assert a["ustama"] == 420_000 and a["qolga"] == a["oklad_davomat"] + a["bonus"] + a["kpi"] + 420_000
    # added to the total, it cannot read the total
    bad = hr.post("payroll/sheet/config", {"month": "2026-11", "customColumns": [
        {"label": "Aylanma", "kind": "formula", "formula": "=qolga*0.1", "addToTotal": True}]})
    assert bad.status_code == 400
    # the dialog's preview: three people, the value and the new total
    p = hr.post("payroll/sheet/formula-check", {"formula": "=oklad*0.1", "month": "2026-11",
                                                "column": {"label": "Yangi", "kind": "formula", "formula": "=oklad*0.1", "addToTotal": True}}).json()
    assert p["ok"] and len(p["preview"]) == 3 and p["preview"][0]["name"] == "Anvar Sinov"
    assert p["preview"][0]["value"] == 840_000 and p["preview"][0]["qolga"] == p["preview"][0]["qolgaBefore"] + 840_000
    assert hr.post("payroll/sheet/formula-check", {"formula": "=okladx*2"}).json() == {"ok": False, "error": "nomaʼlum ustun: okladx"}


# ------------------------------------------------------------------ the Excel file (owner 20.11)
def _xlsx_rows(body: bytes):
    import io
    import re
    import zipfile
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        names = z.namelist()
        xml = z.read("xl/worksheets/sheet1.xml").decode()
    cells = []
    for row in re.findall(r"<row [^>]*>(.*?)</row>", xml):
        cells.append([(t or v) for t, v in re.findall(r'<c r="[A-Z]+\d+"[^>]*?(?:/>|>(?:<is><t[^>]*>(.*?)</t></is>|<v>(.*?)</v>)</c>)', row)])
    return names, cells


def test_the_excel_file_is_the_page_with_its_filters_and_rights(world):
    hr = Signed("hrbek")
    page = hr.get("payroll/sheet", month="2026-11", filial="Chilonzor").json()
    r = hr.get("payroll/sheet/export", month="2026-11", filial="Chilonzor", lang="ru")
    assert r.status_code == 200
    assert r["Content-Type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert "ish-haqi-2026-11-Chilonzor.xlsx" in r["Content-Disposition"]
    names, rows = _xlsx_rows(r.content)
    assert "xl/worksheets/sheet2.xml" in names                                  # the totals by branch
    head = next(i for i, x in enumerate(rows) if x and x[0] == "№")
    people, total = rows[head + 1:-1], rows[-1]
    assert len(people) == page["count"] == 2                                     # Anvar and Doniyor, nobody from Yunusobod
    assert {p[1] for p in people} == {x["name"] for x in page["rows"]}
    assert rows[head][-1] == "На руки (итого)" and total[0] == "Итого"           # Qoʻlga last, as on the page
    assert int(total[-1]) == page["totals"]["qolga"] == sum(int(p[-1]) for p in people)
    assert Signed("moliya").get("payroll/sheet/export", month="2026-11").status_code == 200
    assert Signed("xodim").get("payroll/sheet/export", month="2026-11").status_code == 403
