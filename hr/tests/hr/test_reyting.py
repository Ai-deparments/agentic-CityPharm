"""The employees' rating (owner 21.11, hrapp/apps/hr/reyting): a score per part of the system, each from its own
module (davomat, punktuallik, vazifalar, moslashuv, oʻqish, intizom, oylik, sotuv; taʼtil as facts only), the total as
the mean of the axes WITH data (no data is never 0), the grades, a day off never late, sales «not connected» until a
file is imported, money only for hr.payroll.view, the caller's scope (another team is not there, 404 for one person),
401/403. Every person and number here is made up."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pytest
from django.db import connection
from django.test import Client

from hrapp.apps.accounts.backends import LOGIN_THROTTLE
from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.access import HrCaller
from hrapp.apps.hr.attendance.models import AttendanceRecord, AttendanceSession
from hrapp.apps.hr.core.models import Department, EmployeeProfile, JobTitle, Office, RoleScope, Scope
from hrapp.apps.hr.documents.models import ChecklistRun, ChecklistRunTask
from hrapp.apps.hr.onboarding.models import Lesson
from hrapp.apps.hr.payroll import sheet
from hrapp.apps.hr.payroll.models import PayrollAdjustment, PayrollPeriod, PayrollProfile, SalesFigure
from hrapp.apps.hr.reyting import registry, services
from hrapp.apps.hr.time_off.models import Holiday, LeaveRequest, LeaveType
from hrapp.apps.staff.models import Employee

GOOD = "plov-va-choy-har-kuni"
ALL = HrCaller(None, None, Scope.ALL, True)
NOV = date(2026, 11, 1)
TODAY = date(2026, 11, 20)
EVERYTHING = ["hr.pages", "hr.attendance.view", "hr.checklists.view", "hr.time_off.view", "hr.payroll.view"]
NO_MONEY = ["hr.pages", "hr.attendance.view", "hr.checklists.view", "hr.time_off.view"]


def every(_permission: str) -> bool:
    return True


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    LOGIN_THROTTLE.hits.clear()
    monkeypatch.setattr(sheet, "_today", lambda: TODAY)
    monkeypatch.setattr(services, "_today", lambda: TODAY)
    monkeypatch.setenv("HR_ONEC_MODE", "off")


def role(key, permissions, scope="ALL"):
    row = Role.objects.create(key=key, name=key)
    for p in permissions:
        RolePermission.objects.create(role=row, permission=p)
    RoleScope.objects.create(role=row, scope=scope)
    return row


def account(username, role_key):
    return WebUser.objects.create_user(username, GOOD, username.title(), f"{username}@example.uz", [role_key])


def person(first, office, dep, job, salary=0, manager=None):
    st = Employee.objects.create(full_name=f"{first} Sinov", position="", status="active")
    emp = EmployeeProfile.objects.create(employee=st, first_name=first, last_name="Sinov", hired_at=date(2025, 1, 1),
                                         office=office, department=dep, job_title=job, status="ACTIVE", manager=manager)
    if salary:
        PayrollProfile.objects.create(employee=emp, base_salary=salary * 100)
    return emp


def mark(emp, day, kind="ON_TIME"):
    AttendanceRecord.objects.create(employee=emp, work_date=date(2026, 11, day), kind=kind, status="APPROVED")


def at(day, hour=12):
    return datetime(2026, 11, day, hour, 0, tzinfo=timezone.utc)


WORKDAYS = [d for d in range(1, 20) if date(2026, 11, d).isoweekday() <= 5]     # Mon–Fri up to the 19th: 14 days


class Signed:
    def __init__(self, username):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
        r = self.client.post("/api/auth/login", data=json.dumps({"login": username, "password": GOOD}),
                             content_type="application/json")
        assert r.status_code == 200, r.content

    def get(self, path, **query):
        return self.client.get("/api/hr/" + path, query)


@pytest.fixture
def world(db):
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE web_role_permissions DROP CONSTRAINT IF EXISTS web_role_permissions_permission_check")
    chil, yun = Office.objects.create(name="Chilonzor"), Office.objects.create(name="Yunusobod")
    sav = Department.objects.create(key="savdo", name="Savdo")
    sot = JobTitle.objects.create(name="Sotuvchi")
    doniyor = person("Doniyor", chil, sav, sot)                                   # the team lead
    anvar = person("Anvar", chil, sav, sot, 8_400_000, manager=doniyor)
    barno = person("Barno", yun, sav, sot, 6_000_000)
    charos = person("Charos", yun, sav, sot)                                      # nothing kept about her at all
    for d in WORKDAYS:                                                            # Anvar: absent the 4th, late the 5th, 6th
        mark(anvar, d, "ABSENT" if d == 4 else "LATE" if d in (5, 6) else "ON_TIME")
    mark(anvar, 7, "LATE")                                                        # Saturday: a day off is never late
    for d in WORKDAYS:
        mark(barno, d)
    role("t_all", EVERYTHING)
    role("t_nomoney", NO_MONEY)
    role("t_lead", EVERYTHING, "TEAM")
    role("t_bare", ["hr.pages"])
    for name, key in (("hrbek", "t_all"), ("rahbar", "t_nomoney"), ("bekor", "t_bare")):
        account(name, key)
    doniyor.web_user = account("doniyor", "t_lead")
    doniyor.save()
    return {"anvar": anvar, "barno": barno, "charos": charos, "doniyor": doniyor, "chil": chil}


def card(body, emp):
    return next(p for p in body["people"] if p["id"] == emp.id)


# ------------------------------------------------------------------ the axes
def test_attendance_and_punctuality_a_day_off_is_never_late(world):
    a = card(services.rating(ALL, every, {"month": "2026-11"}), world["anvar"])["axes"]
    assert a["davomat"]["status"] == "ok" and a["davomat"]["score"] == 93                # came 13 of 14 working days
    facts = {f["key"]: f["value"] for f in a["davomat"]["facts"]}
    assert facts == {"workdays": 14, "came": 13, "absent": 1, "leave": 0}
    p = {f["key"]: f["value"] for f in a["punktuallik"]["facts"]}
    assert p["late"] == 2 and p["onTime"] == 11                                        # the Saturday is not counted
    assert a["punktuallik"]["score"] == 85                                             # 11 / 13 = 84.6 → 85
    assert "lateMin" not in p                                                          # LATE typed by hand: minutes unknown
    # a clock-in at 08:25 Tashkent on the 5th (start 08:00), one on the Saturday that is never counted
    AttendanceSession.objects.create(employee=world["anvar"], work_date=date(2026, 11, 5),
                                     clock_in_at=datetime(2026, 11, 5, 3, 25, tzinfo=timezone.utc), clock_out_at=at(5))
    AttendanceSession.objects.create(employee=world["anvar"], work_date=date(2026, 11, 7),
                                     clock_in_at=datetime(2026, 11, 7, 9, 0, tzinfo=timezone.utc), clock_out_at=at(7, 13))
    a = card(services.rating(ALL, every, {"month": "2026-11"}), world["anvar"])["axes"]
    assert "lateMin" not in {f["key"] for f in a["punktuallik"]["facts"]}             # one of two late days known: no sum
    AttendanceSession.objects.create(employee=world["anvar"], work_date=date(2026, 11, 6),
                                     clock_in_at=datetime(2026, 11, 6, 3, 10, tzinfo=timezone.utc), clock_out_at=at(6))
    a = card(services.rating(ALL, every, {"month": "2026-11"}), world["anvar"])["axes"]
    assert {f["key"]: f["value"] for f in a["punktuallik"]["facts"]}["lateMin"] == 35   # 25 + 10


def test_a_holiday_on_a_weekday_is_never_late_nor_absent(world):
    Holiday.objects.create(name="Bayram", date_from=date(2026, 11, 6), date_to=date(2026, 11, 6))   # a Friday
    a = card(services.rating(ALL, every, {"month": "2026-11"}), world["anvar"])["axes"]
    assert {f["key"]: f["value"] for f in a["davomat"]["facts"]}["workdays"] == 13
    p = {f["key"]: f["value"] for f in a["punktuallik"]["facts"]}
    assert p["late"] == 1 and p["onTime"] == 11 and a["punktuallik"]["score"] == 92    # 11 / 12


def test_a_mid_month_hire_is_not_marked_down_for_the_days_before(world):
    dilnoza = person("Dilnoza", world["chil"], world["anvar"].department, world["anvar"].job_title, 6_000_000)
    dilnoza.hired_at = date(2026, 11, 16)
    dilnoza.save()
    for d in (16, 17, 18, 19):
        mark(dilnoza, d)
    a = card(services.rating(ALL, every, {"month": "2026-11"}), dilnoza)["axes"]
    assert a["davomat"]["score"] == 100
    assert a["oylik"]["status"] == "ok" and a["oylik"]["score"] == 100                # kept all that was due
    assert "due" in {f["key"] for f in a["oylik"]["facts"]}


def test_a_task_due_today_counts_only_once_done(world):
    anvar = world["anvar"]
    run = ChecklistRun.objects.create(kind="onboarding", employee=anvar, key_date=date(2026, 10, 25))
    ChecklistRunTask.objects.create(run=run, order=0, name="Bugun", assignee=anvar, due_date=TODAY)
    ax = card(services.rating(ALL, every, {"month": "2026-11"}), anvar)["axes"]
    assert ax["vazifalar"]["status"] == "no_data"                                     # the day is not over
    ChecklistRunTask.objects.filter(run=run).update(completed=True, completed_at=TODAY)
    ax = card(services.rating(ALL, every, {"month": "2026-11"}), anvar)["axes"]
    assert ax["vazifalar"]["score"] == 100


def test_approved_leave_is_not_an_absence(world):
    kind = LeaveType.objects.create(name="Yillik", paid=True)
    AttendanceRecord.objects.filter(employee=world["barno"], work_date__in=[date(2026, 11, 2), date(2026, 11, 3)]).delete()
    LeaveRequest.objects.create(employee=world["barno"], leave_type=kind, date_from=date(2026, 11, 2),
                                date_to=date(2026, 11, 3), total_days=2, status="APPROVED")
    b = card(services.rating(ALL, every, {"month": "2026-11"}), world["barno"])["axes"]
    assert b["davomat"]["score"] == 100
    assert {f["key"]: f["value"] for f in b["davomat"]["facts"]}["leave"] == 2
    assert b["tatil"]["status"] == "info" and b["tatil"]["score"] is None
    assert {f["key"]: f["value"] for f in b["tatil"]["facts"]}["approved"] == 2


def test_no_data_is_not_zero_and_stays_out_of_the_total(world):
    body = services.rating(ALL, every, {"month": "2026-11"})
    c = card(body, world["charos"])
    assert c["axes"]["davomat"] == {"status": "no_data", "score": None, "facts": [],
                                    "note": {"uz": "Bu oy davomat belgilari yoʻq", "ru": "В этом месяце отметок нет"}}
    assert c["score"] is None and c["grade"] is None and c["counted"] == 0
    assert [p["score"] for p in body["people"][-2:]] == [None, None]                   # no score: last, whatever the sort
    assert {p["id"] for p in body["people"][-2:]} == {world["charos"].id, world["doniyor"].id}
    b = card(body, world["barno"])                                                      # davomat 100, punktuallik 100, oylik 100
    assert [k for k, v in b["axes"].items() if v["status"] == "ok"] == ["davomat", "punktuallik", "oylik"]
    assert b["score"] == 100 and b["grade"] == "alo" and b["counted"] == 3


def test_lessons_tasks_onboarding_and_fines(world):
    anvar = world["anvar"]
    for score in (80, 90):
        Lesson.objects.create(employee=anvar, title="Kassa", duration_minutes=60, status="done", score=score,
                              passed=True, finished_at=at(10))
    run = ChecklistRun.objects.create(kind="onboarding", employee=anvar, key_date=date(2026, 10, 25))
    for i, (due, done_on) in enumerate(((5, 4), (12, 15), (18, None))):               # on time, late, not done
        ChecklistRunTask.objects.create(run=run, order=i, name=f"Vazifa {i}", assignee=anvar, due_date=date(2026, 11, due),
                                        completed=done_on is not None, notified_at=at(9),     # the bot told him (03.12)
                                        completed_at=date(2026, 11, done_on) if done_on else None)
    ChecklistRunTask.objects.create(run=run, order=9, name="Keyin", assignee=anvar, due_date=date(2026, 11, 28))   # not due yet
    period = PayrollPeriod.objects.create(period_start=NOV, period_end=date(2026, 11, 30))
    PayrollAdjustment.objects.create(employee=anvar, period=period, kind="FINE", amount=5_000_000, source="MANUAL",
                                     occurred_on=date(2026, 11, 9))
    PayrollAdjustment.objects.create(employee=anvar, period=period, kind="FINE", amount=1_000_000, source="ATTENDANCE")
    a = card(services.rating(ALL, every, {"month": "2026-11"}), anvar)
    ax = a["axes"]
    assert ax["oqish"]["score"] == 85
    assert ax["vazifalar"]["score"] == 33                                               # 1 of 3 due ones on time
    assert {f["key"]: f["value"] for f in ax["vazifalar"]["facts"]} == {"due": 3, "onTime": 1, "late": 1, "open": 1}
    assert ax["moslashuv"]["score"] == 50                                               # 2 of its 4 tasks done
    assert ax["intizom"]["score"] == 80                                                 # one fine; lateness fine not counted
    assert {f["key"]: f["value"] for f in ax["intizom"]["facts"]} == {"fines": 1, "sum": 50_000}
    assert ax["oylik"]["score"] == 95                                                   # 8 000 000 kept of 8 400 000
    # Barno: the company writes fines, she has none → 100 (data), not «no data»
    assert card(services.rating(ALL, every, {"month": "2026-11"}), world["barno"])["axes"]["intizom"]["score"] == 100
    scored = [ax[k]["score"] for k in ("davomat", "punktuallik", "vazifalar", "moslashuv", "oqish", "intizom", "oylik")]
    assert a["score"] == round(sum(scored) / len(scored)) and a["counted"] == 7


def test_sales_not_connected_until_a_file_then_against_the_best(world):
    body = services.rating(ALL, every, {"month": "2026-11"})
    s = card(body, world["anvar"])["axes"]["sotuv"]
    assert s["status"] == "not_connected" and s["score"] is None
    assert s["facts"][0]["value"] == str(world["anvar"].id)                            # the code the import matches
    SalesFigure.objects.create(employee=world["anvar"], month=NOV, amount=4_000_000_000)
    SalesFigure.objects.create(employee=world["barno"], month=NOV, amount=5_000_000_000)
    body = services.rating(ALL, every, {"month": "2026-11"})
    assert card(body, world["anvar"])["axes"]["sotuv"]["score"] == 80
    assert card(body, world["barno"])["axes"]["sotuv"]["score"] == 100
    assert card(body, world["charos"])["axes"]["sotuv"]["status"] == "no_data"


def test_grades_and_the_registry():
    assert [registry.grade(s) for s in (100, 85, 84, 70, 69, 50, 49, 0, None)] == \
        ["alo", "alo", "yaxshi", "yaxshi", "orta", "orta", "past", "past", None]
    keys = [a.key for a in registry.axes_for(every)]
    assert keys == ["davomat", "punktuallik", "vazifalar", "moslashuv", "oqish", "intizom", "oylik", "sotuv", "tatil"]
    for a in registry.axes_for(every):                                                  # each formula: uz + ru, an example
        assert a.formula["uz"] and a.formula["ru"]
        assert not a.scored or ("→" in a.formula["uz"] and "→" in a.formula["ru"])
    with pytest.raises(ValueError):
        registry.register(registry.AXES[0])


# ------------------------------------------------------------------ rights and scope
def test_without_payroll_no_money_axis_and_no_money_in_the_answer(world):
    r = Signed("rahbar").get("reyting", month="2026-11")
    assert r.status_code == 200
    body = r.json()
    assert [a["key"] for a in body["axes"]] == ["davomat", "punktuallik", "vazifalar", "moslashuv", "oqish", "tatil"]
    for p in body["people"]:
        assert set(p["axes"]) == {"davomat", "punktuallik", "vazifalar", "moslashuv", "oqish", "tatil"}
        assert all(f["kind"] != "money" for ax in p["axes"].values() for f in ax["facts"])
    text = r.content.decode()
    for word in ("oylik", "intizom", "oklad", "qolga", "8400000", "8000000", "Oklad"):
        assert word not in text
    full = Signed("hrbek").get("reyting", month="2026-11").json()
    assert {"oylik", "intizom", "sotuv"} <= {a["key"] for a in full["axes"]}


def test_the_lead_sees_only_the_team_and_another_is_404(world):
    lead = Signed("doniyor")
    body = lead.get("reyting", month="2026-11").json()
    assert sorted(p["name"] for p in body["people"]) == ["Anvar Sinov", "Doniyor Sinov"]
    assert [o["name"] for o in body["options"]["offices"]] == ["Chilonzor"]            # another branch is not offered
    assert lead.get(f"reyting/{world['barno'].id}", month="2026-11").status_code == 404
    one = lead.get(f"reyting/{world['anvar'].id}", month="2026-11").json()
    assert one["person"]["axes"]["davomat"]["score"] == 93
    # sales: the best and the place are the team's, never someone outside it (Barno's 50 mln stays unseen)
    SalesFigure.objects.create(employee=world["anvar"], month=NOV, amount=4_000_000_000)
    SalesFigure.objects.create(employee=world["barno"], month=NOV, amount=5_000_000_000)
    for got in (card(lead.get("reyting", month="2026-11").json(), world["anvar"]),
                lead.get(f"reyting/{world['anvar'].id}", month="2026-11").json()["person"]):
        s = got["axes"]["sotuv"]
        assert s["score"] == 100 and {f["key"]: f["value"] for f in s["facts"]}["place"] == "1 / 1"


def test_self_scope_sees_only_oneself(world):
    role("t_self", EVERYTHING, "SELF")
    anvar = world["anvar"]
    anvar.web_user = account("anvarjon", "t_self")
    anvar.save()
    me = Signed("anvarjon")
    body = me.get("reyting", month="2026-11").json()
    assert [p["id"] for p in body["people"]] == [anvar.id] and body["countAll"] == 1
    assert me.get(f"reyting/{world['barno'].id}", month="2026-11").status_code == 404


def test_time_off_alone_scores_nobody(world):
    role("t_leave", ["hr.pages", "hr.time_off.view"])
    account("tatilchi", "t_leave")
    body = Signed("tatilchi").get("reyting", month="2026-11").json()
    assert [a["key"] for a in body["axes"]] == ["tatil"]
    assert all(p["score"] is None and p["grade"] is None for p in body["people"])
    assert body["noScore"] == len(body["people"]) and sum(body["grades"].values()) == 0


def test_filters_sort_and_bad_input(world):
    hr = Signed("hrbek")
    body = hr.get("reyting", month="2026-11", office=str(world["chil"].id)).json()
    assert sorted(p["name"] for p in body["people"]) == ["Anvar Sinov", "Doniyor Sinov"] and body["countAll"] == 4
    assert [p["name"] for p in hr.get("reyting", month="2026-11", q="barno").json()["people"]] == ["Barno Sinov"]
    names = [p["name"] for p in hr.get("reyting", month="2026-11", sort="name").json()["people"]]
    assert names == sorted(names)
    assert hr.get("reyting", month="2026-13").status_code == 400
    assert hr.get("reyting", sort="drop").status_code == 400
    assert hr.get("reyting", office="x").status_code == 400
    assert hr.get("reyting/999999").status_code == 404
    assert hr.get("reyting").json()["month"] == "2026-11"                               # the company's month by default


def test_401_and_403(world):
    anon = Client(HTTP_HOST="127.0.0.1")
    assert anon.get("/api/hr/reyting").status_code == 401
    assert anon.get(f"/api/hr/reyting/{world['anvar'].id}").status_code == 401
    bare = Signed("bekor")                                                              # hr.pages, no module's view
    assert bare.get("reyting").status_code == 403
    assert bare.get(f"reyting/{world['anvar'].id}").status_code == 403


def test_queries_do_not_grow_with_people(world):
    from django.db import connection as conn
    from django.test.utils import CaptureQueriesContext

    def count():
        with CaptureQueriesContext(conn) as q:
            services.rating(ALL, every, {"month": "2026-11"})
        return len(q)

    small = count()
    for i in range(20):                                                   # 20 more people, each late 3 days with clock-ins
        e = person(f"Q{i}", world["chil"], world["anvar"].department, world["anvar"].job_title, 5_000_000)
        for d in WORKDAYS:
            mark(e, d, "LATE" if d in (10, 11, 12) else "ON_TIME")
        for d in (10, 11, 12):
            AttendanceSession.objects.create(employee=e, work_date=date(2026, 11, d),
                                             clock_in_at=datetime(2026, 11, d, 3, 20, tzinfo=timezone.utc), clock_out_at=at(d))
    big = count()
    assert big - small <= 2, (small, big)                               # batched: the same queries for 4 people or 24
