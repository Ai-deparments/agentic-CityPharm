"""Working hours with a history (docs/staff.md → Working hours, docs/attendance.md): a change applies from a date — today,
a day ahead, or a past day as a correction — and every day is counted with the hours in force THAT day, so changing
someone's hours never rewrites their lateness. The company's default hours are versioned the same way. HR may also ask
the HR agent to change someone's hours: the change waits for a person's approval with the tool's own preview, and runs
once, recorded with the agent and the approval."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest
from django.core.management import call_command

from agentco.apps.pages.services.staff import Staff, StaffError
from agentco.apps.staff.models import Employee, EmployeeHours
from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.resolver import resolve
from agentco.runtime.api import CompanyAPI, FrontError
from agentco.runtime.connectors import load_python_tools
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig
from agentco.switch import read_company, write_company
from agentco.who import find_people
from test_attendance_checkin import now  # noqa: F401 (a fixture)
from test_attendance_presence import LOLA, setup, ticks, to
from test_auth import GOOD, Browser, site  # noqa: F401 (a fixture)
from test_permissions import HR, MARKET, OWNER
from test_staff import setup_company

MON, TUE, WED, THU, FRI = (date(2026, 10, d) for d in (12, 13, 14, 15, 16))
NINE_FIVE = {"start": "09:00", "end": "17:00", "days_off": ["sun"]}
TEN_SIX = {"start": "10:00", "end": "18:00", "days_off": ["sun"]}


def tools(engine):
    return engine.connector_tools["attendance"]


def book_of(engine):
    """The package's book behind the checkin connector (to make marks at a given moment)."""
    return tools(engine)["attendance_day"].__globals__["BOOK"]


def came(engine, moment, uid=LOLA):
    assert book_of(engine).record("in", uid, display="Lola", when=moment)["done"]


def left(engine, moment, uid=LOLA):
    assert book_of(engine).record("out", uid, display="Lola", when=moment)["done"]


def lola_on(engine, day):
    found = tools(engine)["attendance_day"](date=day.isoformat())
    return next(p for p in found["people"] if p["employee"] == "Lola Saidova")


def lola_id(engine):
    with engine.store.using():
        return engine.store.manager(Employee).filter(full_name="Lola Saidova").values_list("id", flat=True)[0]


def history(engine, employee_id):
    with engine.store.using():
        return engine.store.manager(EmployeeHours).history([employee_id]).get(employee_id, [])


def page_of(folder, engine):
    return Staff(folder, lambda: engine.store, MARKET)


# ------------------------------------------------------------------ the past keeps its hours

def test_lateness_already_counted_stays_when_the_hours_change(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path, schedule=NINE_FIVE)
    lola = lola_id(engine)
    now(datetime(2026, 10, 12, 9, 30))
    came(engine, datetime(2026, 10, 12, 9, 30))                        # Monday: 30 minutes late on 09:00–17:00
    left(engine, datetime(2026, 10, 12, 17, 0))
    assert (lola_on(engine, MON)["status"], lola_on(engine, MON)["late_minutes"]) == ("late", 30)

    now(datetime(2026, 10, 14, 12, 0))                                  # Wednesday: HR moves her to 10:00–18:00
    done = page_of(folder, engine).change({"id": lola, "schedule": TEN_SIX}, "en", by="web:hr")
    assert done["changed"] == ["schedule"] and done["employee"]["schedule"] == TEN_SIX
    assert done["hours"] == {"from": "2026-10-14", "before": NINE_FIVE, "after": TEN_SIX, "until": None, "recount": False}
    assert [(r["from"], r["hours"], r["changed_by"]) for r in history(engine, lola)] == [
        (date(2000, 1, 1), NINE_FIVE, "web"), (WED, TEN_SIX, "web:hr")]

    monday = lola_on(engine, MON)                                       # Monday is what it was
    assert (monday["status"], monday["late_minutes"], monday["shift_start"], monday["shift_end"]) == \
        ("late", 30, "09:00", "17:00")
    now(datetime(2026, 10, 15, 10, 20))
    came(engine, datetime(2026, 10, 15, 10, 20))                        # Thursday: counted from 10:00
    thursday = lola_on(engine, THU)
    assert (thursday["status"], thursday["late_minutes"], thursday["shift_start"]) == ("late", 20, "10:00")
    period = tools(engine)["attendance_period"](date_from="2026-10-12", date_to="2026-10-15", employee="Lola")
    (row,) = period["people"]
    assert (row["late_days"], row["late_minutes"], row["days_worked"]) == (2, 50, 2)
    schedules = {p["employee"]: p for p in tools(engine)["work_schedules"]()["people"]}
    assert schedules["Lola Saidova"]["start"] == "10:00" and schedules["Lola Saidova"]["since"] == "2026-10-14"
    assert schedules["Lola Saidova"]["own_hours"] is True and "changes" not in schedules["Lola Saidova"]


def test_a_change_ahead_holds_only_from_its_day_the_reminders_too(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path)                           # Lola: 09:00–18:00, Sundays off
    lola, page = lola_id(engine), page_of(tmp_path / "client-demo", engine)
    now(datetime(2026, 10, 15, 7, 0))
    later = {"start": "10:00", "end": "19:00", "days_off": ["sun"]}
    done = page.change({"id": lola, "schedule": later, "hours_from": "2026-10-19"}, "en")
    assert done["message"] == "Lola Saidova: saved. The new hours apply from 19.10.2026; the days before keep theirs."
    row = next(e for e in page.overview("en")["employees"] if e["id"] == lola)
    assert row["schedule"] == {"start": "09:00", "end": "18:00", "days_off": ["sun"]}         # today: as before
    assert row["hours_next"] == [{"from": "2026-10-19", "schedule": later, "by": "web"}]
    plans = {p["employee"]: p for p in tools(engine)["work_schedules"]()["people"]}
    assert plans["Lola Saidova"]["start"] == "09:00" and plans["Lola Saidova"]["changes"] == [
        {"from": "2026-10-19", "start": "10:00", "end": "19:00", "days_off": ["sun"], "own_hours": True}]

    ticks(engine, now, datetime(2026, 10, 16, 8, 0))                     # Friday: still 09:00
    assert to(gw, LOLA)[-1].startswith("⏰ Ish boshlanishiga 60 daqiqa (09:00).")
    before = len(to(gw, LOLA))
    ticks(engine, now, datetime(2026, 10, 19, 8, 0))                     # Monday: 10:00 now, nothing at 08:00
    assert len(to(gw, LOLA)) == before
    ticks(engine, now, datetime(2026, 10, 19, 9, 0))
    assert to(gw, LOLA)[-1].startswith("⏰ Ish boshlanishiga 60 daqiqa (10:00).")
    came(engine, datetime(2026, 10, 16, 9, 10))                         # Friday counted from 09:00 still
    now(datetime(2026, 10, 19, 10, 3))
    came(engine, datetime(2026, 10, 19, 10, 3))
    assert lola_on(engine, FRI)["late_minutes"] == 10 and lola_on(engine, date(2026, 10, 19))["status"] == "present"


def test_a_change_ahead_can_be_cancelled_and_one_that_changes_nothing_writes_nothing(tmp_path, now):
    page, folder, engine, gw, _ = setup_company(tmp_path)
    now(datetime(2026, 10, 15, 9, 0))
    aziz = page.add({"full_name": "Aziz Karimov", "branch": "chilonzor", "schedule": NINE_FIVE}, "en")["employee"]
    assert page.change({"id": aziz["id"], "schedule": NINE_FIVE}, "en")["changed"] == []           # the same: nothing
    assert len(history(engine, aziz["id"])) == 1
    page.change({"id": aziz["id"], "schedule": TEN_SIX, "hours_from": "2026-10-20"}, "en")
    with pytest.raises(StaffError) as err:
        page.hours_cancel({"id": aziz["id"], "from": "2026-10-15"}, "en")                # not ahead: never taken back
    assert err.value.code == "staff.hours_past"
    done = page.hours_cancel({"id": aziz["id"], "from": "2026-10-20"}, "en")
    assert done["message"] == "Aziz Karimov: the change of hours from 20.10.2026 is cancelled."
    assert done["employee"]["hours_next"] == [] and len(history(engine, aziz["id"])) == 1
    with pytest.raises(StaffError) as err:
        page.hours_cancel({"id": aziz["id"], "from": "2026-10-20"}, "en")
    assert err.value.code == "staff.hours_none"
    page.change({"id": aziz["id"], "schedule": TEN_SIX, "hours_from": "2026-10-20"}, "en")
    page.change({"id": aziz["id"], "schedule": NINE_FIVE, "hours_from": "2026-10-20"}, "en")   # back: the day's row goes
    assert len(history(engine, aziz["id"])) == 1
    for when in ("2026-08-13", "2027-10-17", "someday"):                                        # 63 days back; too far
        with pytest.raises(StaffError) as err:
            page.change({"id": aziz["id"], "schedule": TEN_SIX, "hours_from": when}, "en")
        assert err.value.code in ("staff.hours_from", "staff.date"), when
    with pytest.raises(Exception):                                     # the database keeps its own rules too
        engine.store.execute("INSERT INTO employee_hours (employee_id, valid_from, start_time, end_time, days_off, "
                             "changed_by) VALUES (%s, '2026-11-01', '09:00', '09:00', '[]', 'x')", (aziz["id"],))
    with pytest.raises(Exception):
        engine.store.execute("INSERT INTO employee_hours (employee_id, valid_from, start_time, end_time, days_off, "
                             "changed_by) VALUES (%s, '2026-11-01', '09:00', NULL, '[]', 'x')", (aziz["id"],))
    with pytest.raises(Exception):
        engine.store.execute("INSERT INTO employee_hours (employee_id, valid_from, start_time, end_time, days_off, "
                             "changed_by) VALUES (%s, '1999-12-31', '09:00', '18:00', '[\"holiday\"]', 'x')", (aziz["id"],))
    with pytest.raises(Exception):                                     # nobody with a history of hours is deleted
        engine.store.execute("DELETE FROM employees WHERE id = %s", (aziz["id"],))


def test_a_correction_dated_back_recounts_from_that_day_only(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path)                           # Lola: 09:00–18:00
    lola, page = lola_id(engine), page_of(tmp_path / "client-demo", engine)
    for day in (5, 12):                                                 # two Mondays at 09:30
        now(datetime(2026, 10, day, 9, 30))
        came(engine, datetime(2026, 10, day, 9, 30))
    now(datetime(2026, 10, 15, 12, 0))
    with pytest.raises(StaffError) as err:                              # at most 62 days back
        page.change({"id": lola, "schedule": TEN_SIX, "hours_from": "2026-08-13"}, "en")
    assert err.value.code == "staff.hours_from" and "62 days back" in str(err.value)
    half = {"start": "09:30", "end": "18:00", "days_off": ["sun"]}
    done = page.change({"id": lola, "schedule": half, "hours_from": "2026-10-12"}, "uz")
    assert done["hours"]["recount"] is True and "kechikishlar shu vaqt bo'yicha qayta hisoblanadi" in done["message"]
    assert lola_on(engine, date(2026, 10, 5))["late_minutes"] == 30     # before the correction: as it was
    assert (lola_on(engine, MON)["status"], lola_on(engine, MON)["late_minutes"]) == ("present", 0)


def test_the_company_default_hours_are_versioned_too(tmp_path, now):
    now(datetime(2026, 10, 12, 9, 30))
    gw, api, engine, folder = setup(tmp_path, schedule=None)            # Lola keeps the company's 09:00–18:00
    assert [(r["valid_from"], str(r["start_time"])) for r in engine.store.query(
        "SELECT valid_from, start_time FROM checkin_default_hours ORDER BY 1")] == [(date(2000, 1, 1), "09:00:00")]
    came(engine, datetime(2026, 10, 12, 9, 30))
    assert lola_on(engine, MON)["late_minutes"] == 30

    now(datetime(2026, 10, 14, 12, 0))                                  # Wednesday: the company starts at 10:00
    header, data = read_company(folder / "company.yaml")
    data["packages"]["attendance-checkin"]["config"]["default"] = {"start": "10:00", "end": "19:00", "days_off": ["sun"]}
    write_company(folder / "company.yaml", header, data)
    monday = lola_on(engine, MON)
    assert (monday["status"], monday["late_minutes"], monday["shift_start"]) == ("late", 30, "09:00")
    now(datetime(2026, 10, 15, 10, 20))
    came(engine, datetime(2026, 10, 15, 10, 20))
    assert (lola_on(engine, THU)["late_minutes"], lola_on(engine, THU)["shift_start"]) == (20, "10:00")
    rows = engine.store.query("SELECT valid_from, start_time FROM checkin_default_hours ORDER BY 1")
    assert [(r["valid_from"], str(r["start_time"])) for r in rows] == [(date(2000, 1, 1), "09:00:00"), (WED, "10:00:00")]
    assert tools(engine)["work_schedules"]()["default"]["start"] == "10:00"
    assert tools(engine)["work_schedules"]()["people"][0]["own_hours"] is False


def test_a_night_shift_keeps_its_own_hours_by_day(tmp_path, now):
    night = {"start": "22:00", "end": "06:00", "days_off": ["sun"]}
    gw, api, engine, folder = setup(tmp_path, schedule=night)
    lola = lola_id(engine)
    now(datetime(2026, 10, 12, 22, 10))
    came(engine, datetime(2026, 10, 12, 22, 10))
    now(datetime(2026, 10, 13, 6, 5))
    left(engine, datetime(2026, 10, 13, 6, 5))
    now(datetime(2026, 10, 14, 12, 0))
    page_of(tmp_path / "client-demo", engine).change(
        {"id": lola, "schedule": {"start": "20:00", "end": "04:00", "days_off": ["sun"]}}, "en")
    monday = lola_on(engine, MON)
    assert (monday["late_minutes"], monday["shift_start"], monday["shift_end"], monday["check_out"]) == \
        (10, "22:00", "2026-10-13 06:00", "2026-10-13 06:05")
    now(datetime(2026, 10, 15, 20, 10))
    came(engine, datetime(2026, 10, 15, 20, 10))
    thursday = lola_on(engine, THU)
    assert (thursday["late_minutes"], thursday["shift_start"], thursday["shift_end"]) == (10, "20:00", "2026-10-16 04:00")


def test_staff_migration_0003_copies_each_person_s_hours_into_their_history():
    store = Store()
    call_command("migrate", "staff", "0002", database=store.alias, verbosity=0)
    assert not store.query("SELECT 1 FROM pg_tables WHERE tablename = 'employee_hours' AND schemaname = current_schema()")
    store.execute("INSERT INTO employees (full_name, schedule) VALUES ('Aziz', %s::jsonb), ('Lola', NULL), "
                  "('Bobur', %s::jsonb), ('Odd', %s::jsonb)",
                  (json.dumps({"start": "09:00", "end": "18:00", "days_off": ["sun", "sat"]}),
                   json.dumps({"start": "22:00", "end": "06:00"}), json.dumps({"start": "25:00", "end": "06:00"})))
    call_command("migrate", "staff", database=store.alias, verbosity=0)
    rows = store.query("SELECT e.full_name, h.valid_from, h.start_time, h.end_time, h.days_off, h.changed_by "
                       "FROM employee_hours h JOIN employees e ON e.id = h.employee_id ORDER BY e.full_name")
    assert [(r["full_name"], r["valid_from"], str(r["start_time"]), str(r["end_time"]), sorted(r["days_off"]),
             r["changed_by"]) for r in rows] == [
        ("Aziz", date(2000, 1, 1), "09:00:00", "18:00:00", ["sat", "sun"], "migration 0003"),
        ("Bobur", date(2000, 1, 1), "22:00:00", "06:00:00", [], "migration 0003")]          # Lola: the company's;
    with store.using():                                                                  # Odd: unreadable, left out
        aziz = store.manager(Employee).get(full_name="Aziz").id
        assert store.manager(EmployeeHours).on(date(2026, 10, 15), [aziz]) == \
            {aziz: {"start": "09:00", "end": "18:00", "days_off": ["sat", "sun"]}}
    store.execute("UPDATE employees SET schedule = NULL")                                # read by nothing any more
    with store.using():
        store.manager(EmployeeHours).set(aziz, TEN_SIX, date(2026, 10, 1), "web:hr")
    call_command("migrate", "staff", "0002", database=store.alias, verbosity=0)          # back: today's hours again
    assert store.query("SELECT schedule FROM employees WHERE full_name = 'Aziz'")[0]["schedule"] == TEN_SIX
    call_command("migrate", "staff", database=store.alias, verbosity=0)
    store.close()


def test_names_are_matched_whole_first_then_by_the_start_of_each_word():
    people = [{"full_name": "Aziz Karimov"}, {"full_name": "Aziz Karimova"}, {"full_name": "Dilnoza O'g'iljonova"}]
    names = lambda said: [p["full_name"] for p in find_people(people, said)]                # noqa: E731
    assert names("aziz  karimov") == ["Aziz Karimov"]                   # the whole name: not also Karimova
    assert names("Aziz") == ["Aziz Karimov", "Aziz Karimova"] and names("karimova aziz") == ["Aziz Karimova"]
    assert names("aziz k") == ["Aziz Karimov", "Aziz Karimova"] and names("dilnoza ogiljonova") == ["Dilnoza O'g'iljonova"]
    assert names("Bobur") == [] and names("") == []


# ------------------------------------------------------------------ the HR agent asks; a person approves

def hr_company(tmp_path, script):
    """Demo Burger's Staff page, and its engine running the scripted model with the company folder (the staff list's
    connector bound to its database)."""
    page, folder, engine, gw, _ = setup_company(tmp_path)
    plan = resolve(load_catalog(MARKET), CompanyConfig(**read_company(folder / "company.yaml")[1]))
    org = json.loads(json.dumps(client_org(plan), default=str))
    running = Engine(org, ScriptedLLM(script), engine.store, company_dir=folder, packages_path=[])
    return page, folder, running, CompanyAPI(running, folder, owner_chat=str(OWNER)), plan


def test_the_hr_agent_changes_hours_only_once_a_person_approves_its_preview(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    ask = {"tool": "staff:set_work_hours", "input": {"employee": "aziz karimov", "start": "10:00", "end": "18:00"}}
    page, folder, engine, api, plan = hr_company(tmp_path, [ask, "Tasdiqqa yubordim."])
    aziz = page.add({"full_name": "Aziz Karimov", "position": "Sotuvchi", "branch": "chilonzor",
                     "schedule": NINE_FIVE}, "en")["employee"]
    hr = api.person(telegram_id=HR)
    turn = api.ask("main", "Aziz Karimovni 9-17 dan 10-18 ga o'tkaz", person=hr, agent="hr.head")
    assert turn.text == "Tasdiqqa yubordim."
    result = engine.llm.calls[-1]["messages"][-1]["content"][0]["content"]
    assert '"needs_approval"' in result and "do not call it again" in result
    (waiting,) = engine.store.pending_approvals()
    assert waiting["action"] == "staff:set_work_hours" and waiting["agent"] == "hr.head"
    assert waiting["reason"] == "Ish vaqti: Aziz Karimov (Chilonzor, Sotuvchi): 09:00–17:00 → 10:00–18:00, 15.10.2026 dan"
    call = json.loads(waiting["payload"])
    assert call["args"] == {"employee": "aziz karimov", "start": "10:00", "end": "18:00", "from_date": "2026-10-15"}
    assert len(history(engine, aziz["id"])) == 1                       # nothing changed yet

    now(datetime(2026, 10, 15, 16, 0))                                  # decided later that day: from the 15th
    with pytest.raises(FrontError):
        api.decide("main", hr, waiting["id"], True)                     # Aziz may ask HR, not decide its approvals
    owner = api.person(telegram_id=OWNER)
    out = api.decide("main", owner, waiting["id"], True)
    assert out == (f"#{waiting['id']} tasdiqlandi.\n✅ Bajarildi: Aziz Karimov ish vaqti 15.10.2026 dan: "
                   "10:00–18:00, dam: Ya.")
    rows = history(engine, aziz["id"])
    assert [(r["from"], r["hours"], r["changed_by"]) for r in rows] == [
        (date(2000, 1, 1), NINE_FIVE, "web"), (THU, TEN_SIX, f"agent:hr.head approval #{waiting['id']}")]
    with pytest.raises(FrontError) as again:                            # it runs once
        api.decide("main", owner, waiting["id"], True)
    assert again.value.code == "approval_missing"
    audit = [(r["agent"], json.loads(r["detail"])) for r in engine.store.query(
        "SELECT agent, detail FROM audit WHERE kind = 'staff.hours' ORDER BY id")]
    assert audit == [("hr.head", {"id": aziz["id"], "name": "Aziz Karimov", "from": "2026-10-15", "before": NINE_FIVE,
                                  "after": TEN_SIX, "until": None, "recount": False,
                                  "by": f"agent:hr.head approval #{waiting['id']}"})]
    listed = load_python_tools("registry", "tools.py", "real", MARKET, store=engine.store, company_dir=folder)
    assert listed["list_employees"]()["employees"][0]["hours"] == TEN_SIX


def test_a_change_whose_day_passed_before_it_was_approved_is_refused_a_past_correction_is_not(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    from_today = {"tool": "staff:set_work_hours", "input": {"employee": "Aziz Karimov", "start": "10:00", "end": "18:00"}}
    back = {"tool": "staff:set_work_hours", "input": {"employee": "Aziz Karimov", "start": "09:30", "end": "17:30",
                                                      "from_date": "2026-10-12"}}
    page, folder, engine, api, plan = hr_company(tmp_path, [from_today, "Yubordim.", back, "Yubordim."])
    aziz = page.add({"full_name": "Aziz Karimov", "position": "Sotuvchi", "branch": "chilonzor",
                     "schedule": NINE_FIVE}, "en")["employee"]
    hr = api.person(telegram_id=HR)
    api.ask("main", "Aziz Karimovni bugundan 10-18 ga o'tkaz", person=hr, agent="hr.head")
    api.ask("main", "Aziz Karimovning 12-oktabrdan beri vaqti 9:30-17:30 edi, tuzat", person=hr, agent="hr.head")
    today_change, correction = engine.store.pending_approvals()
    assert json.loads(today_change["payload"])["asked"] == "2026-10-15T11:00:00"    # when, on the company's clock
    assert "qayta hisoblanadi" not in today_change["reason"] and "qayta hisoblanadi" in correction["reason"]

    now(datetime(2026, 10, 16, 9, 0))                                   # approved the next day
    owner = api.person(telegram_id=OWNER)
    with engine.reading("en"):                                          # the outcome in the approver's language
        out = api.decide("main", owner, today_change["id"], True)
    assert out == (f"#{today_change['id']} approved.\n⚠️ #{today_change['id']} could not be done: this request is from "
                   "15.10.2026 and the change was to start on 15.10.2026, which has passed, so nothing was changed "
                   "(past lateness is not recounted). Ask again with the date you want.")
    assert len(history(engine, aziz["id"])) == 1                        # nothing changed: the 15th keeps 09:00–17:00
    assert engine.store.query("SELECT status FROM approvals WHERE id = %s", (today_change["id"],))[0]["status"] == "failed"

    out = api.decide("main", owner, correction["id"], True)             # meant for the past: runs, recounting
    assert out == (f"#{correction['id']} tasdiqlandi.\n✅ Bajarildi: Aziz Karimov ish vaqti 12.10.2026 dan: "
                   "09:30–17:30, dam: Ya.")
    assert [(r["from"], r["hours"]) for r in history(engine, aziz["id"])] == [
        (date(2000, 1, 1), NINE_FIVE), (MON, {"start": "09:30", "end": "17:30", "days_off": ["sun"]})]


def test_the_agent_is_told_who_answers_to_a_name_shared_by_two_and_nothing_waits(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    ask = {"tool": "staff:set_work_hours", "input": {"employee": "Aziz", "start": "10:00", "end": "18:00",
                                                     "from_date": "2026-10-20"}}
    page, folder, engine, api, plan = hr_company(tmp_path, [ask, "Qaysi Aziz?"])
    engine.masking = False                      # the candidates' names as the agent reads them (masked: test_masking)
    page.add({"full_name": "Aziz Karimov", "position": "Sotuvchi", "branch": "chilonzor"}, "en")
    page.add({"full_name": "Aziz Rahimov", "position": "Kassir", "branch": "yunusobod"}, "en")
    left = page.add({"full_name": "Aziz Eski", "branch": "chilonzor"}, "en")["employee"]
    page.leave({"id": left["id"]}, "en")                                # someone who left is never a candidate
    api.ask("main", "Azizni 10-18 qil", person=api.person(telegram_id=HR), agent="hr.head")
    result = json.loads(engine.llm.calls[-1]["messages"][-1]["content"][0]["content"])
    assert "nothing was changed" in result["error"] and result["candidates"] == [
        {"name": "Aziz Karimov", "branch": "Chilonzor", "position": "Sotuvchi"},
        {"name": "Aziz Rahimov", "branch": "Yunusobod", "position": "Kassir"}]
    assert engine.store.pending_approvals() == []
    tool = engine.connector_tools["staff"]["set_work_hours"]
    assert "Nobody working here" in tool(employee="Aziz Eski", start="10:00", end="18:00", dry_run=True)["error"]
    assert "HH:MM" in tool(employee="Aziz Karimov", start="9", end="17:00", dry_run=True)["error"]
    assert "the same time" in tool(employee="Aziz Karimov", start="09:00", end="09:00", dry_run=True)["error"]
    assert "from_date may be" in tool(employee="Aziz Karimov", start="10:00", end="18:00", from_date="2026-08-01",
                                      dry_run=True)["error"]
    seen = tool(employee="Aziz Karimov", start="22:00", end="06:00", days_off=["sat", "sun"], from_date="2026-10-01",
                dry_run=True)
    assert seen["preview"] == ("Ish vaqti: Aziz Karimov (Chilonzor, Sotuvchi): kompaniya ish vaqti → 22:00–06:00 "
                               "(ertasi kuni), dam: Sh, Ya, 01.10.2026 dan\n⚠️ Bu o'tgan sana: 01.10.2026 dan beri "
                               "kechikishlar yangi vaqt bo'yicha qayta hisoblanadi.")


def test_only_hr_agents_that_keep_the_staff_list_have_the_tool(tmp_path):
    ask = {"tool": "staff:set_work_hours", "input": {"employee": "Aziz Karimov", "start": "10:00", "end": "18:00"}}
    page, folder, engine, api, plan = hr_company(tmp_path, [ask, "Qila olmayman."])
    holders = sorted(a for a, ra in plan.agents.items() if "staff:set_work_hours" in ra.tools)
    assert holders == ["hr.head", "hr.onboarding", "hr.payroll"]
    assert "staff:list_employees" in plan.agents["leadership.coo"].tools
    engine.run("leadership.coo", "Aziz Karimovning ish vaqtini o'zgartir")
    result = engine.llm.calls[-1]["messages"][-1]["content"][0]["content"]
    assert "is not allowed for leadership.coo" in result and engine.store.pending_approvals() == []


# ------------------------------------------------------------------ the page: staff.manage, audited

def test_a_dated_change_on_the_page_is_audited_with_the_hours_and_the_day(site, now):  # noqa: F811
    from agentco.apps.accounts.services import Auth
    server, engine, _ = site
    now(datetime(2026, 10, 15, 9, 0))
    Auth(engine.store).accounts.create("admin", GOOD, roles=["admin"])
    b = Browser(server)
    assert b.call("POST", "/api/auth/login", {"login": "admin", "password": GOOD})[0] == 200
    status, body, _ = b.call("POST", "/api/staff/add?lang=en", {"full_name": "Aziz Karimov", "schedule": NINE_FIVE})
    assert status == 200
    aziz = body["employee"]["id"]
    status, body, _ = b.call("POST", "/api/staff/change?lang=en", {"id": aziz, "schedule": TEN_SIX,
                                                                   "hours_from": "2026-10-20"})
    assert status == 200 and body["employee"]["hours_next"] == [{"from": "2026-10-20", "schedule": TEN_SIX,
                                                                 "by": "web:admin"}]
    assert body["page"]["today"] == "2026-10-15" and body["page"]["hours_back_days"] == 62
    status, body, _ = b.call("POST", "/api/staff/change?lang=en", {"id": aziz, "schedule": TEN_SIX,
                                                                   "hours_from": "2026-06-01"})
    assert status == 400 and body["code"] == "staff.hours_from"
    assert b.call("POST", "/api/staff/hours_cancel?lang=en", {"id": aziz, "from": "2026-10-20"})[0] == 200
    rows = [(r["kind"], json.loads(r["detail"])) for r in
            engine.store.query("SELECT kind, detail FROM audit WHERE kind LIKE 'staff.%' ORDER BY id")]
    assert [k for k, _ in rows] == ["staff.added", "staff.hours", "staff.hours", "staff.hours"]
    assert rows[2][1] == {"id": aziz, "name": "Aziz Karimov", "from": "2026-10-20", "before": NINE_FIVE, "after": TEN_SIX,
                          "recount": False, "user": "admin", "ip": "127.0.0.1"}
    assert rows[3][1] == {"id": aziz, "name": "Aziz Karimov", "cancelled": "2026-10-20", "was": TEN_SIX,
                          "user": "admin", "ip": "127.0.0.1"}
