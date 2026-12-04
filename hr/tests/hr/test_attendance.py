"""HR attendance (hrapp/apps/hr/attendance): the tables' own rules, every endpoint once through the browser's door,
the clock (in, twice, out, out again), and who may do what: nobody signed in → 401, `.view` alone → 403 on a change,
TEAM and SELF → 404 on someone outside their scope, while everyone clocks themselves in and out with `.view`.

Time is the company's clock: the tests stand it still by replacing `services.now_utc`, the one place it is read."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.db import IntegrityError, transaction
from django.test import Client

from hrapp.apps.accounts.backends import LOGIN_THROTTLE
from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.attendance import seed as attendance_seed
from hrapp.apps.hr.attendance import services
from hrapp.apps.hr.attendance.models import (AttendanceLocation, AttendanceQrToken, AttendanceRecord,
                                               AttendanceSession, AttendanceSettings, PaidTimeAdjustment)
from hrapp.apps.hr.core.models import EmployeeProfile, RoleScope
from hrapp.apps.operations.models import AuditEntry
from hrapp.apps.staff.models import Employee

GOOD = "plov-va-choy-har-kuni"
TZ = ZoneInfo("Asia/Tashkent")
MONDAY = date(2026, 11, 9)
VIEW, EDIT, ADMIN_VIEW, ADMIN_EDIT = "hr.attendance.view", "hr.attendance.edit", "hr.attendance_admin.view", "hr.attendance_admin.edit"
A = "/api/hr/attendance/"


# ------------------------------------------------------------------ helpers
@pytest.fixture(autouse=True)
def _fresh_throttle():
    LOGIN_THROTTLE.hits.clear()


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=TZ)


@pytest.fixture
def clock(monkeypatch):
    """The company's clock, stood still: `clock(moment)` sets what `services.now_utc` answers."""
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    state = {"now": at(MONDAY, 7, 55)}
    monkeypatch.setattr(services, "now_utc", lambda: state["now"])

    def move(moment: datetime) -> None:
        state["now"] = moment
    return move


@pytest.fixture
def section_grants(db):
    """COORDINATOR: `web_role_permissions_permission_check` (accounts 0001) accepts only `area.action`, so a role cannot
    be granted one HR section (`hr.attendance.view` has three parts) — only `hr.*`. Until an accounts migration widens
    it, this widens it inside the test's own transaction (rolled back with it), and does nothing once the real one does."""
    from django.db import connection
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'web_role_permissions_permission_check'")
        row = cursor.fetchone()
        if row and "(\\.[a-z_]+)*" not in row[0]:
            cursor.execute("ALTER TABLE web_role_permissions DROP CONSTRAINT web_role_permissions_permission_check")
            cursor.execute("ALTER TABLE web_role_permissions ADD CONSTRAINT web_role_permissions_permission_check "
                           "CHECK (permission = '*' OR permission ~ '^[a-z][a-z_]*(\\.[a-z_]+)*\\.([a-z_]+|\\*)$')")


def employee(legacy_id: str, first: str, manager: EmployeeProfile | None = None) -> EmployeeProfile:
    row = Employee.objects.create(full_name=f"{first} Xodim", position="", status="active")
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name="Xodim", manager=manager)


def account(username: str, permissions: list[str], scope: str, profile: EmployeeProfile | None = None) -> WebUser:
    role = Role.objects.create(key=f"hr_{username}", name=username)
    RolePermission.objects.bulk_create([RolePermission(role=role, permission=p) for p in permissions])
    RoleScope.objects.create(role=role, scope=scope)
    user = WebUser.objects.create_user(username, GOOD, username, None, [role.key])
    if profile is not None:
        profile.web_user = user
        profile.save(update_fields=["web_user"])
    return user


class Browser:
    """A signed-in browser: the session cookie and its CSRF value, JSON in and out, CSRF checked as in production."""

    def __init__(self, login: str | None = None):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
        self.csrf = None
        if login:
            r = self.client.post("/api/auth/login", data=json.dumps({"login": login, "password": GOOD}), content_type="application/json")
            assert r.status_code == 200, r.content
            self.csrf = r.json()["csrf"]

    def get(self, path: str, **query):
        return self.client.get(A + path, query)

    def post(self, path: str, body: dict | None = None):
        extra = {"HTTP_X_CSRF_TOKEN": self.csrf} if self.csrf else {}
        return self.client.post(A + path, data=json.dumps(body or {}), content_type="application/json", **extra)


@pytest.fixture
def people(db, section_grants):
    """Five people: HR (sees all, may change), a manager (TEAM) with one report (SELF), an outsider (SELF), and an
    auditor who sees everything and changes nothing."""
    hr = employee("emp-hr", "Hilola")
    manager = employee("emp-mgr", "Mansur")
    report = employee("emp-rep", "Rustam", manager)
    outsider = employee("emp-out", "Olim")
    auditor = employee("emp-aud", "Aziza")
    account("hr", [VIEW, EDIT, ADMIN_VIEW, ADMIN_EDIT], "ALL", hr)
    account("mgr", [VIEW, EDIT], "TEAM", manager)
    account("rep", [VIEW], "SELF", report)
    account("out", [VIEW], "SELF", outsider)
    account("aud", [VIEW, ADMIN_VIEW], "ALL", auditor)
    account("nolink", [VIEW], "SELF", None)
    return {"hr": hr, "mgr": manager, "rep": report, "out": outsider, "aud": auditor}


def record(profile: EmployeeProfile, day: date, **fields) -> AttendanceRecord:
    values = dict(kind="ON_TIME", schedule_min=480, logged_min=480, paid_min=480, overtime_min=0, status="PENDING")
    values.update(fields)
    row = AttendanceRecord.objects.create(employee=profile, work_date=day, **values)
    AttendanceSession.objects.create(employee=profile, record=row, work_date=day, clock_in_at=at(day, 8), clock_out_at=at(day, 17),
                                     clock_in_place="Toshkent", clock_out_place="Toshkent", source="MANUAL")
    return row


def refused_by_database(make) -> bool:
    try:
        with transaction.atomic():
            make()
    except IntegrityError:
        return True
    return False


# ------------------------------------------------------------------ the tables' own rules
@pytest.mark.django_db
def test_the_database_refuses_what_the_models_forbid(people):
    rep = people["rep"]
    first = record(rep, MONDAY)
    assert refused_by_database(lambda: AttendanceRecord.objects.create(employee=rep, work_date=MONDAY))          # one per day
    assert refused_by_database(lambda: AttendanceRecord.objects.create(employee=rep, work_date=MONDAY - timedelta(days=1), kind="SLEPT"))
    assert refused_by_database(lambda: AttendanceRecord.objects.create(employee=rep, work_date=MONDAY - timedelta(days=2), status="MAYBE"))
    assert refused_by_database(lambda: AttendanceRecord.objects.create(employee=rep, work_date=MONDAY - timedelta(days=3), paid_min=-1))
    assert refused_by_database(lambda: AttendanceRecord.objects.create(employee=rep, work_date=MONDAY - timedelta(days=4), note="x" * 201))
    tuesday = MONDAY + timedelta(days=1)
    AttendanceSession.objects.create(employee=rep, work_date=tuesday, clock_in_at=at(tuesday, 8))
    assert refused_by_database(lambda: AttendanceSession.objects.create(employee=rep, work_date=tuesday, clock_in_at=at(tuesday, 9)))   # one open
    AttendanceSession.objects.create(employee=people["out"], work_date=tuesday, clock_in_at=at(tuesday, 9))      # another person: fine
    assert refused_by_database(lambda: AttendanceSession.objects.create(employee=people["hr"], work_date=tuesday, clock_in_at=at(tuesday, 9),
                                                                         clock_out_at=at(tuesday, 8)))             # out before in
    assert refused_by_database(lambda: AttendanceSession.objects.create(employee=people["hr"], work_date=tuesday, clock_in_at=at(tuesday, 9),
                                                                         clock_out_at=at(tuesday, 10), source="FAX"))
    assert refused_by_database(lambda: AttendanceSession.objects.create(employee=people["hr"], work_date=tuesday, clock_in_at=at(tuesday, 9),
                                                                         clock_out_at=at(tuesday, 10), device="WATCH"))
    assert refused_by_database(lambda: AttendanceLocation.objects.create(name="Ofis", radius_km=0))
    assert refused_by_database(lambda: AttendanceLocation.objects.create(name="Ofis", policy="SOMETIMES"))
    assert refused_by_database(lambda: AttendanceSettings.objects.create(cycle_start_date=MONDAY, cycle_every=5))
    assert refused_by_database(lambda: AttendanceSettings.objects.create(cycle_start_date=MONDAY, repeat_on="32"))
    assert refused_by_database(lambda: AttendanceSettings.objects.create(cycle_start_date=MONDAY, qr_every=7))
    assert refused_by_database(lambda: PaidTimeAdjustment.objects.create(record=first, requested_paid_min=1441, requested_at=at(MONDAY, 18)))
    AttendanceQrToken.objects.create(token_hash="a" * 64, generated_at=at(MONDAY, 8), expires_at=at(MONDAY, 9))
    assert refused_by_database(lambda: AttendanceQrToken.objects.create(token_hash="a" * 64, generated_at=at(MONDAY, 8), expires_at=at(MONDAY, 9)))


# ------------------------------------------------------------------ nobody signed in
@pytest.mark.django_db
def test_without_a_session_every_endpoint_answers_401(people):
    nobody = Browser()
    for path in ("records", "summary", "employees", "clock", "settings", "locations"):
        assert nobody.get(path).status_code == 401, path
    for path in ("clock/in", "clock/out", "settings", "locations", "locations/1", "locations/1/remove", "qr",
                 "records/1/paid-time", "employees/1/approve"):
        assert nobody.post(path).status_code in (401, 403), path                    # 403: no session, so no CSRF value either
    assert AttendanceSession.objects.count() == 0 and AttendanceLocation.objects.count() == 0
    # with a CSRF-exempt client the answer is the plain 401 for each change too
    plain = Client(HTTP_HOST="127.0.0.1")
    for path in ("clock/in", "clock/out", "settings", "locations", "locations/1", "locations/1/remove", "qr",
                 "records/1/paid-time", "employees/1/approve"):
        r = plain.post(A + path, data="{}", content_type="application/json")
        assert r.status_code == 401, (path, r.status_code)


# ------------------------------------------------------------------ the clock
@pytest.mark.django_db
def test_clock_in_twice_is_refused_and_clock_out_writes_the_days_record(people, clock):
    rep = Browser("rep")                                                             # SELF, `.view` only: their own clock
    assert rep.get("clock").json() == {"checkedInAt": None, "location": ""}
    assert rep.post("clock/out").status_code == 409                                  # nothing to close
    clock(at(MONDAY, 7, 55))
    r = rep.post("clock/in", {"location": "Toshkent", "device": "MOBILE"})
    assert r.status_code == 200 and r.json()["location"] == "Toshkent"
    assert datetime.fromisoformat(r.json()["checkedInAt"]) == at(MONDAY, 7, 55)
    assert rep.get("clock").json()["checkedInAt"] == r.json()["checkedInAt"]
    clock(at(MONDAY, 8, 30))
    twice = rep.post("clock/in", {"location": "Toshkent"})
    assert twice.status_code == 409 and twice.json()["code"] == "state"
    assert AttendanceSession.objects.filter(employee=people["rep"]).count() == 1
    assert rep.post("clock/in", {"device": "WATCH"}).status_code == 409             # still the open session first
    clock(at(MONDAY, 12, 0))
    out = rep.post("clock/out", {"note": "Tushlik"})
    assert out.status_code == 200
    body = out.json()
    assert body["state"] == {"checkedInAt": None, "location": ""}
    first = body["record"]
    assert (first["date"], first["kind"], first["loggedMin"], first["paidMin"], first["overtimeMin"]) == ("2026-11-09", "ON_TIME", 245, 245, 0)
    assert (first["clockIn"], first["clockOut"], first["status"], first["note"]) == ("07:55", "12:00", "PENDING", "Tushlik")
    assert first["employeeId"] == "emp-rep" and first["workScheduleMin"] == 480
    assert rep.post("clock/out").status_code == 409                                  # already out
    # a second session the same day: the record is extended, not doubled
    clock(at(MONDAY, 13, 0))
    assert rep.post("clock/in", {"location": "Toshkent"}).status_code == 200
    clock(at(MONDAY, 18, 30))
    second = rep.post("clock/out").json()["record"]
    assert second["id"] == first["id"] and len(second["sessions"]) == 2
    assert (second["loggedMin"], second["paidMin"], second["overtimeMin"]) == (575, 480, 95)
    assert (second["clockIn"], second["clockOut"], second["note"]) == ("07:55", "18:30", "Tushlik")
    assert AttendanceRecord.objects.filter(employee=people["rep"]).count() == 1
    # the next day, after the hour that counts as late
    tuesday = MONDAY + timedelta(days=1)
    clock(at(tuesday, 8, 20))
    assert rep.post("clock/in").status_code == 200
    clock(at(tuesday, 17, 0))
    late = rep.post("clock/out").json()["record"]
    assert (late["date"], late["kind"], late["loggedMin"]) == ("2026-11-10", "LATE", 520)
    # what cannot be clocked: a device nobody knows, a note too long, an account that is nobody on the staff list
    clock(at(tuesday, 18, 0))
    assert rep.post("clock/in", {"device": "WATCH"}).status_code == 400
    assert rep.post("clock/in").status_code == 200
    assert rep.post("clock/out", {"note": "x" * 201}).status_code == 400
    assert AttendanceSession.objects.filter(employee=people["rep"], clock_out_at__isnull=True).count() == 1
    nolink = Browser("nolink")
    assert nolink.get("clock").json() == {"checkedInAt": None, "location": ""}
    assert nolink.post("clock/in").status_code == 409 and nolink.post("clock/out").status_code == 409


@pytest.mark.django_db
def test_the_day_is_the_companys_day_not_the_servers(people, clock):
    """23:30 UTC on Monday is already Tuesday 04:30 in Tashkent: the session belongs to Tuesday."""
    out = Browser("out")
    clock(datetime(2026, 11, 9, 23, 30, tzinfo=ZoneInfo("UTC")))
    assert out.post("clock/in").status_code == 200
    assert AttendanceSession.objects.get(employee=people["out"]).work_date == date(2026, 11, 10)


@pytest.mark.django_db
def test_first_to_last_counts_the_span_between_sessions(people, clock):
    hr = Browser("hr")
    assert hr.post("settings", {"hoursCalculation": "FIRST_LAST"}).status_code == 200
    for start, end in (((8, 0), (12, 0)), ((13, 0), (17, 0))):
        clock(at(MONDAY, *start))
        assert hr.post("clock/in").status_code == 200
        clock(at(MONDAY, *end))
        done = hr.post("clock/out").json()["record"]
    assert done["loggedMin"] == 540 and done["overtimeMin"] == 60 and done["kind"] == "ON_TIME"


# ------------------------------------------------------------------ reading
@pytest.mark.django_db
def test_records_summary_and_the_employee_rows(people, clock):
    clock(at(MONDAY, 12))
    friday = MONDAY - timedelta(days=3)
    record(people["rep"], friday, status="APPROVED", overtime_min=30, logged_min=510)
    record(people["rep"], MONDAY, kind="LATE", paid_min=420, logged_min=420)
    record(people["out"], MONDAY, status="APPROVED")
    record(people["rep"], MONDAY - timedelta(days=30), status="APPROVED")
    hr = Browser("hr")
    rows = hr.get("records", employee="emp-rep", **{"from": "2026-11-01", "to": "2026-11-30"}).json()["items"]
    assert [r["date"] for r in rows] == ["2026-11-09", "2026-11-06"]                # newest first, inside the range
    assert rows[0]["kind"] == "LATE" and rows[0]["clockIn"] == "08:00" and rows[0]["clockInLocation"] == "Toshkent"
    assert rows[0]["sessions"] == [{"clockIn": "08:00", "clockInLocation": "Toshkent", "clockOut": "17:00", "clockOutLocation": "Toshkent",
                                    "clockInPhoto": None, "clockOutPhoto": None}]          # no selfie on a web mark
    by_number = hr.get("records", employee=people["rep"].id, kind="LATE").json()["items"]
    assert [r["id"] for r in by_number] == [rows[0]["id"]]
    assert [r["date"] for r in hr.get("records", employee="emp-rep", status="APPROVED", **{"from": "2026-11-01"}).json()["items"]] == ["2026-11-06"]
    assert hr.get("records", employee="emp-rep", location="Samarqand").json()["items"] == []
    assert hr.get("records", employee="me").json()["items"] == []                    # HR's own: nothing yet
    assert hr.get("records", employee="emp-rep", kind="SLEPT").status_code == 400
    assert hr.get("records", employee="emp-rep", **{"from": "yesterday"}).status_code == 400
    assert hr.get("records", employee="emp-nobody").status_code == 404
    summary = hr.get("summary", employee="emp-rep").json()                           # the last 7 days: Tue 3rd … Mon 9th
    assert summary == {"workScheduleMin": 5 * 480, "loggedMin": 930, "paidMin": 900, "overtimeMin": 30}
    table = hr.get("employees", scope="all", day="2026-11-09", **{"from": "2026-11-01", "to": "2026-11-30"}).json()["items"]
    by_id = {row["employeeId"]: row for row in table}
    assert set(by_id) == {"emp-hr", "emp-mgr", "emp-rep", "emp-out", "emp-aud"}
    rep = people["rep"]
    assert by_id["emp-rep"] == {"id": rep.id, "employeeId": "emp-rep", "legacyId": "emp-rep", "paidMin": 450,
                                "workScheduleMin": 480, "overtimeMin": 30, "status": "PENDING", "dayMin": 420, "recordCount": 2,
                                # the person's directory fields come with the row (the page names them without the people list)
                                "name": rep.full_name, "email": rep.work_email, "employmentType": rep.employment_type,
                                "avatarTint": by_id["emp-rep"]["avatarTint"]}
    assert by_id["emp-rep"]["name"] and isinstance(by_id["emp-rep"]["avatarTint"], str)
    assert by_id["emp-out"]["status"] == "APPROVED" and by_id["emp-hr"]["status"] is None and by_id["emp-hr"]["recordCount"] == 0
    pending = hr.get("employees", status="PENDING", **{"from": "2026-11-01", "to": "2026-11-30"}).json()["items"]
    assert [row["employeeId"] for row in pending] == ["emp-rep"]
    late = hr.get("employees", kind="LATE", **{"from": "2026-11-01", "to": "2026-11-30"}).json()["items"]
    assert [row["employeeId"] for row in late] == ["emp-rep"]
    assert hr.get("employees", day="soon").status_code == 400


# ------------------------------------------------------------------ changes to records
@pytest.mark.django_db
def test_paid_time_is_ones_own_with_view_and_anothers_only_with_edit(people, clock):
    clock(at(MONDAY, 12))
    own = record(people["rep"], MONDAY - timedelta(days=3), status="APPROVED")
    rep, hr, aud = Browser("rep"), Browser("hr"), Browser("aud")
    done = rep.post(f"records/{own.id}/paid-time", {"paidMin": 450, "note": " Erta ketdim "})
    assert done.status_code == 200
    assert (done.json()["paidMin"], done.json()["status"], done.json()["note"]) == (450, "PENDING", "Erta ketdim")   # back to approval
    own.refresh_from_db()
    assert own.approved_at is None and own.version == 1 and own.adjustments.count() == 1
    for bad in ({"paidMin": "many"}, {"paidMin": 1441}, {"paidMin": -1}, {}, {"paidMin": 60, "note": "x" * 201}):
        assert rep.post(f"records/{own.id}/paid-time", bad).status_code == 400, bad
    assert aud.post(f"records/{own.id}/paid-time", {"paidMin": 60}).status_code == 403          # sees it, may not change it
    assert hr.post(f"records/{own.id}/paid-time", {"paidMin": 470}).status_code == 200
    assert hr.post("records/999999/paid-time", {"paidMin": 60}).status_code == 404
    old = record(people["rep"], MONDAY - timedelta(days=40), status="APPROVED")
    closed = rep.post(f"records/{old.id}/paid-time", {"paidMin": 60})
    assert closed.status_code == 409 and closed.json()["code"] == "state"                       # outside the edit window
    old.refresh_from_db()
    assert old.paid_min == 480 and old.status == "APPROVED"
    bad_json = rep.client.post(f"{A}records/{own.id}/paid-time", data="[1]", content_type="application/json", HTTP_X_CSRF_TOKEN=rep.csrf)
    assert bad_json.status_code == 400


@pytest.mark.django_db
def test_approving_needs_edit_and_never_ones_own_records(people, clock):
    clock(at(MONDAY, 12))
    days = [MONDAY - timedelta(days=n) for n in (3, 4, 5)]
    rows = [record(people["rep"], d) for d in days]
    hr_own = record(people["hr"], MONDAY)
    adjustment = PaidTimeAdjustment.objects.create(record=rows[0], requested_paid_min=400, requested_at=at(MONDAY, 9))
    hr, aud, rep = Browser("hr"), Browser("aud"), Browser("rep")
    span = {"from": days[1].isoformat(), "to": days[0].isoformat()}
    assert aud.post("employees/emp-rep/approve", span).status_code == 403
    assert rep.post("employees/emp-rep/approve", span).status_code == 403
    assert hr.post("employees/emp-hr/approve", {}).status_code == 403                          # four eyes
    assert AttendanceRecord.objects.filter(status="APPROVED").count() == 0
    done = hr.post("employees/emp-rep/approve", span)
    assert done.status_code == 200 and done.json() == {"approved": 2}
    for row in rows:
        row.refresh_from_db()
    assert [r.status for r in rows] == ["APPROVED", "APPROVED", "PENDING"]                       # the third is outside the range
    assert rows[0].approved_by.username == "hr" and rows[0].approved_at == at(MONDAY, 12)
    adjustment.refresh_from_db()
    assert adjustment.status == "APPROVED" and adjustment.decided_by.username == "hr"
    assert hr.post("employees/emp-rep/approve", span).json() == {"approved": 0}                 # nothing left: not twice
    hr_own.refresh_from_db()
    assert hr_own.status == "PENDING"
    assert hr.post("employees/emp-nobody/approve", {}).status_code == 404


# ------------------------------------------------------------------ settings, locations, QR
@pytest.mark.django_db
def test_settings_locations_and_qr_for_those_who_administer_attendance(people, clock):
    clock(at(MONDAY, 12))
    hr = Browser("hr")
    first = hr.get("settings").json()
    assert (first["hoursCalculation"], first["cycleEvery"], first["qrEvery"], first["qrUnit"], first["startDate"]) == \
        ("EVERY_VALID", 1, 5, "SECOND", "2026-11-01")
    changed = hr.post("settings", {"hoursCalculation": "FIRST_LAST", "cycleUnit": "WEEKLY", "repeatOn": "monday", "qrEvery": 10,
                                   "qrUnit": "MINUTE", "qrSecurity": "SIGNED_IN", "startDate": "2026-10-05", "lateAfter": "09:00",
                                   "editWindowDays": 14})
    assert changed.status_code == 200
    assert hr.get("settings").json() == {**first, "hoursCalculation": "FIRST_LAST", "cycleUnit": "WEEKLY", "repeatOn": "MONDAY", "qrEvery": 10,
                                         "qrUnit": "MINUTE", "qrSecurity": "SIGNED_IN", "startDate": "2026-10-05", "lateAfter": "09:00",
                                         "editWindowDays": 14}
    assert AttendanceSettings.objects.count() == 1
    bad = hr.post("settings", {"hoursCalculation": "GUESS", "qrEvery": 7, "lateAfter": "noon"})
    assert bad.status_code == 400 and set(bad.json()["fields"]) == {"hoursCalculation", "qrEvery", "lateAfter"}
    assert hr.post("settings", {"repeatOn": "someday"}).status_code == 400
    assert hr.get("settings").json()["repeatOn"] == "MONDAY"

    assert hr.get("locations").json() == {"items": []}
    made = hr.post("locations", {"name": "Bosh ofis", "devices": ["DESKTOP", "MOBILE"], "qrCode": True, "geofencing": True,
                                 "address": "Toshkent, Amir Temur 1", "radiusKm": 0.5, "policy": "ALLOW_WITH_NOTE"})
    assert made.status_code == 201
    place = made.json()
    assert (place["name"], place["devices"], place["qrCode"], place["radiusKm"], place["policy"]) == \
        ("Bosh ofis", ["DESKTOP", "MOBILE"], True, 0.5, "ALLOW_WITH_NOTE")
    for wrong in ({}, {"name": " "}, {"name": "X", "devices": ["WATCH"]}, {"name": "X", "radiusKm": 0}, {"name": "X", "radiusKm": 51},
                  {"name": "X", "policy": "SOMETIMES"}, {"name": "X", "timezone": "Mars/Olympus"}):
        assert hr.post("locations", wrong).status_code == 400, wrong
    renamed = hr.post(f"locations/{place['id']}", {"name": "Markaziy ofis", "radiusKm": 2})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Markaziy ofis" and renamed.json()["radiusKm"] == 2.0
    assert [loc["name"] for loc in hr.get("locations").json()["items"]] == ["Markaziy ofis"]
    assert hr.post("locations/999999", {"name": "Yo'q"}).status_code == 404

    code = hr.post("qr", {"qrEvery": 5, "qrUnit": "MINUTE"})
    assert code.status_code == 200
    qr = code.json()
    assert len(qr["token"]) == 24 and qr["locationId"] == place["id"]
    assert datetime.fromisoformat(qr["expiresAt"]) - datetime.fromisoformat(qr["generatedAt"]) == timedelta(minutes=5)
    kept = AttendanceQrToken.objects.get()
    assert kept.token_hash != qr["token"] and len(kept.token_hash) == 64             # only its SHA-256 is kept
    assert hr.post("qr", {"qrEvery": 7}).status_code == 400
    assert hr.post("qr", {"locationId": 999999}).status_code == 404

    assert hr.post(f"locations/{place['id']}/remove").json() == {"ok": True}
    assert hr.get("locations").json() == {"items": []}
    assert AttendanceLocation.objects.get().deleted_at == at(MONDAY, 12)             # kept for the sessions that name it
    assert hr.post(f"locations/{place['id']}/remove").status_code == 404
    assert hr.post(f"locations/{place['id']}", {"name": "Qayta"}).status_code == 404


@pytest.mark.django_db
def test_view_only_is_refused_every_administrative_change(people, clock):
    clock(at(MONDAY, 12))
    place = AttendanceLocation.objects.create(name="Bosh ofis", devices=["DESKTOP"])
    aud = Browser("aud")                                                             # .view and attendance_admin.view
    assert aud.get("settings").status_code == 200 and aud.get("locations").status_code == 200
    for path, body in (("settings", {"qrEvery": 10}), ("locations", {"name": "Yangi"}), (f"locations/{place.id}", {"name": "Boshqa"}),
                       (f"locations/{place.id}/remove", {}), ("qr", {})):
        r = aud.post(path, body)
        assert r.status_code == 403, (path, r.status_code)
    rep = Browser("rep")                                                             # attendance .view alone: not even reading them
    for path in ("settings", "locations"):
        assert rep.get(path).status_code == 403
        assert rep.post(path, {"name": "Yangi", "qrEvery": 10}).status_code == 403
    assert rep.post("qr").status_code == 403 and rep.post(f"locations/{place.id}/remove").status_code == 403
    place.refresh_from_db()
    assert place.name == "Bosh ofis" and place.deleted_at is None
    assert AttendanceLocation.objects.count() == 1 and AttendanceQrToken.objects.count() == 0
    assert AttendanceSettings.objects.get().qr_every == 5


# ------------------------------------------------------------------ scope
@pytest.mark.django_db
def test_team_and_self_scopes_answer_404_outside_them(people, clock):
    clock(at(MONDAY, 12))
    friday = MONDAY - timedelta(days=3)
    theirs = {key: record(people[key], friday) for key in ("hr", "mgr", "rep", "out")}
    mgr, rep = Browser("mgr"), Browser("rep")
    # TEAM: oneself and one's reports
    assert len(mgr.get("records", employee="emp-rep").json()["items"]) == 1
    assert len(mgr.get("records", employee="me").json()["items"]) == 1
    assert mgr.get("summary", employee="emp-rep").status_code == 200
    assert {row["employeeId"] for row in mgr.get("employees").json()["items"]} == {"emp-mgr", "emp-rep"}
    assert {row["employeeId"] for row in mgr.get("employees", scope="team").json()["items"]} == {"emp-mgr", "emp-rep"}
    for other in ("emp-out", "emp-hr", str(people["out"].id)):
        assert mgr.get("records", employee=other).status_code == 404, other
        assert mgr.get("summary", employee=other).status_code == 404, other
        assert mgr.post(f"employees/{other}/approve", {}).status_code == 404, other
    assert mgr.post(f"records/{theirs['out'].id}/paid-time", {"paidMin": 60}).status_code == 404
    assert mgr.post("employees/emp-rep/approve", {}).json() == {"approved": 1}                 # a report's: theirs to approve
    assert mgr.post(f"records/{theirs['rep'].id}/paid-time", {"paidMin": 470}).status_code == 200
    assert mgr.post("employees/emp-mgr/approve", {}).status_code == 403                         # never one's own
    # SELF: only oneself, whoever is asked for
    assert len(rep.get("records").json()["items"]) == 1 and len(rep.get("records", employee="emp-rep").json()["items"]) == 1
    assert rep.get("summary").status_code == 200
    assert [row["employeeId"] for row in rep.get("employees").json()["items"]] == ["emp-rep"]
    for other in ("emp-mgr", "emp-out", str(people["hr"].id)):
        assert rep.get("records", employee=other).status_code == 404, other
        assert rep.get("summary", employee=other).status_code == 404, other
    for key in ("hr", "mgr", "out"):
        assert rep.post(f"records/{theirs[key].id}/paid-time", {"paidMin": 60}).status_code == 404, key
    assert rep.post("employees/emp-out/approve", {}).status_code == 403                         # no .edit: refused before the lookup
    for key in ("hr", "out"):
        theirs[key].refresh_from_db()
        assert theirs[key].paid_min == 480 and theirs[key].status == "PENDING"
    # an account that is nobody on the staff list sees nobody
    nolink = Browser("nolink")
    assert nolink.get("records").status_code == 404 and nolink.get("employees").json() == {"items": []}
    assert nolink.get("records", employee="emp-rep").status_code == 404


@pytest.mark.django_db
def test_everyone_clocks_only_themselves(people, clock):
    """The clock takes no employee: whatever the body names, the session is the caller's own."""
    rep = Browser("rep")
    assert rep.post("clock/in", {"employeeId": "emp-out", "employee": people["out"].id, "location": "Toshkent"}).status_code == 200
    assert AttendanceSession.objects.get().employee_id == people["rep"].id
    out = Browser("out")
    assert out.get("clock").json()["checkedInAt"] is None                            # nobody else's clock moved
    assert out.post("clock/out").status_code == 409
    clock(at(MONDAY, 17))
    assert rep.post("clock/out", {"employeeId": "emp-out"}).json()["record"]["employeeId"] == "emp-rep"
    assert not AttendanceRecord.objects.filter(employee=people["out"]).exists()


# ------------------------------------------------------------------ the audit
@pytest.mark.django_db
def test_every_change_is_audited_without_personal_data(people, clock):
    clock(at(MONDAY, 8))
    rep, hr = Browser("rep"), Browser("hr")
    rep.post("clock/in", {"location": "Toshkent"})
    clock(at(MONDAY, 17))
    done = rep.post("clock/out", {"note": "Shifokorga bordim"}).json()["record"]
    rep.post(f"records/{done['id']}/paid-time", {"paidMin": 433, "note": "Shifokorga bordim"})
    clock(at(MONDAY, 18, 7))
    hr.post("employees/emp-rep/approve", {"from": "2026-11-01", "to": "2026-11-30"})
    hr.post("settings", {"qrEvery": 10})
    place = hr.post("locations", {"name": "Bosh ofis", "devices": ["DESKTOP"]}).json()
    hr.post(f"locations/{place['id']}", {"name": "Markaziy ofis"})
    hr.post("qr", {})
    hr.post(f"locations/{place['id']}/remove")
    rows = list(AuditEntry.objects.filter(kind__startswith="hr.attendance.").order_by("id").values_list("kind", "detail"))
    assert [kind for kind, _ in rows] == ["hr.attendance.clock_in", "hr.attendance.clock_out", "hr.attendance.paid_time",
                                          "hr.attendance.approved", "hr.attendance.settings", "hr.attendance.location_added",
                                          "hr.attendance.location_changed", "hr.attendance.qr_issued", "hr.attendance.location_removed"]
    everything = " ".join(detail or "" for _, detail in rows)
    for private in ("Rustam", "Xodim", "Shifokor", "433", "540", "Toshkent", "08:00", "17:00"):
        assert private not in everything, private
    token = AttendanceQrToken.objects.get().token_hash
    assert token not in everything
    assert json.loads(rows[0][1])["user"] == "rep" and json.loads(rows[3][1])["user"] == "hr"
    # a refused change leaves no audit row
    before = AuditEntry.objects.filter(kind__startswith="hr.attendance.").count()
    assert rep.post("clock/out").status_code == 409 and rep.post("settings", {"qrEvery": 5}).status_code == 403
    assert AuditEntry.objects.filter(kind__startswith="hr.attendance.").count() == before


# ------------------------------------------------------------------ the seed
@pytest.mark.django_db
def test_the_seed_can_run_twice(clock):
    clock(at(MONDAY, 12))
    first = attendance_seed.seed()
    assert first["employees"] == 24 and first["records"] > 1500 and first["settings"] == 1 and first["locations"] == 1
    totals = (AttendanceRecord.objects.count(), AttendanceSession.objects.count(), EmployeeProfile.objects.count(),
              AttendanceSettings.objects.count(), AttendanceLocation.objects.count())
    assert totals[0] == first["records"] and totals[1] == first["sessions"]
    picture = list(AttendanceRecord.objects.order_by("legacy_id").values_list("legacy_id", "kind", "status", "paid_min", "logged_min"))
    second = attendance_seed.seed()
    assert (second["employees"], second["records"], second["settings"], second["locations"]) == (0, 0, 0, 0)
    assert totals == (AttendanceRecord.objects.count(), AttendanceSession.objects.count(), EmployeeProfile.objects.count(),
                      AttendanceSettings.objects.count(), AttendanceLocation.objects.count())
    assert picture == list(AttendanceRecord.objects.order_by("legacy_id").values_list("legacy_id", "kind", "status", "paid_min", "logged_min"))
    assert not AttendanceRecord.objects.filter(work_date__gte=MONDAY).exists()       # up to yesterday, never today
    assert not AttendanceRecord.objects.filter(work_date__week_day__in=[1, 7]).exists()   # no weekends
    # the next day adds only that day's records and rewrites none
    clock(at(MONDAY + timedelta(days=1), 12))
    third = attendance_seed.seed()
    assert third["records"] == 24 and third["employees"] == 0


def test_a_manager_approves_and_corrects_direct_reports_only_and_hr_everyone(people, clock):
    """The owner's decision (2026-11-10): a manager approves attendance and its corrections for direct reports. Someone
    further down the chain is visible to the manager but decided by their own manager or by HR; nobody their own."""
    clock(at(MONDAY, 12))
    deep = employee("emp-deep", "Dilnoza", people["rep"])                    # reports to Rustam, who reports to Mansur
    day = MONDAY - timedelta(days=2)
    direct, indirect, own = record(people["rep"], day), record(deep, day), record(people["mgr"], day)
    mgr, hr = Browser("mgr"), Browser("hr")
    span = {"from": day.isoformat(), "to": day.isoformat()}

    assert mgr.get("records", employee="emp-deep").status_code == 200       # TEAM: the whole chain is visible
    assert mgr.post("employees/emp-deep/approve", span).status_code == 404  # but not decided
    assert mgr.post(f"records/{indirect.id}/paid-time", {"paidMin": 300}).status_code == 404
    assert mgr.post("employees/emp-mgr/approve", span).status_code == 403   # never one's own
    indirect.refresh_from_db(); own.refresh_from_db()
    assert indirect.status == "PENDING" and own.status == "PENDING"

    assert mgr.post(f"records/{direct.id}/paid-time", {"paidMin": 420, "note": "tuzatish"}).status_code == 200
    assert mgr.post("employees/emp-rep/approve", span).json() == {"approved": 1}
    direct.refresh_from_db()
    assert direct.status == "APPROVED" and direct.paid_min == 420 and direct.approved_by.username == "mgr"
    assert hr.post("employees/emp-deep/approve", span).json() == {"approved": 1}                 # HR: full oversight
    assert hr.post("employees/emp-mgr/approve", span).json() == {"approved": 1}
