"""Check-in and check-out from the HR bot's Mini App (owner 20.11; hrapp/apps/hr/attendance/checkin.py and tma.py):
Telegram's initData signature checked on the server (401 without it), the branch's radius (outside refused with the
distance), the server's time, lateness from the person's own schedule, no double mark, auto-closing, the correction
request decided by HR (never by oneself), the employee's 403 on HR's calls, and an absent day becoming «Kelmagan» in the
payroll sheet with the same numbers in the app. Every person and number here is made up."""

from __future__ import annotations

import hashlib
import hmac
import json
import time as _time
from datetime import date, datetime, time
from decimal import Decimal
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.test import Client

from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.attendance import checkin, services, tma
from hrapp.apps.hr.attendance.models import (AttendanceCorrection, AttendanceJournal, AttendanceLocation, AttendanceRecord,
                                               AttendanceSession)
from hrapp.apps.hr.core.models import EmployeeProfile, Office, RoleScope, WorkSchedule
from hrapp.apps.hr.payroll import sheet
from hrapp.apps.hr.payroll.models import PayrollProfile
from hrapp.apps.staff.models import Employee

TOKEN = "123456:TEST-" + "x" * 30
TZ = ZoneInfo("Asia/Tashkent")
NOV = date(2026, 11, 1)
GOOD = "plov-va-choy-har-kuni"
CHILONZOR = (41.285, 69.204)                 # the branch's made-up point


def at(day: int, hh: int, mm: int = 0) -> datetime:
    return datetime(2026, 11, day, hh, mm, tzinfo=TZ)


class Clock:
    def __init__(self):
        self.now = at(20, 8, 0)


def init_data(user_id: int, token: str = TOKEN, auth_date: int | None = None, **extra) -> str:
    fields = {"auth_date": str(auth_date if auth_date is not None else int(_time.time())), "query_id": "AAE1",
              "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")), **extra}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(services, "now_utc", lambda: c.now)
    monkeypatch.setattr(sheet, "_today", lambda: c.now.date())
    monkeypatch.setenv("HR_TMA_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("HR_ONEC_MODE", "demo")
    monkeypatch.delenv("HR_TMA_DEV", raising=False)
    return c


def person(first: str, tid: int, office: Office, sched: WorkSchedule, salary: int = 6_000_000) -> EmployeeProfile:
    st = Employee.objects.create(full_name=f"{first} Sinov", position="", status="active", telegram_id=tid)
    emp = EmployeeProfile.objects.create(employee=st, first_name=first, last_name="Sinov", hired_at=date(2025, 1, 1),
                                         office=office, work_schedule=sched, status="ACTIVE")
    PayrollProfile.objects.create(employee=emp, base_salary=salary * 100)
    return emp


@pytest.fixture
def world(db, clock, settings, tmp_path):
    settings.HR_FILES_DIR = str(tmp_path / "hr-files")              # the selfies go here, never next to the code
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE web_role_permissions DROP CONSTRAINT IF EXISTS web_role_permissions_permission_check")
    office = Office.objects.create(name="Chilonzor")
    other = Office.objects.create(name="Sergeli")
    ten = WorkSchedule.objects.create(name="10–19", start_time=time(10, 0), end_time=time(19, 0), days_off=[6, 7])
    nine = WorkSchedule.objects.create(name="09–18", start_time=time(9, 0), end_time=time(18, 0), days_off=[6, 7])
    AttendanceLocation.objects.create(name="Chilonzor filiali", office=office, geofencing=True, latitude=Decimal(str(CHILONZOR[0])),
                                      longitude=Decimal(str(CHILONZOR[1])), radius_km=Decimal("0.15"))
    anvar = person("Anvar", 7001, office, ten)
    barno = person("Barno", 7002, office, nine)
    sardor = person("Sardor", 7004, other, nine)
    hr = person("Madina", 7003, office, nine)
    role = Role.objects.create(key="t_hr", name="t_hr")
    for p in ("hr.pages", "hr.attendance.view", "hr.attendance.edit"):
        RolePermission.objects.create(role=role, permission=p)
    RoleScope.objects.create(role=role, scope="ALL")
    hr.web_user = WebUser.objects.create_user("madina", GOOD, "Madina", "madina@example.uz", ["t_hr"])
    hr.save()
    return {"anvar": anvar, "barno": barno, "hr": hr, "sardor": sardor, "office": office}


class Tma:
    def __init__(self, user_id: int, token: str = TOKEN):
        self.client = Client(HTTP_HOST="127.0.0.1", enforce_csrf_checks=True)
        self.auth = f"tma {init_data(user_id, token)}"

    def get(self, path, **query):
        return self.client.get("/api/hr/tma/" + path, query, HTTP_AUTHORIZATION=self.auth)

    def post(self, path, data=None):
        return self.client.post("/api/hr/tma/" + path, data=json.dumps(data or {}), content_type="application/json",
                                HTTP_AUTHORIZATION=self.auth)


JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"selfie" * 40 + b"\xff\xd9"   # a made-up JPEG (header and end)
PHOTO = "data:image/jpeg;base64," + __import__("base64").b64encode(JPEG_BYTES).decode()
HERE = {"lat": CHILONZOR[0] + 0.0003, "lon": CHILONZOR[1], "accuracy": 20, "photo": PHOTO}   # ~33 m from the point
FAR = {"lat": CHILONZOR[0] + 0.0108, "lon": CHILONZOR[1], "accuracy": 15, "photo": PHOTO}    # ~1.2 km


# ------------------------------------------------------------------ the signature
def test_init_data_signature_is_checked():
    raw = init_data(42)
    assert tma.verify_init_data(raw, [TOKEN])["id"] == 42
    assert tma.verify_init_data(raw, ["other:token", TOKEN])["id"] == 42                # any of the bot's tokens
    with pytest.raises(tma.BadInitData):
        tma.verify_init_data(raw, ["999:another-bot"])                                   # signed by another bot
    tampered = raw.replace("%22id%22%3A42", "%22id%22%3A43")
    assert tampered != raw
    with pytest.raises(tma.BadInitData):
        tma.verify_init_data(tampered, [TOKEN])                                          # someone else's id
    with pytest.raises(tma.BadInitData):
        tma.verify_init_data(init_data(42, auth_date=int(_time.time()) - 3 * 24 * 3600), [TOKEN])   # too old
    with pytest.raises(tma.BadInitData):
        tma.verify_init_data(raw.split("&hash=")[0], [TOKEN])                            # no hash
    with pytest.raises(tma.BadInitData):
        tma.verify_init_data(raw, [])                                                    # no token on the server


def test_api_needs_a_valid_signature(world, monkeypatch):
    c = Client(HTTP_HOST="127.0.0.1")
    assert c.get("/api/hr/tma/me").status_code == 401
    assert c.get("/api/hr/tma/me", HTTP_AUTHORIZATION="tma " + init_data(7001, token="9:wrong")).status_code == 401
    assert c.get("/api/hr/tma/me", HTTP_X_TMA_DEV="7001").status_code == 401             # dev header: off by default
    assert c.post("/api/hr/tma/checkin", data="{}", content_type="application/json").status_code == 401
    r = Tma(7001).get("me")
    assert r.status_code == 200 and r.json()["role"] == "employee" and r.json()["employee"]["name"] == "Anvar Sinov"
    assert Tma(5555).get("me").json()["code"] == "not_linked"                           # signed, not on the staff list
    monkeypatch.setenv("HR_TMA_DEV", "1")
    assert c.get("/api/hr/tma/me", HTTP_X_TMA_DEV="7001").status_code == 200             # the stand's explicit flag


# ------------------------------------------------------------------ the radius, the server's time, no double mark
def test_check_in_inside_the_radius_with_the_servers_time(world, clock):
    clock.now = at(20, 10, 7)
    me = Tma(7001)
    r = me.post("checkin", {**HERE, "time": "06:00"})                                    # a phone's time is ignored
    assert r.status_code == 200, r.content
    body = r.json()
    assert body["state"] == "in" and body["sessions"][0]["in"] == "10:07" and body["lateMin"] == 7
    s = AttendanceSession.objects.get(employee=world["anvar"])
    assert s.source == "TELEGRAM" and 20 <= s.in_distance_m <= 45 and s.in_accuracy_m == 20
    assert not hasattr(s, "latitude")                                                    # never the position
    rec = AttendanceRecord.objects.get(employee=world["anvar"], work_date=date(2026, 11, 20))
    assert rec.kind == "LATE"                                                            # from HIS schedule (10:00)
    assert AttendanceJournal.objects.filter(employee=world["anvar"], event="check_in").exists()


def test_outside_the_radius_is_refused_with_the_distance(world, clock):
    me = Tma(7001)
    r = me.post("checkin", FAR)
    assert r.status_code == 403
    body = r.json()
    assert body["code"] == "outside" and 1100 <= body["distanceM"] <= 1300 and body["radiusM"] == 150
    assert "1,2 km" in body["error"] and "Chilonzor" in body["error"]
    assert not AttendanceSession.objects.filter(employee=world["anvar"]).exists()
    assert AttendanceJournal.objects.filter(employee=world["anvar"], event="refused_outside").exists()
    assert me.post("checkin", {"photo": PHOTO}).json()["code"] == "location_required"   # no position: nothing marked
    assert me.post("checkin", {**HERE, "accuracy": 900}).json()["code"] == "accuracy"   # the phone is not sure
    assert Tma(7004).post("checkin", {"photo": PHOTO}).status_code == 200                # a branch without a point: no check


def test_no_double_mark(world, clock):
    clock.now = at(20, 9, 55)
    me = Tma(7001)
    assert me.post("checkout", HERE).json()["code"] == "not_in"
    assert me.post("checkin", HERE).status_code == 200
    second = me.post("checkin", HERE)
    assert second.status_code == 409 and second.json()["code"] == "already_in" and "09:55" in second.json()["error"]
    assert AttendanceSession.objects.filter(employee=world["anvar"]).count() == 1
    rec = AttendanceRecord.objects.get(employee=world["anvar"], work_date=date(2026, 11, 20))
    assert rec.kind == "ON_TIME"                                                         # 09:55 before his 10:00
    clock.now = at(20, 19, 3)
    out = me.post("checkout", HERE).json()
    assert out["state"] == "out" and out["workedMin"] == 9 * 60 + 8
    assert me.post("checkout", HERE).json()["code"] == "not_in"


def test_forgotten_check_out_is_closed_by_itself(world, clock):
    clock.now = at(19, 9, 0)
    Tma(7002).post("checkin", HERE)
    clock.now = at(19, 20, 30)                                                            # 18:00 + 3 h not yet
    assert checkin.auto_close() == 0
    clock.now = at(19, 21, 1)
    assert checkin.auto_close() == 1
    s = AttendanceSession.objects.get(employee=world["barno"])
    assert s.auto_closed and s.clock_out_at == at(19, 18, 0)
    assert AttendanceJournal.objects.filter(event="auto_closed").count() == 1
    clock.now = at(20, 8, 0)
    day = next(d for d in Tma(7002).get("month").json()["days"] if d["date"] == "2026-11-19")
    assert day["autoClosed"] and day["out"] == "18:00"


# ------------------------------------------------------------------ roles
def test_employee_gets_403_on_hr_calls(world, clock):
    me = Tma(7001)
    for path in ("hr/today", "hr/corrections", "hr/month?employee=%d" % world["barno"].id):
        assert me.get(path).status_code == 403
    assert me.post("hr/corrections/1/approve").status_code == 403
    hr = Tma(7003)
    assert hr.get("me").json()["role"] == "hr"
    board = hr.get("hr/today").json()
    assert board["totals"]["all"] == 4 and board["officeNames"] == ["Chilonzor", "Sergeli"]
    assert hr.get("hr/today", office="Sergeli").json()["totals"]["all"] == 1


def test_board_tells_who_came_late_left_and_not_yet(world, clock):
    clock.now = at(20, 9, 0)
    Tma(7002).post("checkin", HERE)                                                        # Barno 09:00, on time
    clock.now = at(20, 10, 20)
    Tma(7001).post("checkin", HERE)                                                        # Anvar 10:20, late
    Tma(7003).post("checkin", HERE)
    Tma(7003).post("checkout", HERE)                                                       # Madina came and left
    b = Tma(7003).get("hr/today").json()
    by = {p["name"]: p for o in b["offices"] for p in o["people"]}
    assert by["Barno Sinov"]["status"] == "came" and by["Anvar Sinov"]["status"] == "late" and by["Anvar Sinov"]["lateMin"] == 20
    assert by["Madina Sinov"]["status"] == "left" and by["Sardor Sinov"]["status"] == "not_yet"
    assert b["totals"] == {"all": 4, "came": 3, "late": 2, "notYet": 1, "left": 1, "off": 0}


# ------------------------------------------------------------------ corrections and the payroll sheet
def test_absent_day_is_kelmagan_and_a_correction_gives_it_back(world, clock):
    anvar = world["anvar"]
    me = Tma(7001)
    # 2..19 Nov on working days he checked in, except the 4th and the 12th (no mark at all)
    for d in range(2, 20):
        if date(2026, 11, d).isoweekday() > 5 or d in (4, 12):
            continue
        clock.now = at(d, 9, 50)
        assert me.post("checkin", HERE).status_code == 200
        clock.now = at(d, 19, 0)
        assert me.post("checkout", HERE).status_code == 200
    clock.now = at(20, 9, 0)
    s = sheet.sheet(None, NOV)
    row = next(r for r in s["rows"] if r["employeeId"] == anvar.id)["values"]
    assert row["kelmagan"] == 2                                                           # the sheet counts the two
    month = me.get("month", month="2026-11").json()
    assert month["summary"]["absent"] == 2 and month["sheet"]["kelmagan"] == 2            # the app says the same
    assert month["sheet"]["okladDavomat"] == row["oklad_davomat"] and month["sheet"]["ushlanma"] == row["ushlanma"]
    assert [d["kind"] for d in month["days"] if d["date"] in ("2026-11-04", "2026-11-12")] == ["ABSENT", "ABSENT"]

    r = me.post("corrections", {"date": "2026-11-12", "kind": "FORGOT_IN", "clockIn": "09:58", "clockOut": "19:00",
                                "reason": "Telefon oʻchib qolgan edi"})
    assert r.status_code == 200 and r.json()["status"] == "PENDING"
    assert me.post("corrections", {"date": "2026-11-12", "clockIn": "09:58", "reason": "yana"}).json()["code"] == "duplicate"
    assert me.post("corrections", {"date": "2026-11-25", "clockIn": "09:00", "reason": "kelajak"}).status_code == 400
    cid = r.json()["id"]
    assert Tma(7003).get("hr/corrections").json()["items"][0]["id"] == cid
    assert Tma(7003).post(f"hr/corrections/{cid}/reject").json()["code"] == "validation"     # a reason to reject
    ok = Tma(7003).post(f"hr/corrections/{cid}/approve", {"note": "ok"})
    assert ok.status_code == 200 and ok.json()["status"] == "APPROVED" and ok.json()["decidedBy"] == "Madina Sinov"
    assert Tma(7003).post(f"hr/corrections/{cid}/approve").status_code == 409                # decided once
    rec = AttendanceRecord.objects.get(employee=anvar, work_date=date(2026, 11, 12))
    assert rec.status == "APPROVED" and rec.kind == "ON_TIME" and rec.logged_min == 9 * 60 + 2
    row = next(r for r in sheet.sheet(None, NOV)["rows"] if r["employeeId"] == anvar.id)["values"]
    assert row["kelmagan"] == 1                                                           # the sheet followed
    assert me.get("month").json()["summary"]["absent"] == 1
    assert AttendanceJournal.objects.filter(event__in=("correction_requested", "correction_approved")).count() == 2


def test_nobody_decides_their_own_correction(world, clock):
    clock.now = at(20, 9, 0)
    hr = Tma(7003)
    cid = hr.post("corrections", {"date": "2026-11-19", "clockOut": "18:00", "reason": "Ketishni unutdim"}).json()["id"]
    r = hr.post(f"hr/corrections/{cid}/approve")
    assert r.status_code == 403
    assert AttendanceCorrection.objects.get(id=cid).status == "PENDING"


def test_late_is_counted_from_the_persons_schedule_else_the_setting(world, clock):
    conf = services.settings()
    conf.late_after = time(8, 30)
    conf.save()
    anvar = world["anvar"]
    assert services.schedule_of(anvar)[0] == time(10, 0)
    assert services.late_minutes(anvar, at(20, 10, 0), "Asia/Tashkent") == 0
    assert services.late_minutes(anvar, at(20, 10, 15), "Asia/Tashkent") == 15
    anvar.work_schedule = None
    anvar.save()
    anvar.refresh_from_db()
    assert services.schedule_of(anvar)[0] == time(8, 30) and services.schedule_of(anvar)[2] == "settings"
    assert services.late_minutes(anvar, at(20, 8, 40), "Asia/Tashkent") == 10


def test_branch_point_is_set_on_the_location(world):
    loc = AttendanceLocation.objects.get(name="Chilonzor filiali")
    out = services.update_location(loc.id, {"latitude": "41.3", "longitude": 69.25, "radiusKm": 0.2})
    assert out["latitude"] == 41.3 and out["longitude"] == 69.25 and out["radiusKm"] == 0.2
    with pytest.raises(Exception):
        services.update_location(loc.id, {"latitude": 123})


# ------------------------------------------------------------------ the bot: a Mini App button and the menu button
def test_the_bot_sends_a_mini_app_button_and_sets_the_menu(tmp_path):
    from types import SimpleNamespace

    from hrapp.runtime.packages import App, PackageHub, web_app_url
    from hrapp.runtime.telegram import TelegramGateway

    assert web_app_url("https://abc.trycloudflare.com/tma") and not web_app_url("http://127.0.0.1:8226/tma")
    assert not web_app_url("https://x.uz/tma?a=1 b") and not web_app_url("javascript:alert(1)")
    hub = PackageHub(SimpleNamespace(store=None, org={}), tmp_path)
    rows = hub.buttons("hr-davomat", [[{"text": "Ilovani ochish", "web_app": "https://abc.trycloudflare.com/tma"},
                                       {"text": "bad", "web_app": "http://abc/tma"}]])
    assert rows == [[{"text": "Ilovani ochish", "web_app": "https://abc.trycloudflare.com/tma"}]]
    assert TelegramGateway.keyboard(rows) == {"inline_keyboard": [[{"text": "Ilovani ochish",
                                                                    "web_app": {"url": "https://abc.trycloudflare.com/tma"}}]]}
    seen, logs = [], []
    hub.api = SimpleNamespace(person=lambda telegram_id: {"name": "A"} if telegram_id == 7001 else None,
                              may_use=lambda front, person: True)
    hub.menu_setters["main"] = lambda chat, text, url: seen.append((chat, text, url))
    app = App.__new__(App)
    app.hub, app.id = hub, "hr-davomat"
    app.log = lambda kind, detail: logs.append(kind)
    app._on_staff_list = lambda tid: tid == 7002                          # bound on the staff list, no role
    assert app.menu_button(7001, "Davomat", "https://abc.trycloudflare.com/tma")
    assert app.menu_button(7002, "Davomat", "https://abc.trycloudflare.com/tma")
    assert not app.menu_button(9999, "Davomat", "https://abc.trycloudflare.com/tma")       # a stranger: never
    assert not app.menu_button(7001, "Davomat", "http://127.0.0.1:8226/tma")              # Telegram takes https only
    assert seen == [("7001", "Davomat", "https://abc.trycloudflare.com/tma"), ("7002", "Davomat", "https://abc.trycloudflare.com/tma")]
    assert logs == ["menu_denied", "menu_failed"]


# ------------------------------------------------------------------ the selfie (owner 21.11) and the day off
def web(login: str) -> Client:
    c = Client(HTTP_HOST="127.0.0.1", enforce_csrf_checks=True)
    r = c.post("/api/auth/login", data=json.dumps({"login": login, "password": GOOD}), content_type="application/json")
    assert r.status_code == 200, r.content
    return c


def test_no_photo_no_mark_and_the_photo_is_a_file_in_the_company_folder(world, clock, settings):
    clock.now = at(20, 9, 58)
    me = Tma(7001)
    bare = {k: v for k, v in HERE.items() if k != "photo"}
    r = me.post("checkin", bare)
    assert r.status_code == 400 and r.json()["code"] == "photo_required"
    assert not AttendanceSession.objects.filter(employee=world["anvar"]).exists()        # nothing marked
    assert not AttendanceJournal.objects.filter(employee=world["anvar"], event="check_in").exists()
    assert me.get("today").json()["photoRequired"] is True                               # on by default

    r = me.post("checkin", HERE)
    assert r.status_code == 200, r.content
    s = AttendanceSession.objects.get(employee=world["anvar"])
    assert s.in_photo.startswith(f"attphoto-{world['anvar'].id}-in-") and s.in_photo.endswith(".jpg")
    kept = __import__("pathlib").Path(settings.HR_FILES_DIR) / s.in_photo
    assert kept.read_bytes() == JPEG_BYTES                                               # the bytes, in the HR files folder
    assert r.json()["sessions"][0]["photoIn"] is True
    line = AttendanceJournal.objects.get(employee=world["anvar"], event="check_in")
    assert line.detail["photo"] is True and "selfie" not in json.dumps(line.detail)      # the journal: never the photo

    clock.now = at(20, 19, 1)
    assert me.post("checkout", bare).json()["code"] == "photo_required"
    assert AttendanceSession.objects.get(id=s.id).clock_out_at is None                   # still open
    assert me.post("checkout", HERE).status_code == 200
    s.refresh_from_db()
    assert s.clock_out_at is not None and s.out_photo.startswith(f"attphoto-{world['anvar'].id}-out-")


def test_a_photo_that_is_not_a_jpeg_is_refused(world, clock):
    me = Tma(7001)
    png = "data:image/png;base64," + __import__("base64").b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 100).decode()
    assert me.post("checkin", {**HERE, "photo": png}).json()["code"] == "photo_invalid"
    fake = __import__("base64").b64encode(b"<html>" + b"x" * 100).decode()
    assert me.post("checkin", {**HERE, "photo": fake}).json()["code"] == "photo_invalid"
    assert me.post("checkin", {**HERE, "photo": "@@not base64@@"}).json()["code"] == "photo_invalid"
    big = __import__("base64").b64encode(b"\xff\xd8\xff" + b"0" * (checkin.PHOTO_MAX + 10)).decode()
    assert me.post("checkin", {**HERE, "photo": big}).status_code == 413
    assert not AttendanceSession.objects.filter(employee=world["anvar"]).exists()


def test_the_setting_switches_the_photo_off(world, clock):
    assert services.settings_json(services.settings())["photoRequired"] is True
    assert services.update_settings({"photoRequired": False})["photoRequired"] is False
    with pytest.raises(Exception):
        services.update_settings({"photoRequired": "yes"})
    me = Tma(7001)
    assert me.get("today").json()["photoRequired"] is False
    bare = {k: v for k, v in HERE.items() if k != "photo"}
    assert me.post("checkin", bare).status_code == 200
    assert AttendanceSession.objects.get(employee=world["anvar"]).in_photo == ""


def test_hr_sees_the_photo_a_person_only_their_own(world, clock):
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE web_role_permissions DROP CONSTRAINT IF EXISTS web_role_permissions_permission_check")
    clock.now = at(20, 9, 50)
    assert Tma(7001).post("checkin", HERE).status_code == 200
    assert Tma(7002).post("checkin", HERE).status_code == 200
    anvar_s = AttendanceSession.objects.get(employee=world["anvar"])
    barno_s = AttendanceSession.objects.get(employee=world["barno"])
    # the Mini App: one's own, never another's; HR within their scope
    r = Tma(7001).get(f"photo/{anvar_s.id}/in")
    assert r.status_code == 200 and r["Content-Type"] == "image/jpeg" and b"".join(r.streaming_content) == JPEG_BYTES
    assert Tma(7001).get(f"photo/{barno_s.id}/in").status_code == 404
    assert Tma(7001).get(f"photo/{anvar_s.id}/out").status_code == 404                   # no check-out photo yet
    assert Tma(7003).get(f"photo/{barno_s.id}/in").status_code == 200
    assert Client(HTTP_HOST="127.0.0.1").get(f"/api/hr/tma/photo/{anvar_s.id}/in").status_code == 401
    # the HR pages: HR sees it in the record, a SELF account only its own
    hr = web("madina")
    rec = hr.get("/api/hr/attendance/records", {"employee": world["barno"].id}).json()["items"][0]
    assert rec["clockInPhoto"] == f"/api/hr/attendance/photos/{barno_s.id}/in"
    assert hr.get(rec["clockInPhoto"]).status_code == 200
    role = Role.objects.create(key="t_self", name="t_self")
    for p in ("hr.pages", "hr.attendance.view"):
        RolePermission.objects.create(role=role, permission=p)
    RoleScope.objects.create(role=role, scope="SELF")
    anvar = world["anvar"]
    anvar.web_user = WebUser.objects.create_user("anvar", GOOD, "Anvar", "anvar@example.uz", ["t_self"])
    anvar.save()
    mine = web("anvar")
    assert mine.get(f"/api/hr/attendance/photos/{anvar_s.id}/in").status_code == 200
    assert mine.get(f"/api/hr/attendance/photos/{barno_s.id}/in").status_code == 404


def test_a_day_off_is_never_late(world, clock):
    """The owner's screen 21.11: «Bugun dam olish kuni» and «591 DAQIQA KECHIKDINGIZ» at 17:51. 591 = 17:51 − 08:00 on
    the company's clock (Tashkent): the time zone was right, the day off was not looked at."""
    madina = world["hr"]
    madina.work_schedule = WorkSchedule.objects.create(name="08–17", start_time=time(8, 0), end_time=time(17, 0),
                                                       days_off=[6, 7])
    madina.save()
    clock.now = at(21, 17, 51)                                                            # Saturday 21.11
    assert date(2026, 11, 21).isoweekday() == 6
    body = Tma(7003).post("checkin", HERE).json()
    assert body["workday"] is False and body["lateMin"] == 0
    rec = AttendanceRecord.objects.get(employee=madina, work_date=date(2026, 11, 21))
    assert rec.kind == "ON_TIME"                                                          # so no lateness fine either
    assert AttendanceJournal.objects.get(employee=madina, event="check_in").detail["lateMin"] == 0
    assert services.late_minutes(madina, at(20, 17, 51), "Asia/Tashkent") == 591          # a working Friday: still late
    day = next(d for d in Tma(7003).get("month").json()["days"] if d["date"] == "2026-11-21")
    assert day["lateMin"] == 0
    # a LATE record kept on a day off before the fix is no fine for payroll
    from hrapp.apps.hr.attendance import lateness
    AttendanceRecord.objects.filter(id=rec.id).update(kind="LATE")
    assert lateness.late_days(madina.id, date(2026, 11, 1), date(2026, 11, 30)) == []


# ------------------------------------------------------------------ «Smena»: who is at work now (owner 21.11)
def test_smena_shows_who_is_here_by_branch_with_the_last_action(world, clock):
    from hrapp.apps.people.models import TelegramContact
    clock.now = at(20, 9, 0)
    assert Tma(7002).post("checkin", HERE).status_code == 200                            # Barno, on time, inside
    clock.now = at(20, 10, 20)
    assert Tma(7001).post("checkin", HERE).status_code == 200                            # Anvar, 20 min late
    assert Tma(7004).post("checkin", {"photo": PHOTO}).status_code == 200                # Sardor, a branch without a point
    clock.now = at(20, 12, 0)
    assert Tma(7002).post("checkout", HERE).status_code == 200                           # Barno has left
    TelegramContact.objects.create(telegram_id=7001, front="onboarding", last_seen=at(20, 12, 30))
    TelegramContact.objects.create(telegram_id=7004, front="onboarding", last_seen=at(19, 18, 0))   # yesterday: not today's
    clock.now = at(20, 13, 0)

    hr = web("madina")
    body = hr.get("/api/hr/attendance/shift").json()
    assert body["sales"] == {"available": False, "reason": "no_seller_source"}           # nothing guessed from names
    assert body["officeNames"] == ["Chilonzor", "Sergeli"]
    chil = next(o for o in body["offices"] if o["name"] == "Chilonzor")
    assert [p["name"] for p in chil["people"]] == ["Anvar Sinov", "Barno Sinov"]         # on shift first, those who left below
    anvar, barno = chil["people"]
    assert anvar["status"] == "on" and anvar["since"] == "10:20" and anvar["lateMin"] == 20
    assert anvar["place"]["where"] == "inside" and anvar["place"]["radiusM"] == 150
    assert anvar["photo"].startswith("/api/hr/attendance/photos/") and hr.get(anvar["photo"]).status_code == 200
    assert anvar["lastAction"]["kind"] == "bot_message" and anvar["lastAction"]["time"] == "12:30"
    assert barno["status"] == "left" and barno["out"] == "12:00" and barno["lateMin"] == 0
    assert barno["lastAction"]["kind"] == "check_out" and barno["outPhoto"]
    assert chil["totals"] == {"on": 1, "left": 1, "late": 1, "outside": 0, "notYet": 1, "leave": 0}   # Madina has not come
    assert [x["name"] for x in chil["absent"]] == ["Madina Sinov"] and chil["absent"][0]["schedule"] == "09:00–18:00"
    assert chil["absent"][0]["overdueMin"] == 4 * 60                                     # 13:00, her day starts 09:00
    assert anvar["schedule"] == "10:00–19:00"
    feed = [(x["time"], x["name"], x["kind"]) for x in body["feed"]]
    assert feed[0] == ("12:00", "Barno Sinov", "check_out") and ("10:20", "Anvar Sinov", "check_in") in feed
    assert next(x for x in body["feed"] if x["name"] == "Anvar Sinov")["lateMin"] == 20
    serg = next(o for o in body["offices"] if o["name"] == "Sergeli")
    sardor = serg["people"][0]
    assert sardor["place"]["where"] == "unchecked" and sardor["lastAction"]["kind"] == "check_in"
    assert body["totals"]["on"] == 2

    only = hr.get("/api/hr/attendance/shift", {"office": "Sergeli"}).json()
    assert [o["name"] for o in only["offices"]] == ["Sergeli"]

    # no account, no page; an account without hr.attendance.view: refused
    assert Client(HTTP_HOST="127.0.0.1").get("/api/hr/attendance/shift").status_code == 401
    role = Role.objects.create(key="t_none", name="t_none")
    RolePermission.objects.create(role=role, permission="hr.pages")
    WebUser.objects.create_user("bekor", GOOD, "Bekor", "bekor@example.uz", ["t_none"])
    assert web("bekor").get("/api/hr/attendance/shift").status_code == 403


def test_smena_names_who_is_absent_and_who_is_on_leave(world, clock):
    """«Kelmagan» is only a working day with no mark and no approved leave; an approved leave is «Taʼtilda»; a pending
    request changes nothing (03.12)."""
    from hrapp.apps.hr.time_off.models import LeaveRequest, LeaveType
    yillik = LeaveType.objects.create(name="Yillik taʼtil", enabled=True)
    LeaveRequest.objects.create(employee=world["anvar"], leave_type=yillik, date_from=date(2026, 11, 18),
                                date_to=date(2026, 11, 24), total_days=Decimal(5), status="APPROVED")
    LeaveRequest.objects.create(employee=world["barno"], leave_type=yillik, date_from=date(2026, 11, 20),
                                date_to=date(2026, 11, 20), total_days=Decimal(1), status="PENDING")
    clock.now = at(20, 11, 0)
    body = web("madina").get("/api/hr/attendance/shift").json()
    chil = next(o for o in body["offices"] if o["name"] == "Chilonzor")
    assert [x["name"] for x in chil["onLeave"]] == ["Anvar Sinov"] and chil["onLeave"][0]["to"] == "2026-11-24"
    assert [x["name"] for x in chil["absent"]] == ["Barno Sinov", "Madina Sinov"]      # pending leave: still absent
    assert chil["totals"]["notYet"] == 2 and chil["totals"]["leave"] == 1
    assert body["totals"]["leave"] == 1 and body["totals"]["notYet"] == 3               # + Sardor in Sergeli


def test_smena_keeps_to_the_callers_scope(world, clock):
    clock.now = at(20, 9, 50)
    for tid in (7001, 7002):
        assert Tma(tid).post("checkin", HERE).status_code == 200
    role = Role.objects.create(key="t_self2", name="t_self2")
    for p in ("hr.pages", "hr.attendance.view"):
        RolePermission.objects.create(role=role, permission=p)
    RoleScope.objects.create(role=role, scope="SELF")
    anvar = world["anvar"]
    anvar.web_user = WebUser.objects.create_user("anvar2", GOOD, "Anvar", "anvar2@example.uz", ["t_self2"])
    anvar.save()
    body = web("anvar2").get("/api/hr/attendance/shift").json()
    names = [p["name"] for o in body["offices"] for p in o["people"]]
    assert names == ["Anvar Sinov"]
