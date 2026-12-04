"""Attendance by check-in (docs/attendance.md): staff press ✅ / 🏁 under the bot's board in an approved group where the
company switched `attendance` on (or in a private chat), each press is a mark in the company's database made with the
company's clock, each person's own schedule makes it present / late / absent / off in code, the day is posted to the
group every evening, and HR's agents read it through the attendance contract as from Verifix.

The kernel hook it stands on: a package's chat command runs only through CompanyAPI, only where the company allows it
(an approved group with the feature on, a private chat of a person in `people:`), and is audited."""

from __future__ import annotations

import json
from datetime import date, datetime

import psycopg
import pytest
import yaml

from agentco import contracts
from agentco import groups as registry
from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime import clock
from agentco.runtime.api import CompanyAPI, FrontError
from agentco.runtime.connectors import load_python_tools
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.packages import PackageError, search_path
from agentco.runtime.scheduler import run_due
from agentco.runtime.store import Store
from agentco.runtime.telegram import TelegramGateway, _message_of
from agentco.schema import CompanyConfig
from test_auth import site  # noqa: F401 (a fixture)
from test_permissions import HR, MARKET, OWNER, PEOPLE

PKG = "attendance-checkin"
STRANGER = 900001                       # in the group, not in `people:`, not on the staff list
GROUP = {"id": -1001, "type": "supergroup", "title": "Ofis"}
OTHER = {"id": -2002, "type": "supergroup", "title": "HR jamoasi"}         # approved for HR, attendance off
WAITING = {"id": -3003, "type": "supergroup", "title": "Begona"}           # not approved
THURSDAY, SUNDAY = date(2026, 10, 15), date(2026, 10, 18)
STAFF = [
    {"name": "Aziz Karimov", "telegram_id": HR, "branch": "Chilonzor", "start": "08:00", "end": "17:00"},
    {"name": "Malika", "telegram_id": 7, "branch": "Chilonzor"},                                 # the default 09:00–18:00
    {"name": "Jasur", "telegram_id": 8, "branch": "Yunusobod", "days_off": ["sat", "sun"]},
    {"name": "Dilnoza", "telegram_id": 9, "leave": ["2026-10-14..2026-10-16"]},
    {"name": "Sardor"},                                                    # in `people:` with telegram_id 3: linked by name
    {"name": "Bobur", "telegram_id": 10, "start": "22:00", "end": "06:00"},                      # a night shift
    {"name": "Nodir", "telegram_id": 11, "start": "25:00"},                                      # cannot be read: noted
]


@pytest.fixture(autouse=True)
def machine(tmp_path, monkeypatch):
    from agentco import service
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")


@pytest.fixture()
def now(monkeypatch):
    """The company's clock, set by the test: now(datetime(...))."""
    current = [datetime(2026, 10, 15, 8, 0)]
    monkeypatch.setattr(clock, "company_now", lambda tz=None: current[0])

    def set_now(moment: datetime) -> None:
        current[0] = moment
    return set_now


def company(tmp_path, config=None, groups=None, mode="real", replies=("Javob",)):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["people"] = PEOPLE
    cfg["packages"] = {**(cfg.get("packages") or {}), PKG: {"config": {"staff": STAFF, "holidays": ["2026-10-20"],
                                                                      **(config or {})}}}
    cfg["connectors"] = {**(cfg.get("connectors") or {}), "attendance": {"use": "checkin", "mode": mode}}
    cfg["backup"] = {"enabled": False}
    cfg["groups"] = groups if groups is not None else [
        {"chat": "-1001", "title": "Ofis", "status": "approved", "department": "hr", "features": {"attendance": {"branch": "Chilonzor"}}},
        {"chat": "-2002", "title": "HR jamoasi", "status": "approved", "department": "hr"},
        {"chat": "-3003", "title": "Begona", "status": "pending", "features": {"attendance": True}}]
    folder = tmp_path / "client-demo"
    folder.mkdir(exist_ok=True)
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, ScriptedLLM(list(replies) * 20), Store(), packages_path=search_path(), company_dir=folder)
    api = CompanyAPI(engine, folder, owner_chat=str(OWNER))
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    gw.me, gw.sent = {"username": "demo_bot"}, []
    gw.call = lambda method, **p: gw.sent.append((method, p)) or {"message_id": len(gw.sent)}
    engine.hub.senders["main"] = gw.post
    return gw, api, engine, folder, plan


def user(uid, first="Aziz", last=""):
    return {"id": uid, "is_bot": False, "first_name": first, "last_name": last}


def say(gw, uid, text, chat=GROUP, first="Aziz"):
    return gw.route({"message_id": 9, "chat": chat, "from": user(uid, first), "text": text})


def press(n, uid, data, chat=GROUP, first="Aziz"):
    """A press on a button under the board the bot posted in `chat`."""
    return {"update_id": n, "callback_query": {"id": f"cb{n}", "from": user(uid, first), "data": data,
                                               "message": {"message_id": 77, "chat": chat, "date": 1}}}


def sent_to(gw, chat):
    return [p for m, p in gw.sent if m == "sendMessage" and str(p["chat_id"]) == str(chat)]


def marks(engine):
    return engine.store.query("SELECT * FROM checkin_marks ORDER BY id")


def book(engine):
    return engine.connector_tools["attendance"]


# ------------------------------------------------------------------ the kernel hook: only where the company allows it

def test_a_package_command_works_only_in_groups_with_its_feature_on_and_is_audited(tmp_path, now):
    gw, api, engine, folder, _ = company(tmp_path)
    assert say(gw, HR, "/davomat") is None                                  # sent by the front itself, with its buttons
    (board,) = sent_to(gw, -1001)
    assert "Keldim" in board["text"] and board["reply_parameters"]["message_id"] == 9
    buttons = [b for row in board["reply_markup"]["inline_keyboard"] for b in row]
    assert [b["callback_data"] for b in buttons] == ["pkg:attendance-checkin:keldim", "pkg:attendance-checkin:ketdim"]
    assert say(gw, HR, "/davomat", chat=OTHER) == "Bu buyruq bu guruhda yoqilmagan. Kompaniya uni Guruhlar sahifasida yoqadi."
    assert say(gw, HR, "/keldim", chat=OTHER).startswith("Bu buyruq bu guruhda yoqilmagan")
    assert say(gw, HR, "/davomat", chat=WAITING) is None and not sent_to(gw, -3003)[1:]   # pending: one "waits" notice only
    assert say(gw, HR, "/davomat@another_bot") is None and len(sent_to(gw, -1001)) == 1   # not for this bot
    assert not marks(engine) and not engine.llm.calls                       # nothing reached an agent either
    rows = engine.store.query("SELECT agent, kind, detail FROM audit WHERE kind LIKE 'package.%%' ORDER BY id")
    assert [r["kind"] for r in rows] == ["package.command"]
    assert json.loads(rows[0]["detail"]) == {"package": PKG, "command": "davomat", "chat": "-1001", "chat_kind": "group",
                                             "by": HR, "person": "Aziz", "button": False}
    assert rows[0]["agent"] == "front:main"
    api.fronts["main"] = {**api.fronts["main"], "access": "owner"}             # an owner-only bot vouches for nobody else
    with pytest.raises(FrontError) as refused:
        api.chat_command("main", "/keldim", user(HR), PEOPLE[3], "-1001", private=False)
    assert refused.value.code == "access" and not marks(engine)


def test_a_private_chat_works_for_people_in_people_only_and_only_while_the_package_allows_it(tmp_path, now):
    gw, api, engine, folder, _ = company(tmp_path)
    mine = {"id": HR, "type": "private"}
    assert say(gw, HR, "/davomat", chat=mine) is None
    assert "Keldim" in sent_to(gw, HR)[0]["text"] and "reply_parameters" not in sent_to(gw, HR)[0]
    stranger = {"id": STRANGER, "type": "private"}
    note = say(gw, STRANGER, "/keldim", chat=stranger)                     # the usual "your request reached the company"
    assert note is None or "Keldim" not in note
    assert not marks(engine)
    with pytest.raises(FrontError) as refused:                             # through CompanyAPI itself
        api.chat_command("main", "/keldim", user(STRANGER), None, str(STRANGER), private=True)
    assert refused.value.code == "private_off"
    data = yaml.safe_load((folder / "company.yaml").read_text())
    data["packages"][PKG]["config"]["private"] = False                      # read again: no restart
    (folder / "company.yaml").write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    assert say(gw, HR, "/keldim", chat=mine) is None
    assert sent_to(gw, HR)[-1]["text"] == "Davomat shaxsiy chatda yoqilmagan: uni guruhda belgilang."
    assert not marks(engine)


def test_the_kernel_keeps_the_fronts_commands_and_other_packages_buttons(tmp_path, now):
    gw, api, engine, folder, _ = company(tmp_path)
    app = engine.hub.apps[PKG]
    for taken in ("help", "approve", "til", "hr", "davomat"):              # a front's, a department, already a command
        with pytest.raises(PackageError):
            app.chat_command(taken)
    assert engine.hub.buttons(PKG, [[{"text": "x", "command": "help"}, {"text": "ok", "command": "keldim", "arg": "a b"},
                                     {"text": "In", "command": "checkin"}]]) == [
        [{"text": "In", "data": "pkg:attendance-checkin:checkin"}]]          # only its own commands, a clean argument
    forged = _message_of(press(1, HR, "pkg:knowledge:keldim"))             # a button claiming another package
    assert forged["text"] == "/keldim" and forged["package"] == "knowledge"
    assert gw.route(forged) is None and not marks(engine)


# ------------------------------------------------------------------ the presses

def test_presses_record_the_presser_with_the_company_clock_once(tmp_path, now):
    gw, api, engine, folder, _ = company(tmp_path)
    now(datetime(2026, 10, 15, 7, 57))
    gw.handle_updates([press(1, HR, "pkg:attendance-checkin:keldim")], wait=True)
    assert ("answerCallbackQuery", {"callback_query_id": "cb1"}) in gw.sent
    (said,) = sent_to(gw, -1001)
    assert said["text"] == "✅ Aziz Karimov: keldi 07:57" and "reply_parameters" not in said
    (row,) = marks(engine)
    assert (row["kind"], row["day"], row["telegram_user"], row["person"], row["branch"], row["source"], row["chat"]) == \
        ("in", THURSDAY, HR, "Aziz", "Chilonzor", "button", "-1001")
    assert clock.local(row["at"]) == datetime(2026, 10, 15, 7, 57) and row["at"].utcoffset() is not None
    now(datetime(2026, 10, 15, 8, 30))
    assert gw.route(_message_of(press(2, HR, "pkg:attendance-checkin:keldim"))) is None
    assert sent_to(gw, -1001)[-1]["text"] == "Aziz Karimov, siz 07:57 da kelgansiz. Ketayotganingizda 🏁 Ketdim ni bosing."
    assert len(marks(engine)) == 1                                          # no second check-in
    now(datetime(2026, 10, 15, 9, 12))                                     # Malika: 09:00 + 5 minutes of grace
    say(gw, 7, "/keldim", first="Malika")
    assert sent_to(gw, -1001)[-1]["text"] == "⏰ Malika: keldi 09:12 — 12 daq kechikdi"
    say(gw, STRANGER, "/checkin", first="Temur")                           # not in people:, not on the staff list
    assert sent_to(gw, -1001)[-1]["text"] == "⏰ Temur: keldi 09:12 — 12 daq kechikdi"     # the default schedule
    assert marks(engine)[-1]["telegram_user"] == STRANGER and marks(engine)[-1]["person"] is None
    assert marks(engine)[-1]["display"] == "Temur" and marks(engine)[-1]["source"] == "command"
    now(datetime(2026, 10, 15, 17, 5))
    gw.route(_message_of(press(3, HR, "pkg:attendance-checkin:ketdim")))
    assert sent_to(gw, -1001)[-1]["text"] == "🏁 Aziz Karimov: ketdi 17:05 · bugun 9 soat 8 daq"
    gw.route(_message_of(press(4, HR, "pkg:attendance-checkin:ketdim")))
    assert sent_to(gw, -1001)[-1]["text"] == "Aziz Karimov, siz 17:05 da ketgansiz."
    gw.route(_message_of(press(5, 8, "pkg:attendance-checkin:ketdim", first="Jasur")))
    assert sent_to(gw, -1001)[-1]["text"] == "Jasur, bugun kelganingiz belgilanmagan: avval ✅ Keldim ni bosing."
    assert [m["kind"] for m in marks(engine)] == ["in", "in", "in", "out"]


def test_a_person_reads_the_answer_in_their_own_language(tmp_path, now):
    people = [dict(p, language="ru") if p["telegram_id"] == HR else p for p in PEOPLE]
    gw, api, engine, folder, _ = company(tmp_path)
    data = yaml.safe_load((folder / "company.yaml").read_text())
    data["people"] = people
    (folder / "company.yaml").write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    now(datetime(2026, 10, 15, 8, 20))
    gw.handle_updates([press(1, HR, "pkg:attendance-checkin:keldim")], wait=True)
    assert sent_to(gw, -1001)[-1]["text"] == "⏰ Aziz Karimov: пришёл в 08:20 — опоздание 20 мин"


# ------------------------------------------------------------------ schedules → present, late, absent, off

def mark(engine, kind, uid, moment, now, first="X"):
    now(moment)
    return book_of(engine).record(kind, uid, display=first, chat="-1001")


def book_of(engine):
    """The package's own book (the one its buttons write with)."""
    import importlib.util
    path = MARKET / "packages" / PKG / "book.py"
    spec = importlib.util.spec_from_file_location("test_book", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Book(engine.store, engine.company_dir)


def test_each_persons_own_schedule_makes_the_day(tmp_path, now):
    gw, api, engine, folder, _ = company(tmp_path)
    mark(engine, "in", HR, datetime(2026, 10, 15, 8, 4), now)              # 08:00 + 5 grace: on time
    mark(engine, "in", 7, datetime(2026, 10, 15, 9, 24), now)              # Malika 24 minutes late
    mark(engine, "out", 7, datetime(2026, 10, 15, 13, 0), now)             # lunch …
    mark(engine, "in", 7, datetime(2026, 10, 15, 14, 0), now)              # … and back
    mark(engine, "in", 9, datetime(2026, 10, 15, 10, 0), now)              # Dilnoza came during her leave
    mark(engine, "in", 3, datetime(2026, 10, 15, 8, 59), now)              # Sardor: linked through people:
    mark(engine, "in", STRANGER, datetime(2026, 10, 15, 9, 30), now, first="Temur")
    mark(engine, "out", HR, datetime(2026, 10, 15, 17, 10), now)
    now(datetime(2026, 10, 15, 18, 0))
    day = book(engine)["attendance_day"]()
    assert contracts.check_answer("attendance", "attendance_day", day) == []
    who = {p["employee"]: p for p in day["people"]}
    assert who["Aziz Karimov"] | {} == {**who["Aziz Karimov"], "status": "present", "late_minutes": 0, "check_in": "08:04",
                                        "check_out": "17:10", "hours": 9.1, "shift_start": "08:00", "shift_end": "17:00"}
    assert (who["Malika"]["status"], who["Malika"]["late_minutes"], who["Malika"]["hours"], who["Malika"]["still_in"]) == \
        ("late", 24, 3.6, True)
    assert who["Jasur"]["status"] == "absent" and who["Jasur"]["check_in"] is None
    assert (who["Dilnoza"]["status"], who["Dilnoza"]["late_minutes"], who["Dilnoza"]["reason"]) == ("present", None, "leave")
    assert who["Sardor"]["status"] == "present"
    assert (who["Bobur"]["status"], who["Bobur"].get("shift_started")) == ("absent", False)          # starts at 22:00
    assert (who["Temur"]["status"], who["Temur"]["late_minutes"], who["Temur"]["listed"]) == ("late", 30, False)
    assert day["summary"] == {"present": 3, "late": 2, "absent": 3, "off": 0, "absent_shift_not_started": 1}
    assert [p["status"] for p in day["people"]][:2] == ["late", "late"]                 # the late first, as Verifix
    assert not any("telegram" in k or k == "account" for p in day["people"] for k in p)  # names and times only
    chilonzor = book(engine)["attendance_day"](branch="chilon")
    assert {p["employee"] for p in chilonzor["people"]} == {"Aziz Karimov", "Malika"}
    # a day off, a holiday, and the night shift that ends the next morning
    mark(engine, "in", 10, datetime(2026, 10, 15, 22, 3), now)
    mark(engine, "out", 10, datetime(2026, 10, 16, 6, 1), now)
    now(datetime(2026, 10, 16, 12, 0))
    bobur = next(p for p in book(engine)["attendance_day"](date="2026-10-15")["people"] if p["employee"] == "Bobur")
    assert (bobur["status"], bobur["check_in"], bobur["check_out"], bobur["hours"], bobur["late_minutes"]) == \
        ("present", "22:03", "2026-10-16 06:01", 7.97, 0)                   # 3 minutes: within the grace
    now(datetime(2026, 10, 20, 12, 0))
    holiday = book(engine)["attendance_day"](date="2026-10-20")
    assert {p["status"] for p in holiday["people"]} == {"off"} and holiday["people"][0]["reason"] == "holiday"
    sunday = {p["employee"]: p for p in book(engine)["attendance_day"](date="2026-10-18")["people"]}
    assert sunday["Jasur"]["reason"] == "day off" and sunday["Malika"]["status"] == "off"
    assert "has not come yet" in book(engine)["attendance_day"](date="2026-10-21")["error"]
    assert "YYYY-MM-DD" in book(engine)["attendance_day"](date="15.10.2026")["error"]


def test_a_period_adds_the_days_up_and_schedules_say_who_is_missing(tmp_path, now):
    gw, api, engine, folder, _ = company(tmp_path)
    for d, late in ((12, 0), (13, 17), (14, 9)):                            # Mon–Wed: Malika late twice
        mark(engine, "in", 7, datetime(2026, 10, d, 9, late), now)
        mark(engine, "out", 7, datetime(2026, 10, d, 18, 0), now)
    mark(engine, "in", STRANGER, datetime(2026, 10, 13, 9, 0), now, first="Temur")
    now(datetime(2026, 10, 15, 8, 0))
    period = book(engine)["attendance_period"](date_from="2026-10-12", date_to="2026-10-14")
    assert contracts.check_answer("attendance", "attendance_period", period) == []
    who = {p["employee"]: p for p in period["people"]}
    assert {k: who["Malika"][k] for k in ("days_scheduled", "days_worked", "late_days", "late_minutes", "absent_days",
                                          "off_days", "hours")} == \
        {"days_scheduled": 3, "days_worked": 3, "late_days": 2, "late_minutes": 26, "absent_days": 0, "off_days": 0, "hours": 26.57}
    assert (who["Jasur"]["absent_days"], who["Dilnoza"]["off_days"], who["Dilnoza"]["absent_days"]) == (3, 1, 2)
    assert who["Temur"]["listed"] is False and who["Temur"]["days_scheduled"] is None and who["Temur"]["days_worked"] == 1
    assert period["people"][0]["employee"] == "Malika"                        # most minutes late first
    only = book(engine)["attendance_period"](date_from="2026-10-12", date_to="2026-10-14", employee="mali")
    assert [p["employee"] for p in only["people"]] == ["Malika"]
    month = book(engine)["attendance_period"]()                               # default: the 1st of this month to today
    assert (month["date_from"], month["date_to"]) == ("2026-10-01", "2026-10-15")
    assert "at most 62 days" in book(engine)["attendance_period"](date_from="2026-01-01")["error"]
    plans = book(engine)["work_schedules"]()
    assert contracts.check_answer("attendance", "work_schedules", plans) == []
    rows = {p["employee"]: p for p in plans["people"]}
    assert rows["Jasur"]["days_off"] == ["sat", "sun"] and rows["Malika"] == {
        "employee": "Malika", "branch": "Chilonzor", "start": "09:00", "end": "18:00", "days_off": ["sun"], "leave": [],
        "linked": True, "own_hours": False}
    assert rows["Sardor"]["linked"] is True and rows["Dilnoza"]["leave"] == ["2026-10-14..2026-10-16"]
    assert plans["unlisted"] == [{"name": "Temur", "telegram_id": STRANGER, "last_mark": "2026-10-13 09:00"}]
    assert any("Nodir" in p for p in plans["problems"]) and plans["holidays"] == ["2026-10-20"]
    assert book(engine)["work_schedules"](branch="yunus")["people"][0]["employee"] == "Jasur"


# ------------------------------------------------------------------ the daily report

def test_the_report_is_posted_to_each_group_with_attendance_at_its_time(tmp_path, now):
    gw, api, engine, folder, _ = company(tmp_path)
    mark(engine, "in", HR, datetime(2026, 10, 15, 8, 2), now)
    mark(engine, "out", HR, datetime(2026, 10, 15, 17, 2), now)
    mark(engine, "in", 7, datetime(2026, 10, 15, 9, 41), now)
    now(datetime(2026, 10, 15, 19, 0))
    lines = list(run_due(engine, datetime(2026, 10, 15, 19, 0)))
    assert any("attendance report posted to 1 group(s)" in line for line in lines), lines
    (report,) = sent_to(gw, -1001)
    assert report["text"].splitlines()[:2] == ["📋 Davomat · 15.10.2026 · Chilonzor",
                                                "Keldi: 2 · kechikdi: 1 · kelmadi: 0 · dam olishda: 0"]
    assert "• Malika — 41 daq kechikdi · 09:41 · hali ishda" in report["text"]
    assert "• Aziz Karimov — 08:02–17:02 · 9 soat 0 daq" in report["text"]
    assert "Jasur" not in report["text"]                                     # Yunusobod: another branch's group
    assert not sent_to(gw, -2002) and not sent_to(gw, -3003)                 # attendance off, not approved
    assert not list(l for l in run_due(engine, datetime(2026, 10, 15, 19, 0)) if "attendance" in l)   # once
    whole = book_of(engine).report(THURSDAY, None, "en")                     # a group without a branch: everyone
    assert "❌ Absent\n• Jasur" in whole and "⏳ Shift not started yet\n• Bobur — from 22:00" in whole
    assert "🌴 Off: Dilnoza (leave)" in whole
    now(datetime(2026, 10, 18, 19, 0))                                      # Sunday: nobody expected, nobody came
    assert any("posted to 0 group(s)" in line for line in run_due(engine, datetime(2026, 10, 18, 19, 0)))
    assert len(sent_to(gw, -1001)) == 1


def test_a_package_posts_only_to_the_companys_approved_groups(tmp_path, now):
    gw, api, engine, folder, _ = company(tmp_path)
    app = engine.hub.apps[PKG]
    assert app.post("-1001", "salom") is True and sent_to(gw, -1001)[-1]["text"] == "salom"
    assert app.post("-3003", "x") is False and app.post("-777", "x") is False   # pending, unknown
    assert app.post("-1001", "x", front="hrbot") is False                       # not that bot's group
    kinds = [r["kind"] for r in engine.store.query("SELECT kind FROM audit WHERE agent = %s ORDER BY id", (f"package:{PKG}",))]
    assert kinds.count("posted") == 1 and kinds.count("post_denied") == 3
    assert "-1001" in engine._known_chats() and "-3003" not in engine._known_chats()   # agents' notify too
    assert [g["chat"] for g in app.groups("attendance")] == ["-1001"] and app.groups("attendance")[0]["settings"] == {
        "branch": "Chilonzor"}


def test_each_group_with_attendance_gets_its_own_menu(tmp_path, now):
    gw, api, engine, folder, _ = company(tmp_path)
    gw.register_commands()
    menus = {p["scope"]["chat_id"]: [c["command"] for c in p["commands"]]
             for m, p in gw.sent if m == "setMyCommands" and p.get("scope", {}).get("type") == "chat"}
    assert menus[-1001][:3] == ["davomat", "keldim", "ketdim"] and "hr" in menus[-1001]
    assert -2002 not in menus and -3003 not in menus


# ------------------------------------------------------------------ HR's agents, the contract, privacy

def test_hr_agents_answer_from_the_book_and_only_they_have_it(tmp_path, now):
    gw, api, engine, folder, plan = company(tmp_path)
    mark(engine, "in", 7, datetime(2026, 10, 15, 9, 24), now)
    now(datetime(2026, 10, 15, 12, 0))
    engine.llm = ScriptedLLM([{"tool": "attendance:attendance_day", "input": {}}, "Malika 24 daqiqa kechikdi."])
    engine.masking = False                      # the book's names as the agent reads them (masked: test_masking)
    assert engine.run("hr.head", "Bugun kim kechikdi?").text == "Malika 24 daqiqa kechikdi."
    seen = json.loads(engine.llm.calls[-1]["messages"][2]["content"][0]["content"])
    assert {p["employee"]: p["late_minutes"] for p in seen["people"] if p["status"] == "late"} == {"Malika": 24}
    have = {aid for aid, a in plan.agents.items() if any(t.startswith("attendance:") for t in a.tools)}
    assert have and {a.split(".")[0] for a in have} == {"hr"}
    assert {"attendance:attendance_day", "attendance:attendance_period", "attendance:work_schedules"} <= set(plan.agents["hr.head"].tools)
    assert plan.connectors["attendance"].data_policy["personal_data"] is True


def test_demo_mode_and_outside_the_running_company(tmp_path, now):
    gw, api, engine, folder, _ = company(tmp_path, mode="mock")
    answer = book(engine)["attendance_day"]()
    assert answer["demo"] is True and contracts.check_answer("attendance", "attendance_day", answer) == []
    base = MARKET / "packages" / PKG
    alone = load_python_tools("checkin", "tools.py", "real", MARKET, base=base)          # `agentco check`: no database
    assert alone["attendance_day"]()["unavailable"] is True


def test_the_marks_table_keeps_its_rules(tmp_path, now):
    gw, api, engine, folder, _ = company(tmp_path)
    names = {r["indexname"] for r in engine.store.query(
        "SELECT indexname FROM pg_indexes WHERE tablename = 'checkin_marks' AND schemaname = current_schema()")}
    assert {"checkin_marks_day_at", "checkin_marks_user_at"} <= names
    for bad in (("maybe", None, None), ("in", 2000, 5), ("in", 12, None), ("in", -1, 5)):
        with pytest.raises(psycopg.Error):
            engine.store.execute("INSERT INTO checkin_marks (at, day, kind, telegram_user, chat, source, distance_m, "
                                 "accuracy_m) VALUES (now(), current_date, %s, 1, '-1', 'location', %s, %s)", bad)
    assert {"checkin_notices_day"} <= {r["indexname"] for r in engine.store.query(
        "SELECT indexname FROM pg_indexes WHERE tablename = 'checkin_notices' AND schemaname = current_schema()")}
    Engine(engine.org, ScriptedLLM([]), engine.store, packages_path=search_path(), company_dir=folder)   # again: no error
    assert not any(r["kind"] == "package_error" for r in engine.store.audit_rows())
    mark(engine, "in", 7, datetime(2024, 9, 1, 9, 0), now)                  # older than keep_days (730)
    mark(engine, "in", 7, datetime(2026, 10, 15, 9, 0), now)
    assert book_of(engine).forget(date(2026, 10, 16)) == 1 and len(marks(engine)) == 1


# ------------------------------------------------------------------ groups: switching a feature

def test_a_groups_feature_is_switched_on_and_off_keeping_its_settings(tmp_path, now):
    gw, api, engine, folder, _ = company(tmp_path)
    done = registry.set_feature(folder, "-2002", "attendance", True, settings={"branch": "Yunusobod"})
    assert done["features"] == {"attendance": {"branch": "Yunusobod"}}
    assert registry.feature_on(done, "attendance") == {"branch": "Yunusobod"}
    off = registry.set_feature(folder, "-2002", "attendance", False)
    assert off["features"] == {"attendance": {"branch": "Yunusobod", "enabled": False}}
    assert registry.feature_on(off, "attendance") is None
    assert say(gw, HR, "/davomat", chat=OTHER).startswith("Bu buyruq")         # the running bot reads it at once
    registry.set_feature(folder, "-2002", "attendance", True)
    assert registry.feature_on(registry.find(registry.groups(folder), "-2002"), "attendance") == {"branch": "Yunusobod"}
    with pytest.raises(registry.GroupError):
        registry.set_feature(folder, "-9999", "attendance", True)
    with pytest.raises(registry.GroupError):
        registry.set_feature(folder, "-2002", "Bad Name", True)
    assert registry.feature_on({"features": {"attendance": True}}, "attendance") == {}
    assert registry.feature_on({"features": {"attendance": False}}, "attendance") is None


def test_the_groups_page_and_the_terminal_switch_attendance_on_and_off(tmp_path, capsys, now):
    from agentco import cli
    from agentco.apps.pages.services.groups import Groups, GroupsError
    gw, api, engine, folder, _ = company(tmp_path)
    page = Groups(folder, MARKET)
    view = page.overview("uz")
    assert view["features"] == [{"id": "attendance", "name": "Davomat", "package": PKG}]
    rows = {g["chat"]: g for g in view["groups"]}
    assert rows["-1001"]["features"] == {"attendance": True} and rows["-2002"]["features"] == {"attendance": False}
    done = page.feature({"chat": "-2002", "front": "main", "feature": "attendance", "on": True}, "en")
    assert done["message"] == "Attendance is on in «HR jamoasi»."
    assert {g["chat"]: g["features"] for g in page.overview("en")["groups"]}["-2002"] == {"attendance": True}
    for body, code in (({"chat": "-2002", "feature": "ghost", "on": True}, "groups.feature"),
                       ({"chat": "-3003", "feature": "attendance", "on": True}, "groups.feature_approve")):
        with pytest.raises(GroupsError) as err:
            page.feature(body, "en")
        assert err.value.code == code
    args = ["--company", str(folder)]
    assert cli.main(["groups", "feature", "-2002", "--feature", "attendance", "--branch", "Yunusobod"] + args) == 0
    assert registry.feature_on(registry.find(registry.groups(folder), "-2002"), "attendance") == {"branch": "Yunusobod"}
    capsys.readouterr()
    assert cli.main(["groups", "feature", "-1001", "--feature", "attendance", "--off"] + args) == 0
    assert "Attendance is off in «Ofis»." in capsys.readouterr().out
    off = registry.find(registry.groups(folder), "-1001")
    assert registry.feature_on(off, "attendance") is None and off["features"]["attendance"]["branch"] == "Chilonzor"   # kept
    assert cli.main(["groups", "feature", "-1001"] + args) == 1 and "--feature attendance" in capsys.readouterr().out
    assert cli.main(["groups"] + args) == 0
    listing = capsys.readouterr().out
    assert "attendance: on" in listing.split("(-2002)")[1].splitlines()[0] and "attendance: on" not in \
        listing.split("(-1001)")[1].splitlines()[0]


def test_only_people_managers_switch_a_feature_on_the_page_and_it_is_audited(site):  # noqa: F811
    from agentco.apps.accounts.services import Auth
    from agentco.apps.core.site import current
    from test_auth import GOOD, Browser
    server, engine, _ = site
    folder = current().company_dir
    data = yaml.safe_load((folder / "company.yaml").read_text())
    data["packages"] = {**(data.get("packages") or {}), PKG: True}
    (folder / "company.yaml").write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    registry.approve(folder, "-1001", "hr", title="Ofis")
    auth = Auth(engine.store)
    for name, role in (("egasi", "owner"), ("kuzatuvchi", "viewer")):
        auth.accounts.create(name, GOOD, roles=[role])
    browsers = {}
    for name in ("egasi", "kuzatuvchi"):
        browsers[name] = Browser(server)
        assert browsers[name].call("POST", "/api/auth/login", {"login": name, "password": GOOD})[0] == 200
    body = {"chat": "-1001", "front": "main", "feature": "attendance", "on": True}
    assert browsers["kuzatuvchi"].call("POST", "/api/groups/feature?lang=en", body)[0] == 403
    status, answer, _ = browsers["egasi"].call("POST", "/api/groups/feature?lang=en", body)
    assert status == 200 and answer["on"] is True and answer["page"]["groups"][0]["features"] == {"attendance": True}
    assert registry.feature_on(registry.find(registry.groups(folder), "-1001"), "attendance") == {}
    (row,) = engine.store.query("SELECT detail FROM audit WHERE kind = 'people.group_feature'")
    assert json.loads(row["detail"]) == {"chat": "-1001", "front": "main", "title": "Ofis", "feature": "attendance",
                                         "on": True, "user": "egasi", "ip": "127.0.0.1"}
