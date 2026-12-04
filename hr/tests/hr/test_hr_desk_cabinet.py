"""The HR desk over the whole cabinet (2026-11-20, the owner: «для age тоже самое сделай чтобы он по всему кабинету и по
всей бд отвечал»): marketplace/packages/hr-desk/cabinet.py reads every section of the HR cabinet with the pages' own
functions (the pay sheet, archive, entries, rules, journal, staff, attendance, check-ins, onboarding, recruiting) and
sqlro.py answers one read-only SELECT over the HR tables for the owner and HR's / finance's approvers. Rights are in code
from who asked; a group, a stranger and a run nobody asked get a refusal; nothing is written; long lists come in pages
that say whether they are complete; the sheet's totals are the page's totals to the so'm. Every name is invented."""

from __future__ import annotations

import contextlib
import importlib.util
from datetime import date
from pathlib import Path
from typing import Any, Dict, Optional

import pytest

from hrapp.apps.hr.attendance.models import AttendanceRecord
from hrapp.apps.hr.core.models import Department, EmployeeProfile, JobTitle, Office
from hrapp.apps.hr.payroll import sheet
from hrapp.apps.hr.payroll.models import PayrollProfile
from hrapp.apps.staff.models import Employee

pytestmark = pytest.mark.django_db

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "marketplace/packages/hr-desk"
OWNER = {"name": "Egasi", "telegram_id": 1001, "owner": True}
FINANCE = {"name": "Moliyachi", "telegram_id": 1004, "approver_for": ["finance"]}
STRANGER = {"name": "Sotuvchi", "telegram_id": 1003, "can_ask": ["hr"]}


def _load(name):
    spec = importlib.util.spec_from_file_location(f"test_hr_desk_{name}", PKG / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cabinet = _load("cabinet")
sqlro = _load("sqlro")


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(sheet, "_today", lambda: date(2026, 11, 20))
    monkeypatch.setenv("HR_ONEC_MODE", "demo")


def person(first, office, dep, job, salary, hired=date(2025, 1, 1)):
    st = Employee.objects.create(full_name=f"{first} Sinov", position="", status="active")
    emp = EmployeeProfile.objects.create(employee=st, first_name=first, last_name="Sinov", hired_at=hired, office=office,
                                         department=dep, job_title=job, status="ACTIVE")
    PayrollProfile.objects.create(employee=emp, base_salary=salary * 100)
    return emp


WORKDAYS = [d for d in range(1, 20) if date(2026, 11, d).isoweekday() <= 5]


@pytest.fixture
def world():
    chil, yun = Office.objects.create(name="Chilonzor filiali"), Office.objects.create(name="Yunusobod filiali")
    sav = Department.objects.create(key="savdo", name="Savdo")
    sot = JobTitle.objects.create(name="Sotuvchi")
    people = {}
    for i, (name, office, salary) in enumerate((("Anvar", chil, 8_400_000), ("Barno", yun, 6_000_000),
                                                ("Charos", yun, 7_000_000), ("Doniyor", chil, 9_000_000))):
        emp = person(name, office, sav, sot, salary)
        for d in WORKDAYS:
            kind = "ABSENT" if (i == 0 and d == 4) else "LATE" if (i == 1 and d in (17, 18)) else "ON_TIME"
            AttendanceRecord.objects.create(employee=emp, work_date=date(2026, 11, d), kind=kind, status="APPROVED")
        people[name] = emp
    return people


# ------------------------------------------------------------------ who may read
def test_the_owner_and_a_finance_approver_read_a_group_a_stranger_and_nobody_are_refused(world):
    for asker in (OWNER, FINANCE):
        for section in ("payroll", "staff", "attendance", "recruitment", "onboarding", "time_off"):
            assert not isinstance(cabinet.access(asker, section), dict), (asker["name"], section)
    for asker in (STRANGER, None, dict(OWNER, in_group=True)):
        for section in ("payroll", "staff", "attendance"):
            out = cabinet.access(asker, section)
            assert isinstance(out, dict) and out["refused"] is True
    assert cabinet.everyone(OWNER) and cabinet.everyone(FINANCE)
    assert not cabinet.everyone(STRANGER) and not cabinet.everyone(dict(OWNER, in_group=True)) and not cabinet.everyone(None)


def test_the_package_tools_refuse_a_stranger_and_a_group_and_hr_db_query_is_owner_and_approvers_only(world):
    for asker in (STRANGER, dict(OWNER, in_group=True)):
        app = FakeApp(asker)
        for tool, kw in (("hr_pay_sheet", {"month": "2026-11"}), ("hr_attendance_report", {}), ("hr_staff", {}),
                         ("hr_db_query", {"sql": "select count(*) from hr_employee_profile"}), ("hr_db_schema", {})):
            out = app.tools[tool](**kw)
            assert out.get("refused") is True, (asker, tool, out)
    app = FakeApp(OWNER)
    assert app.tools["hr_db_query"](sql="select count(*) as n from hr_employee_profile")["rows"] == [{"n": 4}]
    assert app.tools["hr_pay_sheet"](month="2026-11", rows=False)["people"] == 4


# ------------------------------------------------------------------ numbers are the page's own
def test_the_pay_sheet_totals_are_the_pages_totals_to_the_som_also_for_one_filial(world):
    acc = cabinet.access(OWNER, "payroll")
    page_rows = sheet.sheet(cabinet.caller_of(acc), date(2026, 11, 1))
    with cabinet.read_only():
        out = cabinet.pay_sheet(acc, "2026-11")
        chil = cabinet.pay_sheet(acc, "2026-11", filial="chilonzor")
    rows = [dict(r["values"], name=r["name"]) for r in page_rows["rows"]]
    assert out["totals"] == page_rows["totals"]                                  # the page's own total row
    assert out["totals"]["qolga"] == sum(r["qolga"] for r in rows) and out["totals"]["qolga"] > 0
    assert out["people"] == len(rows) == 4 and out["page"]["complete"] is True
    want = sum(r["qolga"] for r in rows if r["filial"] == "Chilonzor filiali")
    assert chil["filters"] == {"filial": "Chilonzor filiali"} and chil["totals"]["qolga"] == want and chil["people"] == 2
    assert sum(f["totals"]["qolga"] for f in out["by_filial"]) == out["totals"]["qolga"]
    one = cabinet.pay_person(acc, "Anvar", "2026-11")
    anvar = next(r for r in rows if r["name"].startswith("Anvar"))
    assert one["sheet_row"]["qolga"] == anvar["qolga"] and one["sheet_row"]["kelmagan"] == anvar["kelmagan"] >= 1


def test_attendance_names_who_was_late_this_week_for_the_whole_company(world):
    acc = cabinet.access(OWNER, "attendance")
    with cabinet.read_only():
        out = cabinet.attendance(acc, "2026-11-16", "2026-11-20", kind="LATE")
    assert out["day_totals"]["LATE"] == 2 and out["people_asked"] == 4 and out["page"]["complete"] is True
    assert {d["name"] for d in out["days"]} == {"Barno Sinov"}


# ------------------------------------------------------------------ paging never cuts silently
def test_a_long_list_comes_in_pages_that_say_so_and_join_to_the_whole():
    rows = [{"i": i, "text": "x" * 200} for i in range(300)]
    seen, offset, first = [], 0, None
    while True:
        p = cabinet.page(rows, offset, budget=5000)
        first = first or p["page"]
        seen += p["rows"]
        if "next_offset" not in p["page"]:
            break
        offset = p["page"]["next_offset"]
    assert first["complete"] is False and "offset=" in first["note"] and first["total"] == 300
    assert [r["i"] for r in seen] == list(range(300))
    assert cabinet.page(rows[:3])["page"] == {"offset": 0, "shown": 3, "total": 3, "complete": True}


# ------------------------------------------------------------------ the database door only reads
@pytest.mark.parametrize("sql", [
    "insert into hr_job (title) values ('x')", "update hr_employee_profile set status = 'X'", "delete from hr_job",
    "select 1; select 2", "select * from pg_catalog.pg_user", "select * from pg_user", "select * from web_users",
    "select * from information_schema.tables", "select query_to_xml('select 1', true, true, '')",
    "select set_config('a', 'b', false)", "with x as (delete from hr_job returning *) select * from x",
    "select * from hr_job for update", "select * from hr_personal_info", "select E'\\x41'", "select 1 -- c",
    "select pg_sleep(10)", "drop table hr_job", "select * from public.hr_job",
])
def test_hr_db_query_refuses_anything_but_one_plain_select(world, sql):
    out = sqlro.query("default", sql)
    assert "error" in out and "rows" not in out, (sql, out)


def test_hr_db_query_hides_personal_columns_counts_and_pages(world):
    hidden = sqlro.query("default", "select birth_date from hr_employee_profile")
    assert "error" in hidden
    by_office = sqlro.query("default", "select o.name, count(e.id) as n from hr_employee_profile e join hr_office o "
                                       "on o.id = e.office_id group by o.name order by o.name")
    assert by_office["rows"] == [{"name": "Chilonzor filiali", "n": 2}, {"name": "Yunusobod filiali", "n": 2}]
    assert by_office["read_only"] is True and by_office["page"]["complete"] is True
    many = sqlro.query("default", "select work_date, kind from hr_attendance_record order by id")
    assert many["page"]["total"] == 4 * len(WORKDAYS)
    if not many["page"]["complete"]:
        rest = sqlro.query("default", "select work_date, kind from hr_attendance_record order by id",
                           offset=many["page"]["next_offset"])
        assert rest["page"]["offset"] == many["page"]["next_offset"]
    schema = sqlro.schema_answer("default")
    names = {t["table"] for t in schema["rows"]}
    assert "hr_employee_profile" in names and "web_users" not in names and "hr_personal_info" not in names
    cols = next(t for t in schema["rows"] if t["table"] == "hr_employee_profile")["columns"]
    assert "birth_date" not in cols and "first_name" in cols


def test_nothing_the_cabinet_reads_is_written(world):
    before = AttendanceRecord.objects.count()
    acc = cabinet.access(OWNER, "attendance")
    with cabinet.read_only():
        cabinet.checkin_today(acc)
        AttendanceRecord.objects.filter(kind="LATE").delete()          # even a write inside is rolled back
    assert AttendanceRecord.objects.count() == before


def test_the_guide_reaches_hr_head_and_payroll_only():
    app = FakeApp(OWNER)
    text = app.contexts[0]({"department": "hr", "id": "hr.head"}, "")
    assert "hr_pay_sheet" in text and "hr_db_query" in text and "next_offset" in text
    assert "hr_pay_sheet" in app.contexts[0]({"department": "hr", "id": "hr.payroll"}, "")
    assert "hr_pay_sheet" not in (app.contexts[0]({"department": "hr", "id": "hr.recruiter"}, "") or "")


# ------------------------------------------------------------------ the package wired to a fake engine
class FakeEngine:
    lang = "uz"

    def __init__(self, asker: Optional[Dict[str, Any]]) -> None:
        self._asker = asker

    def asker(self):
        return self._asker


class FakeStore:
    @contextlib.contextmanager
    def using(self):
        yield "default"


class FakeApp:
    def __init__(self, asker: Optional[Dict[str, Any]]) -> None:
        self.engine, self.store = FakeEngine(asker), FakeStore()
        self.tools: Dict[str, Any] = {}
        self.contexts: list = []
        spec = importlib.util.spec_from_file_location("hr_desk_provider_cab", PKG / "provider.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.register(self)

    def tool(self, name):
        def deco(fn):
            self.tools[name] = fn
            return fn
        return deco

    def context(self, fn):
        self.contexts.append(fn)
        return fn


# ------------------------------------------------------------------ waiting time off has no default period (2026-11-27)
def test_waiting_time_off_is_counted_whatever_its_dates_and_a_period_says_what_it_left_out(world):
    """The audit: «nechta ta'til arizasi kutyapti» — the agent passed 2026..2027 itself and said 0 while 3 were waiting.
    status=PENDING without dates is every waiting request; with dates the answer names the waiting ones outside."""
    from hrapp.apps.hr.time_off.models import LeaveRequest, LeaveType
    kind = LeaveType.objects.create(name="Yillik ta'til", paid=True)
    for who, d1, d2, st in (("Anvar", date(2025, 6, 2), date(2025, 6, 6), "PENDING"),
                            ("Barno", date(2026, 11, 23), date(2026, 11, 25), "PENDING"),
                            ("Charos", date(2028, 3, 1), date(2028, 3, 3), "PENDING"),
                            ("Doniyor", date(2026, 11, 9), date(2026, 11, 10), "APPROVED")):
        LeaveRequest.objects.create(employee=world[who], leave_type=kind, date_from=d1, date_to=d2,
                                    total_days=(d2 - d1).days + 1, status=st)
    app = FakeApp(OWNER)
    for word in ("PENDING", "pending", "kutilmoqda", "ожидает"):
        out = app.tools["hr_time_off"](status=word)
        assert out["requests"] == 3 and out["by_status"] == {"PENDING": 3}, (word, out)
        assert out["date_from"] is None and out["date_to"] is None and "empty" not in out
    narrowed = app.tools["hr_time_off"](status="PENDING", date_from="2026-01-01", date_to="2027-12-31")
    assert narrowed["requests"] == 1 and narrowed["pending_outside_period"] == 2 and "status=PENDING" in narrowed["note"]
    every = app.tools["hr_time_off"](date_from="2025-01-01", date_to="2028-12-31")
    assert every["by_status"] == {"PENDING": 3, "APPROVED": 1}
    guide = (PKG / "package.yaml").read_text(encoding="utf-8")
    assert "status=PENDING and NO dates" in guide
