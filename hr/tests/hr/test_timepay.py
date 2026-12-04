"""TimePay (Hikvision Face ID turnstiles through the TimePay cloud) → attendance (hrapp/apps/hr/attendance/timepay.py):
the payloads as the old HR read them (webhook and Integration API rows), the TimePay user ↔ employee mapping (phone,
name, by hand, never a guess), the same pass taken twice is one pass, the day's first pass in and last pass out with
lateness from the person's own schedule, the webhook's token (constant-time, always 200, off without a token), the
status that never shows a token, and the scheduler's slot. HTTP is mocked: nothing reaches TimePay. Every person,
phone and number here is made up."""

from __future__ import annotations

import io
import json
from datetime import date, datetime, time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command
from django.test import Client

from hrapp.apps.hr.attendance import services, timepay
from hrapp.apps.hr.attendance.models import (AttendanceCorrection, AttendanceJournal, AttendanceRecord, AttendanceSession,
                                               TimePayEvent, TimePayUser)
from hrapp.apps.hr.core.models import EmployeeProfile, Office, WorkSchedule
from hrapp.apps.hr.payroll import sheet
from hrapp.apps.staff.models import Employee

TZ = ZoneInfo("Asia/Tashkent")
API_TOKEN = "timepay_testprefix:" + "s" * 32
HOOK_TOKEN = "hook-" + "h" * 30
DAY = date(2026, 11, 20)                     # a Friday: a working day for everyone here


def at(day: int, hh: int, mm: int = 0, ss: int = 0) -> datetime:
    return datetime(2026, 11, day, hh, mm, ss, tzinfo=TZ)


class Clock:
    def __init__(self):
        self.now = at(20, 14, 0)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(services, "now_utc", lambda: c.now)
    monkeypatch.setattr(sheet, "_today", lambda: c.now.date())
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    monkeypatch.setenv("HR_ONEC_MODE", "demo")
    for k in ("TIMEPAY_API_TOKEN", "TIMEPAY_TOKEN", "TIMEPAY_API_BASE", "TIMEPAY_SYNC_MINUTES"):
        monkeypatch.delenv(k, raising=False)
    timepay._PHONES.update(at=0.0, map={})
    return c


def person(first: str, last: str, sched: WorkSchedule, office: Office, phone: str | None = None) -> EmployeeProfile:
    st = Employee.objects.create(full_name=f"{first} {last}", position="", status="active", phone=phone)
    return EmployeeProfile.objects.create(employee=st, first_name=first, last_name=last, hired_at=date(2025, 1, 1),
                                          office=office, work_schedule=sched, status="ACTIVE")


@pytest.fixture
def world(db, clock):
    office = Office.objects.create(name="Chilonzor")
    ten = WorkSchedule.objects.create(name="10–19", start_time=time(10, 0), end_time=time(19, 0), days_off=[6, 7])
    nine = WorkSchedule.objects.create(name="09–18", start_time=time(9, 0), end_time=time(18, 0), days_off=[6, 7])
    return {
        "anvar": person("Anvar", "Karimov", ten, office, phone="+998901112233"),
        "barno": person("Barno", "Toshmatova", nine, office),
        "sardor": person("Sardor", "Aliyev", nine, office),
        "nine": nine,
        "office": office,
    }


# ------------------------------------------------------------------ a fake TimePay API
def row(rid: int, uid: int, first: str, last: str, action: str, hh: int, mm: int, ss: int = 0, day: int = 20, **extra) -> dict:
    """An /checkinouts/ row as the real API gave it (26.09): no phone; work_date's clock is always 09:00."""
    return {"id": rid, "employee": {"id": uid, "first_name": first, "last_name": last, "middle_name": ""},
            "action": action, "status": "ACCEPTED", "source": "FACE_ID", "branch": {"id": 3, "name": "Chilonzor"},
            "work_date": f"2026-11-{day:02d}T09:00:00+05:00", "created_at": f"2026-11-{day:02d}T{hh:02d}:{mm:02d}:{ss:02d}+05:00",
            "late_minutes": 0, "comment": "", **extra}


class FakeApi:
    def __init__(self, checkins: list[dict], employees: list[dict] | None = None, fail: int | None = None):
        self.checkins, self.employees, self.fail = checkins, employees or [], fail
        self.calls: list[tuple[str, dict, dict]] = []

    def __call__(self, req, timeout=None):
        parts = urlsplit(req.full_url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        self.calls.append((parts.path, q, dict(req.header_items())))
        if self.fail:
            raise HTTPError(req.full_url, self.fail, "no", {}, io.BytesIO(b'{"detail":"x"}'))
        rows = self.checkins if parts.path.endswith("/checkinouts/") else self.employees
        off, lim = int(q.get("offset", 0)), int(q.get("limit", 100))
        part = rows[off:off + lim]
        body = {"count": len(rows), "next": "more" if off + lim < len(rows) else None, "results": part}
        return io.BytesIO(json.dumps(body).encode())


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("TIMEPAY_API_TOKEN", API_TOKEN)

    def use(checkins, employees=None, fail=None):
        fake = FakeApi(checkins, employees, fail)
        monkeypatch.setattr(timepay, "urlopen", fake)
        return fake
    return use


DAY_ROWS = [
    row(1, 501, "Anvar", "Karimov", "IN", 10, 7, 33),       # by phone (from /employees/): 7 min late on 10:00
    row(2, 501, "Anvar", "Karimov", "OUT", 13, 0),
    row(3, 501, "Anvar", "Karimov", "IN", 14, 0),
    row(4, 501, "Anvar", "Karimov", "OUT", 19, 2),
    row(5, 502, "Barno", "Toshmatova", "IN", 8, 55),        # by name: on time on 09:00
    row(6, 502, "Barno", "Toshmatova", "OUT", 12, 0),
    row(7, 502, "Barno", "Toshmatova", "IN", 13, 0),        # back from lunch, not yet out: open
    row(8, 503, "Notanish", "Odam", "IN", 9, 1),           # nobody in HR
    row(9, 501, "Anvar", "Karimov", "IN", 9, 30, type="TRACKING"),   # a tracking ping: not a pass
    row(10, 501, "Anvar", "Karimov", "IN", 9, 31, status="REJECTED"),  # a refused try
]
EMPLOYEES = [{"id": 501, "first_name": "Anvar", "last_name": "Karimov", "phone_number": "998 90 111-22-33"},
             {"id": 503, "first_name": "Notanish", "last_name": "Odam", "phone_number": "+998977777777"}]


# ------------------------------------------------------------------ parsing
def test_webhook_payload_is_read_field_for_field():
    p = {"event_type": "check_in_out", "action": "IN", "local_date": "2026-11-20", "local_time": "2026-11-20 09:05:12",
         "branch_name": "Chilonzor", "source": "FACE_ID",
         "user": {"id": 77, "first_name": "Anvar", "last_name": "Karimov", "phone_number": "+998901112233"}}
    assert timepay.parse_event(p) == {"timepay_id": "77", "name": "Anvar Karimov", "phone": "+998901112233",
                                      "day": "2026-11-20", "clock": "09:05:12", "direction": "in",
                                      "branch": "Chilonzor", "mode": "FACE_ID"}
    assert timepay.parse_event({**p, "local_time": "09:05"})["clock"] == "09:05:00"
    assert timepay.parse_event({**p, "action": "OUT"})["direction"] == "out"
    no_local = {k: v for k, v in p.items() if k not in ("local_date", "local_time")}
    assert timepay.parse_event({**no_local, "timestamp": "2026-11-20T18:01:00+05:00"})[("day")] == "2026-11-20"
    assert timepay.parse_event({**no_local, "timestamp": "2026-11-20T18:01:00+05:00"})["clock"] == "18:01:00"
    assert timepay.parse_event({**p, "user": {"first_name": "X"}}) is None          # no user.id
    assert timepay.parse_event(no_local) is None                                    # no time
    assert timepay.parse_event("nonsense") is None


def test_api_row_becomes_the_webhook_shape(db, clock):
    p = timepay.api_to_payload(row(1, 501, "Anvar", "Karimov", "IN", 10, 7, 33), lambda uid: "+998901112233")
    assert p["action"] == "IN" and p["user"]["id"] == 501 and p["user"]["phone_number"] == "+998901112233"
    assert p["local_date"] == "2026-11-20" and p["local_time"] == "2026-11-20 10:07:33"    # created_at, not work_date's 09:00
    assert p["branch_name"] == "Chilonzor" and p["source"] == "FACE_ID"
    assert timepay.parse_event(p)["clock"] == "10:07:33"
    assert timepay.api_to_payload(row(1, 501, "A", "B", "IN", 10, 0, type="TRACKING")) is None
    assert timepay.api_to_payload(row(1, 501, "A", "B", "IN", 10, 0, status="DENIED")) is None
    assert timepay.api_to_payload({"id": 1, "action": "IN"}) is None                       # nobody on it
    utc = row(1, 501, "A", "B", "OUT", 0, 0)
    utc["created_at"] = "2026-11-20T13:30:00Z"                                             # UTC → Tashkent 18:30
    assert timepay.api_to_payload(utc)["local_time"] == "2026-11-20 18:30:00"
    assert timepay.api_to_payload({**utc, "action": "CHECK_OUT"})["action"] == "OUT"


def test_names_match_the_old_hrs_way():
    t = timepay.name_tokens
    assert t("Xusniddin Qodirov o'g'li") == t("Husniddin Kodirov")                         # x/h, q/k, ogli
    assert t("Анвар Каримов") == t("Anvar Karimov")
    assert timepay.name_score(t("Karimov Anvar"), t("Anvar Karimov")) == 1.0                # order does not matter
    cands = [(1, [t("Anvar Karimov")]), (2, [t("Barno Toshmatova")])]
    assert timepay.suggest("Anvar Karimov", cands)["sure"] is True
    assert timepay.suggest("Anvar", cands)["sure"] is False                                # one word: never sure
    twins = [(1, [t("Anvar Karimov")]), (2, [t("Anvar Karimov")])]
    assert timepay.suggest("Anvar Karimov", twins) is None                                  # ambiguous: nobody


# ------------------------------------------------------------------ pull: mapping, sessions, lateness
def test_pull_maps_by_phone_then_name_and_writes_the_days(world, api):
    fake = api(DAY_ROWS, EMPLOYEES)
    r = timepay.sync(DAY)
    assert r["ok"] and r["total"] == 10 and r["skipped"] == 2 and r["new"] == 8
    assert r["matched"] == 7 and r["unmatched"] == 1 and r["days"] == 2

    path, query, headers = fake.calls[0]
    assert path == "/api/v1/integration/checkinouts/"
    assert query == {"date": "2026-11-20", "limit": "100", "offset": "0"}
    assert headers["Authorization"] == f"Bearer {API_TOKEN}"
    assert any(c[0].endswith("/employees/") for c in fake.calls)                           # phones for the unmatched

    anvar, barno = world["anvar"], world["barno"]
    assert TimePayUser.objects.get(timepay_id="501").employee == anvar
    assert TimePayUser.objects.get(timepay_id="501").matched_by == "PHONE"
    assert TimePayUser.objects.get(timepay_id="502").employee == barno
    assert TimePayUser.objects.get(timepay_id="502").matched_by == "NAME"
    stranger = TimePayUser.objects.get(timepay_id="503")
    assert stranger.employee is None and stranger.phone == "+998977777777"

    s = AttendanceSession.objects.get(employee=anvar, work_date=DAY)                       # one session: first in, last out
    assert s.source == "TURNIKET" and s.clock_in_at == at(20, 10, 7, 33) and s.clock_out_at == at(20, 19, 2)
    assert s.clock_in_place == "Chilonzor"
    rec = AttendanceRecord.objects.get(employee=anvar, work_date=DAY)
    assert rec.kind == "LATE" and rec.logged_min == 534
    from hrapp.apps.hr.attendance import lateness
    assert lateness.late_days(anvar.id, DAY, DAY) == [(DAY, 7)]                           # payroll's reading

    b = AttendanceSession.objects.get(employee=barno, work_date=DAY)                       # the last pass is an entry
    assert b.clock_in_at == at(20, 8, 55) and b.clock_out_at is None
    assert AttendanceRecord.objects.get(employee=barno, work_date=DAY).kind == "ON_TIME"

    raw = TimePayEvent.objects.get(timepay_id="503")                                      # unmatched: kept raw
    assert raw.employee is None and raw.reason and raw.raw["_api_raw"]["id"] == 8
    assert TimePayEvent.objects.filter(employee__isnull=True).count() == 1
    line = AttendanceJournal.objects.filter(event="turniket", employee=anvar).get()
    assert line.detail["lateMin"] == 7 and line.detail["clockIn"] == "10:07"


def test_the_same_pull_twice_changes_nothing(world, api):
    api(DAY_ROWS, EMPLOYEES)
    timepay.sync(DAY)
    sessions = list(AttendanceSession.objects.order_by("id").values_list("id", "clock_in_at", "clock_out_at"))
    lines = AttendanceJournal.objects.filter(event="turniket").count()
    r = timepay.sync(DAY)
    assert r["new"] == 0 and r["duplicate"] == 8 and r["days"] == 0
    assert TimePayEvent.objects.count() == 8
    assert list(AttendanceSession.objects.order_by("id").values_list("id", "clock_in_at", "clock_out_at")) == sessions
    assert AttendanceJournal.objects.filter(event="turniket").count() == lines
    # the webhook bringing a pass the pull already took: still one pass
    hook = {"action": "IN", "local_date": "2026-11-20", "local_time": "10:07:33",
            "user": {"id": 501, "first_name": "Anvar", "last_name": "Karimov"}}
    assert timepay.ingest([hook], via="webhook")["duplicate"] == 1


def test_a_later_pass_moves_the_check_out(world, api, clock):
    api(DAY_ROWS[4:7], [])
    timepay.sync(DAY)
    barno = world["barno"]
    assert AttendanceSession.objects.get(employee=barno).clock_out_at is None
    clock.now = at(20, 18, 30)
    api(DAY_ROWS[4:7] + [row(11, 502, "Barno", "Toshmatova", "OUT", 18, 10)], [])
    timepay.sync(DAY)
    s = AttendanceSession.objects.get(employee=barno)
    assert s.clock_in_at == at(20, 8, 55) and s.clock_out_at == at(20, 18, 10) and not s.auto_closed
    assert AttendanceSession.objects.filter(employee=barno).count() == 1


def test_pages_are_followed(world, api):
    rows = [row(i, 502, "Barno", "Toshmatova", "IN" if i % 2 else "OUT", 8 + i // 60, i % 60) for i in range(1, 151)]
    fake = api(rows, [])
    r = timepay.sync(DAY)
    assert r["total"] == 150 and r["new"] == 150
    offsets = [c[1]["offset"] for c in fake.calls if c[0].endswith("/checkinouts/")]
    assert offsets == ["0", "100"]


def test_only_exits_mean_present_but_never_late(world, api):
    api([row(1, 501, "Anvar", "Karimov", "OUT", 19, 0)], EMPLOYEES)
    timepay.sync(DAY)
    rec = AttendanceRecord.objects.get(employee=world["anvar"], work_date=DAY)
    assert rec.kind == "ON_TIME"


def test_a_mapping_by_hand_attaches_earlier_passes(world, api):
    api(DAY_ROWS, EMPLOYEES)
    timepay.sync(DAY)
    sardor = world["sardor"]
    assert not AttendanceSession.objects.filter(employee=sardor).exists()
    out = io.StringIO()
    call_command("timepay", "link", "503", str(sardor.id), stdout=out)
    assert "1 days rebuilt" in out.getvalue()
    tp = TimePayUser.objects.get(timepay_id="503")
    assert tp.employee == sardor and tp.matched_by == "MANUAL"
    s = AttendanceSession.objects.get(employee=sardor, work_date=DAY)
    assert s.clock_in_at == at(20, 9, 1) and s.clock_out_at is None
    assert AttendanceRecord.objects.get(employee=sardor, work_date=DAY).kind == "LATE"
    assert not TimePayEvent.objects.filter(employee__isnull=True).exists()

    call_command("timepay", "link", "503", "--nobody", stdout=io.StringIO())             # «not one of ours»
    assert not AttendanceSession.objects.filter(employee=sardor).exists()
    assert not AttendanceRecord.objects.filter(employee=sardor, work_date=DAY).exists()
    assert timepay.rematch()["linked"] == 0                                                # never matched again by itself


def test_two_people_with_one_phone_get_nobody(world, api):
    world["barno"].employee.phone = "+998901112233"
    world["barno"].employee.save()
    api([row(1, 501, "Xyz", "Qwe", "IN", 10, 0)], EMPLOYEES)
    timepay.sync(DAY)
    assert TimePayUser.objects.get(timepay_id="501").employee is None


def test_a_day_hr_corrected_is_left_alone(world, api):
    anvar = world["anvar"]
    AttendanceCorrection.objects.create(employee=anvar, work_date=DAY, kind="FORGOT_IN", clock_in=time(10, 0),
                                        reason="turniket ishlamadi", status="APPROVED")
    api(DAY_ROWS[:4], EMPLOYEES)
    timepay.sync(DAY)
    assert TimePayEvent.objects.filter(employee=anvar).count() == 4                        # kept
    assert not AttendanceSession.objects.filter(employee=anvar, source="TURNIKET").exists()


def test_a_mini_app_mark_and_the_turnstile_are_not_counted_twice(world, api):
    anvar = world["anvar"]
    AttendanceSession.objects.create(employee=anvar, work_date=DAY, clock_in_at=at(20, 10, 0), clock_out_at=at(20, 19, 0),
                                     source="TELEGRAM")
    api([row(1, 501, "Anvar", "Karimov", "IN", 10, 5), row(2, 501, "Anvar", "Karimov", "OUT", 19, 5)], EMPLOYEES)
    timepay.sync(DAY)
    rec = AttendanceRecord.objects.get(employee=anvar, work_date=DAY)
    assert rec.logged_min == 545 and rec.kind == "ON_TIME"                                 # 10:00–19:05, once


def test_api_errors_are_said_without_the_token(world, api):
    api([], [], fail=401)
    r = timepay.sync(DAY)
    assert r["ok"] is False and "401" in r["error"] and API_TOKEN not in json.dumps(r)
    line = AttendanceJournal.objects.get(event="timepay_sync")
    assert API_TOKEN not in json.dumps(line.detail)


def test_without_an_api_token_nothing_is_asked(world, monkeypatch):
    called = []
    monkeypatch.setattr(timepay, "urlopen", lambda *a, **k: called.append(a))
    assert timepay.sync(DAY) == {"ok": False, "day": "2026-11-20", "error": "TIMEPAY_API_TOKEN is empty"}
    assert called == [] and timepay.slot(at(20, 10, 0)) is None


# ------------------------------------------------------------------ webhook
HOOK = "/api/webhook/timepay"
EVENT = {"event_type": "check_in_out", "action": "IN", "local_date": "2026-11-20", "local_time": "2026-11-20 10:20:00",
         "branch_name": "Chilonzor", "source": "FACE_ID",
         "user": {"id": 501, "first_name": "Anvar", "last_name": "Karimov", "phone_number": "+998901112233"}}


def post(body, content_type="application/json", **headers):
    client = Client(HTTP_HOST="127.0.0.1", enforce_csrf_checks=True)                       # no session, CSRF on
    data = body if isinstance(body, (bytes, str)) else json.dumps(body)
    return client.post(HOOK, data=data, content_type=content_type, **headers)


def test_webhook_is_off_without_a_token(world):
    assert post(EVENT, HTTP_AUTHORIZATION="Bearer anything").status_code == 404
    assert not TimePayEvent.objects.exists()


def test_webhook_takes_only_the_right_token_and_always_answers_200(world, monkeypatch):
    monkeypatch.setenv("TIMEPAY_TOKEN", HOOK_TOKEN)
    for headers in ({}, {"HTTP_AUTHORIZATION": "Bearer wrong"}, {"HTTP_X_API_KEY": HOOK_TOKEN[:-1]},
                    {"HTTP_AUTHORIZATION": HOOK_TOKEN}):
        r = post(EVENT, **headers)
        assert r.status_code == 200 and r.json()["taken"] == 0
    assert not TimePayEvent.objects.exists()

    r = post(EVENT, HTTP_AUTHORIZATION=f"Bearer {HOOK_TOKEN}")
    assert r.status_code == 200 and r.json()["taken"] == 1
    s = AttendanceSession.objects.get(employee=world["anvar"])                              # matched by phone
    assert s.source == "TURNIKET" and s.clock_in_at == at(20, 10, 20)
    assert AttendanceRecord.objects.get(employee=world["anvar"]).kind == "LATE"
    assert post(EVENT, HTTP_AUTHORIZATION=f"Bearer {HOOK_TOKEN}").json()["taken"] == 0      # the same pass again

    out = {**EVENT, "action": "OUT", "local_time": "2026-11-20 19:00:00"}
    r = post([out, {"junk": True}], HTTP_X_API_KEY=HOOK_TOKEN)                               # a list, one unreadable
    assert r.status_code == 200 and r.json()["taken"] == 1
    assert AttendanceSession.objects.get(employee=world["anvar"]).clock_out_at == at(20, 19, 0)
    assert TimePayEvent.objects.filter(reason__startswith="payload").count() == 1           # unreadable: kept raw

    assert post("not json", HTTP_X_API_KEY=HOOK_TOKEN).status_code == 200
    assert post("a=b", content_type="application/x-www-form-urlencoded", HTTP_X_API_KEY=HOOK_TOKEN).status_code == 200
    client = Client(HTTP_HOST="127.0.0.1")
    assert client.get(HOOK, HTTP_X_API_KEY=HOOK_TOKEN).status_code == 200


def test_the_token_is_compared_in_constant_time(monkeypatch):
    seen = []
    real = timepay.hmac.compare_digest
    monkeypatch.setattr(timepay.hmac, "compare_digest", lambda a, b: seen.append((a, b)) or real(a, b))

    class Req:
        headers = {"Authorization": "Bearer abc"}
    assert timepay.token_ok(Req(), "abc") is True and seen == [(b"abc", b"abc")]
    assert timepay.token_ok(Req(), "") is False


# ------------------------------------------------------------------ status and the scheduler
def test_status_shows_whether_tokens_are_set_never_their_values(world, api, monkeypatch, clock):
    out = io.StringIO()
    call_command("timepay", "status", stdout=out)
    assert "TIMEPAY_API_TOKEN): set" in out.getvalue() and "Last pull: never" in out.getvalue()
    monkeypatch.setenv("TIMEPAY_TOKEN", HOOK_TOKEN)
    api(DAY_ROWS, EMPLOYEES)
    timepay.sync(DAY)
    out = io.StringIO()
    call_command("timepay", "status", stdout=out)
    text = out.getvalue()
    assert API_TOKEN not in text and HOOK_TOKEN not in text and "s" * 32 not in text
    assert "Webhook token (TIMEPAY_TOKEN): set" in text
    assert "Today (2026-11-20): 8 passes, 7 matched, 1 unmatched" in text
    assert "users 3: 2 matched, 1 unmatched" in text
    st = timepay.status()
    assert st["lastSync"]["ok"] is True and st["unmatched"] == 1
    users = io.StringIO()
    call_command("timepay", "users", "--unmatched", stdout=users)
    assert "timepay:503" in users.getvalue() and "Notanish Odam" in users.getvalue()


def test_sync_command_pulls_the_given_day(world, api):
    fake = api(DAY_ROWS, EMPLOYEES)
    out = io.StringIO()
    call_command("timepay", "sync", "--date", "2026-11-20", stdout=out)
    assert "✓ 2026-11-20: 10 rows" in out.getvalue() and "8 new" in out.getvalue()
    assert fake.calls[0][1]["date"] == "2026-11-20"


def test_the_scheduler_pulls_on_its_grid_once_per_slot(world, api, monkeypatch, clock):
    from hrapp.runtime import scheduler
    api(DAY_ROWS, EMPLOYEES)
    assert timepay.slot(at(20, 10, 0)) == "2026-11-20#60" and timepay.slot(at(20, 10, 5)) is None
    monkeypatch.setenv("TIMEPAY_SYNC_MINUTES", "15")
    assert timepay.slot(at(20, 10, 15)) == "2026-11-20#41" and timepay.slot(at(20, 10, 10)) is None
    monkeypatch.setenv("TIMEPAY_SYNC_MINUTES", "0")
    assert timepay.slot(at(20, 10, 0)) is None
    monkeypatch.delenv("TIMEPAY_SYNC_MINUTES")

    class Store:
        claimed: set = set()

        def claim_schedule(self, key, slot):
            if (key, slot) in self.claimed:
                return False
            self.claimed.add((key, slot))
            return True

        def using(self):
            import contextlib
            return contextlib.nullcontext("default")

    class Engine:
        store = Store()
    now = datetime(2026, 11, 20, 14, 10)
    line = scheduler.timepay_sync(Engine(), now)
    assert line and "2026-11-20 8 new" in line
    assert scheduler.timepay_sync(Engine(), now) is None                                    # the slot is taken
    assert scheduler.timepay_sync(Engine(), datetime(2026, 11, 20, 14, 11)) is None         # off the grid
    days = []
    monkeypatch.setattr(timepay, "sync", lambda d=None: days.append(d) or {"ok": True, "day": str(d), "new": 0, "days": 0})
    timepay.scheduled(datetime(2026, 11, 21, 0, 10))                                       # after midnight: yesterday too
    assert days == [date(2026, 11, 20), date(2026, 11, 21)]
