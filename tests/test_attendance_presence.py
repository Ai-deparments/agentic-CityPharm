"""Check-in with Telegram's live location (docs/attendance.md): staff never type a command. Before each person's own
start the bot writes to them privately with one button (✅ Keldim); they prove they are at work with a LIVE location
within their branch's radius; at their end time a 🏁 button. Only live locations count, only the sender's own, only
within the radius with an accuracy no worse than it; outside nothing is recorded; a mark keeps the branch, the distance
and the accuracy — never a position, in the marks, the journal or anywhere else. The fake clock and fake Telegram
updates of tests/test_attendance_checkin.py drive it."""

from __future__ import annotations

import json
import math
from datetime import datetime

import pytest
import yaml

from agentco import companyfile

from agentco.apps.staff.models import Employee
from agentco.runtime import clock
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.packages import search_path
from agentco.runtime.scheduler import run_due
from agentco.switch import read_company, write_company
from test_attendance_checkin import GROUP, PKG, marks, sent_to, user
from test_attendance_checkin import company as checkin_company
from test_attendance_checkin import now  # noqa: F401 (a fixture)
from test_roles import XODIM, employee, usual_roles

LOLA, NODIR = XODIM, 800009
CHILONZOR = {"id": "chilonzor", "name": "Chilonzor", "lat": 41.2856, "lon": 69.2034, "radius_m": 20}
YUNUSOBOD = {"id": "yunusobod", "name": "Yunusobod", "lat": 41.3640, "lon": 69.2870, "radius_m": 50}
MALL_A = {"id": "mall-a", "name": "Mall A", "lat": 41.3100, "lon": 69.2500, "radius_m": 50}
MALL_B = {"id": "mall-b", "name": "Mall B", "lat": 41.3100 + 8 / 111320, "lon": 69.2500, "radius_m": 50}   # 8 m north
NINE = {"start": "09:00", "end": "18:00", "days_off": ["sun"]}


@pytest.fixture(autouse=True)
def machine(tmp_path, monkeypatch):
    from agentco import service
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")


def setup(tmp_path, config=None, branches=(CHILONZOR, YUNUSOBOD), lola_branch="chilonzor", language=None, schedule=NINE):
    """Demo Burger with the usual roles, branches with positions, and Lola (Xodim, Chilonzor, 09:00–18:00) bound to
    her Telegram account on the staff list."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    gw, api, engine, folder, _ = checkin_company(tmp_path, config=config)
    usual_roles(folder)
    header, data = read_company(folder / "company.yaml")
    data["branches"] = [dict(b, active=True) for b in branches]
    write_company(folder / "company.yaml", header, data)
    lola = employee(engine, "Lola Saidova", LOLA, ["xodim"], branch=lola_branch, schedule=schedule)
    if language:
        with engine.store.using():
            engine.store.manager(Employee).set_language(lola, language)
    return gw, api, engine, folder


def near(place, north=0.0, east=0.0):
    """A point `north` / `east` metres from a branch's point."""
    return (place["lat"] + north / 111320.0,
            place["lon"] + east / (111320.0 * math.cos(math.radians(place["lat"]))))


def epoch(moment):
    """The company's local time as Telegram's Unix time."""
    zone = clock.company_tz()
    return int((moment.replace(tzinfo=zone) if zone else moment.astimezone()).timestamp())


def location(n, uid, point, at, accuracy=8.0, live=True, edited=False, chat=None, **extra):
    """An update with a location from `uid`: a live location's first message, or (edited) one of its updates."""
    place = {"latitude": point[0], "longitude": point[1]}
    if accuracy is not None:
        place["horizontal_accuracy"] = accuracy
    if live:
        place["live_period"] = 900
    msg = {"message_id": 50, "chat": chat or {"id": uid, "type": "private"}, "from": user(uid, "Lola"),
           "date": epoch(at), "location": place, **extra}
    if edited:
        msg["edit_date"] = epoch(at)
        return {"update_id": n, "edited_message": msg}
    return {"update_id": n, "message": msg}


def press(n, uid, data, chat=None):
    chat = chat or {"id": uid, "type": "private"}
    return {"update_id": n, "callback_query": {"id": f"cb{n}", "from": user(uid, "Lola"), "data": data,
                                               "message": {"message_id": 77, "chat": chat, "date": 1}}}


def to(gw, uid):
    """What the bot wrote in this person's private chat, in order."""
    return [p["text"] for p in sent_to(gw, uid)]


def buttons(gw, uid):
    return [[b["callback_data"] for b in row] for row in (sent_to(gw, uid)[-1].get("reply_markup") or {}).get("inline_keyboard", [])]


def ticks(engine, now, moment):
    now(moment)
    return [line for line in run_due(engine, moment) if PKG in line]


def go(gw, now, moment, *updates):
    now(moment)
    gw.handle_updates(list(updates), wait=True)


# ------------------------------------------------------------------ reminders

def test_reminders_come_at_the_right_minutes_once_and_not_after_check_in(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path)
    assert ticks(engine, now, datetime(2026, 10, 15, 7, 59)) == [] and not to(gw, LOLA)
    assert ticks(engine, now, datetime(2026, 10, 15, 8, 0)) == [f"package {PKG}: 1 private message(s) sent"]
    assert to(gw, LOLA) == ["⏰ Ish boshlanishiga 60 daqiqa (09:00).\nKelganingizda ✅ Keldim ni bosing."]
    assert buttons(gw, LOLA) == [["pkg:attendance-checkin:keldim"]]
    for minute in (1, 30, 54):
        assert ticks(engine, now, datetime(2026, 10, 15, 8, minute)) == []           # nothing new until 08:55
    ticks(engine, now, datetime(2026, 10, 15, 8, 55))
    assert to(gw, LOLA)[-1].startswith("⏰ Ish boshlanishiga 5 daqiqa (09:00).") and len(to(gw, LOLA)) == 2
    ticks(engine, now, datetime(2026, 10, 15, 8, 56))
    assert len(to(gw, LOLA)) == 2                                                     # once each
    rows = engine.store.query("SELECT what FROM checkin_notices WHERE telegram_user = %s ORDER BY what", (LOLA,))
    assert [r["what"] for r in rows] == ["in5", "in60"]
    # the next day she checks in at 08:40 with her live location: no 5-minute reminder then
    ticks(engine, now, datetime(2026, 10, 16, 8, 0))
    go(gw, now, datetime(2026, 10, 16, 8, 39), press(1, LOLA, "pkg:attendance-checkin:keldim"))
    go(gw, now, datetime(2026, 10, 16, 8, 40), location(2, LOLA, near(CHILONZOR, 5), datetime(2026, 10, 16, 8, 40)))
    assert to(gw, LOLA)[-1].startswith("✅ 08:40 · Chilonzor")
    before = len(to(gw, LOLA))
    ticks(engine, now, datetime(2026, 10, 16, 8, 55))
    assert len(to(gw, LOLA)) == before
    # a runtime that was away until 08:57 sends one reminder, with the minutes really left, not two
    ticks(engine, now, datetime(2026, 10, 17, 8, 57))
    assert to(gw, LOLA)[-1].startswith("⏰ Ish boshlanishiga 3 daqiqa (09:00).") and len(to(gw, LOLA)) == before + 1
    ticks(engine, now, datetime(2026, 10, 18, 8, 55))                                 # Sunday: her day off
    assert len(to(gw, LOLA)) == before + 1


def test_the_reminder_is_in_the_persons_own_language_and_only_for_the_staff_list(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path, language="ru")
    employee(engine, "Nodir", NODIR, ["xodim"], branch="chilonzor", schedule=NINE)       # never opened the bot
    real = gw.post

    def post(target, text, buttons=None):
        if str(target) == str(NODIR):
            from agentco.runtime.telegram import TelegramError
            raise TelegramError("sendMessage", "Forbidden: bot can't initiate conversation with a user", 403)
        return real(target, text, buttons)
    engine.hub.senders["main"] = post
    lines = ticks(engine, now, datetime(2026, 10, 15, 8, 0))
    assert lines == [f"package {PKG}: 1 private message(s) sent, 1 not delivered"]
    assert to(gw, LOLA) == ["⏰ До начала работы 60 мин (09:00).\nКогда придёте, нажмите ✅ Пришёл."]
    failed = engine.store.query("SELECT detail FROM audit WHERE agent = %s AND kind = 'tell_failed'", (f"package:{PKG}",))
    assert [json.loads(r["detail"]) for r in failed] == [{"to": str(NODIR), "front": "main",
                                                          "error": "Forbidden: bot can't initiate conversation with a user"}]
    app = engine.hub.apps[PKG]
    assert app.tell(900001, "salom") is False                                         # nobody the company knows
    assert json.loads(engine.store.query("SELECT detail FROM audit WHERE kind = 'tell_denied'")[0]["detail"]) == \
        {"to": "900001", "front": "main"}


# ------------------------------------------------------------------ the live location

def test_a_live_location_inside_the_radius_checks_in_and_keeps_no_position(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path)
    go(gw, now, datetime(2026, 10, 15, 8, 56), press(1, LOLA, "pkg:attendance-checkin:keldim"))
    assert to(gw, LOLA) == ["📍 Kelganingizni tasdiqlash uchun jonli joylashuvni ulashing:\n📎 → Joylashuv → Jonli "
                            "joylashuvni ulashish → 15 daqiqa.\nOddiy (bir martalik) joylashuv qabul qilinmaydi."]
    assert not marks(engine)
    at = datetime(2026, 10, 15, 8, 57)
    go(gw, now, at, location(2, LOLA, near(CHILONZOR, 12), at, accuracy=9.0))
    assert to(gw, LOLA)[-1] == "✅ 08:57 · Chilonzor\nJoylashuvni ulashishni to'xtatishingiz mumkin."
    (row,) = marks(engine)
    assert (row["kind"], row["branch"], row["source"], row["distance_m"], row["accuracy_m"], row["telegram_user"]) == \
        ("in", "Chilonzor", "location", 12, 9, LOLA)
    assert clock.local(row["at"]) == at and row["person"] == "Lola Saidova" and row["chat"] == str(LOLA)
    for n, minute in ((3, 58), (4, 59)):                                              # the rest of the live location
        go(gw, now, datetime(2026, 10, 15, 8, minute),
           location(n, LOLA, near(CHILONZOR, 3), datetime(2026, 10, 15, 8, minute), edited=True))
    assert len(to(gw, LOLA)) == 2 and len(marks(engine)) == 1                         # quiet, nothing more
    columns = {r["column_name"] for r in engine.store.query(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'checkin_marks' "
        "AND table_schema = current_schema()")}
    assert {"distance_m", "accuracy_m"} <= columns and not columns & {"lat", "lon", "latitude", "longitude"}
    journal = [r["payload"] for r in engine.store.query("SELECT payload::text AS payload FROM inbox ORDER BY id")]
    assert len(journal) == 2                                                           # the press and the first message
    assert not any("latitude" in p or "longitude" in p or "41.28" in p for p in journal)
    assert '"horizontal_accuracy": 9.0' in journal[1]                                  # the rest of it is kept as ever
    said = json.dumps(engine.store.query("SELECT agent, kind, detail FROM audit"), default=str)
    assert "41.28" not in said and "69.20" not in said                                 # nor in the audit
    assert book_day(engine)["people"][0]["check_in"] == "08:57"


def book_day(engine):
    return engine.connector_tools["attendance"]["attendance_day"]()


def test_outside_and_imprecise_positions_record_nothing_and_say_so_at_most_once_a_minute(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path)
    go(gw, now, datetime(2026, 10, 15, 8, 50), press(1, LOLA, "pkg:attendance-checkin:keldim"))
    at = datetime(2026, 10, 15, 8, 51)
    go(gw, now, at, location(2, LOLA, near(CHILONZOR, 1200), at))
    assert to(gw, LOLA)[-1] == "Siz Chilonzor filialidan 1,2 km uzoqdasiz — belgilanmadi."
    go(gw, now, datetime(2026, 10, 15, 8, 51, 30),
       location(3, LOLA, near(CHILONZOR, 900), datetime(2026, 10, 15, 8, 51, 30), edited=True))
    assert len(to(gw, LOLA)) == 2                                                     # within the minute: quiet
    at = datetime(2026, 10, 15, 8, 52, 1)
    go(gw, now, at, location(4, LOLA, near(CHILONZOR, 340), at, edited=True))
    assert to(gw, LOLA)[-1] == "Siz Chilonzor filialidan 340 m uzoqdasiz — belgilanmadi."
    at = datetime(2026, 10, 15, 8, 53, 2)                                              # inside, but ±45 m
    go(gw, now, at, location(5, LOLA, near(CHILONZOR, 6), at, accuracy=45.0, edited=True))
    assert to(gw, LOLA)[-1].startswith("📡 Joylashuv hali aniq emas (±45 m) — belgilanmadi.")
    at = datetime(2026, 10, 15, 8, 54, 3)                                              # no accuracy at all
    go(gw, now, at, location(6, LOLA, near(CHILONZOR, 2), at, accuracy=None, edited=True))
    assert to(gw, LOLA)[-1].startswith("📡 Telefon joylashuv aniqligini yubormadi")
    assert not marks(engine)                                                           # nothing recorded outside
    at = datetime(2026, 10, 15, 8, 55)                                                 # a better fix: 18 m, ±15
    go(gw, now, at, location(7, LOLA, near(CHILONZOR, east=18), at, accuracy=15.0, edited=True))
    assert to(gw, LOLA)[-1].startswith("✅ 08:55 · Chilonzor") and marks(engine)[0]["distance_m"] == 18


def test_a_one_time_or_forwarded_location_is_refused_and_another_persons_is_ignored(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path)
    at = datetime(2026, 10, 15, 8, 50)
    go(gw, now, at, location(1, LOLA, near(CHILONZOR), at, live=False))
    assert to(gw, LOLA) == ["Bu bir martalik joylashuv — u xaritadagi istalgan nuqta bo'lishi mumkin, shuning uchun "
                            "belgilanmadi. Jonli joylashuvni ulashing: 📎 → Joylashuv → Jonli joylashuvni ulashish."]
    go(gw, now, at, location(2, LOLA, near(CHILONZOR), at, forward_origin={"type": "user", "sender_user": user(7)}))
    assert to(gw, LOLA)[-1].startswith("Bu bir martalik joylashuv")
    go(gw, now, at, location(3, LOLA, near(CHILONZOR), at, live=False, edited=True))   # a live location that ended
    assert len(to(gw, LOLA)) == 2
    stranger = 900777                                                                  # no access: nothing for them
    go(gw, now, at, location(4, stranger, near(CHILONZOR), at))
    assert not any("✅" in t for t in to(gw, stranger))
    go(gw, now, at, location(5, LOLA, near(CHILONZOR), at, chat=GROUP))                # in a group: ignored
    assert not sent_to(gw, -1001)
    late = datetime(2026, 10, 15, 8, 40)                                               # delivered 10 minutes late
    go(gw, now, at, location(6, LOLA, near(CHILONZOR), late))
    assert not marks(engine) and len(to(gw, LOLA)) == 2
    with pytest.raises(Exception):                                                     # the table refuses a bad proof
        engine.store.execute("INSERT INTO checkin_marks (at, day, kind, telegram_user, chat, source, distance_m) "
                             "VALUES (now(), current_date, 'in', 1, '1', 'location', 5)")


def test_a_live_location_in_the_window_checks_in_without_a_press_and_late_minutes_are_told(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path)
    at = datetime(2026, 10, 15, 6, 30)                                                 # 2 h 30 before her start
    go(gw, now, at, location(1, LOLA, near(CHILONZOR), at))
    assert to(gw, LOLA) == ["Hozir ish vaqtingiz emas. Kelganingizni belgilash uchun ✅ Keldim ni bosing."]
    assert buttons(gw, LOLA) == [["pkg:attendance-checkin:keldim"]] and not marks(engine)
    at = datetime(2026, 10, 15, 9, 12)
    go(gw, now, at, location(2, LOLA, near(CHILONZOR, 4), at))
    assert to(gw, LOLA)[-1] == "✅ 09:12 · Chilonzor · 12 daq kechikish\nJoylashuvni ulashishni to'xtatishingiz mumkin."
    day = book_day(engine)["people"][0]
    assert (day["status"], day["late_minutes"]) == ("late", 12)
    go(gw, now, datetime(2026, 10, 15, 9, 30), press(3, LOLA, "pkg:attendance-checkin:keldim"))
    assert to(gw, LOLA)[-1] == "Lola Saidova, siz 09:12 da kelgansiz. Ketayotganingizda 🏁 Ketdim ni bosing."


def test_two_branches_at_the_same_distance_ask_which_one_with_a_button(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path, branches=(MALL_A, MALL_B), lola_branch=None)
    go(gw, now, datetime(2026, 10, 15, 8, 50), press(1, LOLA, "pkg:attendance-checkin:keldim"))
    at = datetime(2026, 10, 15, 8, 51)
    go(gw, now, at, location(2, LOLA, near(MALL_A, 4), at))                            # 4 m from A, 4 m from B
    assert to(gw, LOLA)[-1] == "Siz bir nechta filial yonidasiz. Qaysi birida ishlayapsiz?"
    assert buttons(gw, LOLA) == [["pkg:attendance-checkin:keldim:1"], ["pkg:attendance-checkin:keldim:2"]]
    names = [row[0]["text"] for row in sent_to(gw, LOLA)[-1]["reply_markup"]["inline_keyboard"]]
    assert sorted(names) == ["📍 Mall A", "📍 Mall B"] and not marks(engine)
    second = names[1].removeprefix("📍 ")
    go(gw, now, datetime(2026, 10, 15, 8, 52), press(3, LOLA, "pkg:attendance-checkin:keldim:2"))
    assert to(gw, LOLA)[-1].startswith(f"✅ 08:51 · {second}")                         # the time of the position
    assert marks(engine)[0]["branch"] == second
    # her own branch among them: that one, without a question
    gw2, api2, engine2, _ = setup(tmp_path / "own", branches=(MALL_A, MALL_B), lola_branch="mall-b")
    go(gw2, now, at, press(1, LOLA, "pkg:attendance-checkin:keldim"), location(2, LOLA, near(MALL_A, 4), at))
    assert to(gw2, LOLA)[-1].startswith("✅ 08:51 · Mall B")


# ------------------------------------------------------------------ the end of the day

def test_check_out_by_the_reminders_button_then_the_days_summary(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path, config={"daily_summary": True})
    at = datetime(2026, 10, 15, 9, 12)
    go(gw, now, at, press(1, LOLA, "pkg:attendance-checkin:keldim"), location(2, LOLA, near(CHILONZOR), at))
    ticks(engine, now, datetime(2026, 10, 15, 17, 59))
    assert not to(gw, LOLA)[-1].startswith("🏁")
    ticks(engine, now, datetime(2026, 10, 15, 18, 0))
    assert to(gw, LOLA)[-1] == "🏁 Ish vaqti tugadi (18:00). Ketayotganingizda 🏁 Ketdim ni bosing."
    assert buttons(gw, LOLA) == [["pkg:attendance-checkin:ketdim"]]
    ticks(engine, now, datetime(2026, 10, 15, 18, 3))                                  # no summary while still in
    assert not to(gw, LOLA)[-1].startswith("📋")
    go(gw, now, datetime(2026, 10, 15, 18, 4), press(3, LOLA, "pkg:attendance-checkin:ketdim"))
    assert to(gw, LOLA)[-1] == "🏁 Lola Saidova: ketdi 18:04 · bugun 8 soat 52 daq"      # the button alone
    assert [m["kind"] for m in marks(engine)] == ["in", "out"] and marks(engine)[1]["distance_m"] is None
    ticks(engine, now, datetime(2026, 10, 15, 18, 5))
    assert to(gw, LOLA)[-1] == "📋 Bugun: 09:12–18:04, 8 soat 52 daq (12 daq kechikish)"
    count = len(to(gw, LOLA))
    ticks(engine, now, datetime(2026, 10, 15, 18, 6))
    assert len(to(gw, LOLA)) == count                                                  # once


def test_a_night_shift_from_the_staff_list_is_reminded_checked_in_and_out_and_counted_on_its_first_day(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path, config={"daily_summary": True},
                                    schedule={"start": "22:00", "end": "06:00", "days_off": ["sun"]})
    ticks(engine, now, datetime(2026, 10, 15, 21, 0))
    assert to(gw, LOLA) == ["⏰ Ish boshlanishiga 60 daqiqa (22:00).\nKelganingizda ✅ Keldim ni bosing."]
    at = datetime(2026, 10, 15, 21, 58)
    go(gw, now, at, press(1, LOLA, "pkg:attendance-checkin:keldim"), location(2, LOLA, near(CHILONZOR, 5), at))
    assert to(gw, LOLA)[-1].startswith("✅ 21:58 · Chilonzor")
    ticks(engine, now, datetime(2026, 10, 16, 5, 59))
    assert not to(gw, LOLA)[-1].startswith("🏁")
    ticks(engine, now, datetime(2026, 10, 16, 6, 0))                                   # the next morning
    assert to(gw, LOLA)[-1] == "🏁 Ish vaqti tugadi (06:00). Ketayotganingizda 🏁 Ketdim ni bosing."
    go(gw, now, datetime(2026, 10, 16, 6, 3), press(3, LOLA, "pkg:attendance-checkin:ketdim"))
    assert to(gw, LOLA)[-1].startswith("🏁 Lola Saidova: ketdi 06:03")
    assert [(m["kind"], str(m["day"])) for m in marks(engine)] == [("in", "2026-10-15"), ("out", "2026-10-15")]
    ticks(engine, now, datetime(2026, 10, 16, 6, 4))
    assert to(gw, LOLA)[-1] == "📋 15.10: 21:58–16.10 06:03, 8 soat 5 daq"
    count = len(to(gw, LOLA))
    ticks(engine, now, datetime(2026, 10, 16, 21, 0))                                  # Friday's own shift: reminded again
    assert len(to(gw, LOLA)) == count + 1 and "(22:00)" in to(gw, LOLA)[-1]


def test_check_out_by_location_when_the_company_asks_for_it(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path, config={"verify_checkout": True})
    at = datetime(2026, 10, 15, 8, 55)
    go(gw, now, at, press(1, LOLA, "pkg:attendance-checkin:keldim"), location(2, LOLA, near(CHILONZOR), at))
    go(gw, now, datetime(2026, 10, 15, 18, 3), press(3, LOLA, "pkg:attendance-checkin:ketdim"))
    assert to(gw, LOLA)[-1].startswith("📍 Ketayotganingizni tasdiqlash uchun jonli joylashuvni ulashing")
    at = datetime(2026, 10, 15, 18, 4)
    go(gw, now, at, location(4, LOLA, near(CHILONZOR, 2), at))
    assert to(gw, LOLA)[-1] == "🏁 18:04 · Chilonzor · bugun 9 soat 9 daq\nJoylashuvni ulashishni to'xtatishingiz mumkin."
    assert [(m["kind"], m["source"]) for m in marks(engine)] == [("in", "location"), ("out", "location")]


# ------------------------------------------------------------------ the group, the fallback, the settings

def test_the_groups_button_sends_the_person_to_their_private_chat(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path)
    go(gw, now, datetime(2026, 10, 15, 8, 55), press(1, LOLA, "pkg:attendance-checkin:keldim", chat=GROUP))
    assert sent_to(gw, -1001)[-1]["text"] == ("📍 Lola Saidova, shaxsiy chatga qarang: kelganingizni o'sha yerda "
                                              "joylashuv bilan tasdiqlang.")
    assert to(gw, LOLA)[-1].startswith("📍 Kelganingizni tasdiqlash uchun") and not marks(engine)
    at = datetime(2026, 10, 15, 8, 56)                                                  # the session is open already
    go(gw, now, at, location(2, LOLA, near(CHILONZOR), at))
    assert to(gw, LOLA)[-1].startswith("✅ 08:56 · Chilonzor")
    go(gw, now, at, press(3, 900001, "pkg:attendance-checkin:keldim", chat=GROUP))       # someone the bot cannot write to
    assert "shaxsiy chatni oching" in sent_to(gw, -1001)[-1]["text"] and len(marks(engine)) == 1


def test_verify_none_and_branches_without_positions_keep_the_buttons_alone(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path, config={"verify": "none"})
    go(gw, now, datetime(2026, 10, 15, 8, 57), press(1, LOLA, "pkg:attendance-checkin:keldim"))
    assert to(gw, LOLA) == ["✅ Lola Saidova: keldi 08:57"] and marks(engine)[0]["source"] == "button"
    at = datetime(2026, 10, 15, 8, 58)
    go(gw, now, at, location(2, LOLA, near(CHILONZOR), at))
    assert to(gw, LOLA)[-1] == "Joylashuv kerak emas: tugmani bosing." and len(marks(engine)) == 1
    gw2, api2, engine2, folder2 = setup(tmp_path / "nopos", branches=({"id": "chilonzor", "name": "Chilonzor"},))
    go(gw2, now, datetime(2026, 10, 15, 8, 57), press(1, LOLA, "pkg:attendance-checkin:keldim"))
    assert to(gw2, LOLA) == ["✅ Lola Saidova: keldi 08:57"]                           # nothing to check against
    gw3, api3, engine3, folder3 = setup(tmp_path / "basement", config={"button_only": ["Chilonzor"]})
    go(gw3, now, datetime(2026, 10, 15, 8, 57), press(1, LOLA, "pkg:attendance-checkin:keldim"))
    assert to(gw3, LOLA) == ["✅ Lola Saidova: keldi 08:57"]


def test_the_persons_language_from_til_is_kept_on_the_staff_list_and_used_everywhere(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path)
    now(datetime(2026, 10, 15, 8, 0))
    gw.handle_updates([{"update_id": 1, "message": {"message_id": 5, "chat": {"id": LOLA, "type": "private"},
                                                    "from": user(LOLA, "Lola"), "text": "/til en"}}], wait=True)
    assert to(gw, LOLA) == ["Language: English. I will write to you in English from now on."]
    with engine.store.using():
        assert engine.store.manager(Employee).bound_to(LOLA)["language"] == "en"
    assert json.loads(engine.store.query("SELECT detail FROM audit WHERE kind = 'staff.language'")[0]["detail"])[
        "language"] == "en"
    ticks(engine, now, datetime(2026, 10, 15, 8, 0))
    assert to(gw, LOLA)[-1] == "⏰ Work starts in 60 min (09:00).\nPress ✅ Came when you arrive."
    at = datetime(2026, 10, 15, 8, 30)
    go(gw, now, at, press(2, LOLA, "pkg:attendance-checkin:keldim"), location(3, LOLA, near(CHILONZOR, 300), at))
    assert to(gw, LOLA)[-1] == "You are 300 m from Chilonzor — not marked."


def test_the_marks_table_of_the_first_version_loses_its_position_columns(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path)
    store = engine.store
    store.execute("DROP TABLE checkin_marks")
    store.migrate("""CREATE TABLE checkin_marks (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, at timestamptz NOT NULL,
      day date NOT NULL, kind text NOT NULL CONSTRAINT checkin_marks_kind CHECK (kind IN ('in', 'out')),
      telegram_user bigint NOT NULL, person text, display text NOT NULL DEFAULT '', chat text NOT NULL,
      front text NOT NULL DEFAULT 'main', branch text,
      source text NOT NULL CONSTRAINT checkin_marks_source CHECK (source IN ('button', 'command', 'agent')),
      lat double precision, lon double precision,
      CONSTRAINT checkin_marks_place CHECK ((lat IS NULL) = (lon IS NULL)));
      INSERT INTO checkin_marks (at, day, kind, telegram_user, chat, source, lat, lon)
      VALUES (now(), current_date, 'in', 5, '5', 'button', 41.3, 69.2);""")
    Engine(engine.org, ScriptedLLM([]), store, packages_path=search_path(), company_dir=folder)   # the package again
    assert not any(r["kind"] == "package_error" for r in store.audit_rows())
    columns = {r["column_name"] for r in store.query("SELECT column_name FROM information_schema.columns WHERE "
                                                     "table_name = 'checkin_marks' AND table_schema = current_schema()")}
    assert "lat" not in columns and "lon" not in columns and "distance_m" in columns
    assert len(marks(engine)) == 1                                                     # the marks themselves stay
    store.execute("INSERT INTO checkin_marks (at, day, kind, telegram_user, chat, source, distance_m, accuracy_m) "
                  "VALUES (now(), current_date, 'out', 5, '5', 'location', 3, 7)")
    Engine(engine.org, ScriptedLLM([]), store, packages_path=search_path(), company_dir=folder)   # and again: no change
    assert not any(r["kind"] == "package_error" for r in store.audit_rows())


def test_settings_that_cannot_be_read_are_noted(tmp_path, now):
    gw, api, engine, folder = setup(tmp_path, config={"verify": "gps", "session_minutes": 500,
                                                      "remind_before": [60, "soon"]})
    problems = engine.connector_tools["attendance"]["work_schedules"]()["problems"]
    assert any("verify 'gps'" in p for p in problems) and any("session_minutes" in p for p in problems)
    assert any("remind_before: 'soon'" in p for p in problems)
    data = companyfile.load(folder / "company.yaml")
    assert data["packages"][PKG]["config"]["verify"] == "gps"                          # nothing is rewritten


# ------------------------------------------------------------------ the kernel: who hears a location, and what is kept

def test_the_kernel_hands_a_location_only_to_people_who_may_use_the_bot_and_keeps_none(tmp_path, now):
    from agentco.runtime.api import FrontError
    from agentco.runtime.telegram import _journaled, _message_of
    gw, api, engine, folder = setup(tmp_path)
    roles_ = companyfile.load(folder / "company.yaml")["roles"]
    rekruter = next(r for r, v in roles_.items() if v["can_ask"] == ["hr.recruiter"])
    header, data = read_company(folder / "company.yaml")
    data["roles"][rekruter]["features"] = []                                           # a role without attendance
    write_company(folder / "company.yaml", header, data)
    employee(engine, "Malika", NODIR, [rekruter], branch="chilonzor", schedule=NINE)
    place = {"latitude": CHILONZOR["lat"], "longitude": CHILONZOR["lon"], "horizontal_accuracy": 5, "live_period": 900}
    now(datetime(2026, 10, 15, 8, 55))
    assert api.location("main", user(900001), None, "900001", place) is None           # nobody the company knows
    assert api.location("main", user(NODIR), api.person(telegram_id=NODIR), str(NODIR), place) is None   # no feature
    assert not marks(engine)
    seen = []
    engine.hub.apps[PKG].location()(lambda ctx: seen.append(ctx["location"]) or None)  # a second package's handler
    lola = api.person(telegram_id=LOLA)
    api.location("main", user(LOLA), lola, str(LOLA), {**place, "latitude": "x"})       # not a number: no position
    assert seen[-1]["latitude"] is None

    def broken(ctx):
        raise ValueError(f"cannot use {ctx['location']['latitude']}")
    engine.hub.locations.insert(0, engine.hub.locations[0]._replace(fn=broken))
    with pytest.raises(FrontError) as err:
        api.location("main", user(LOLA), lola, str(LOLA), place)
    assert err.value.code == "package_error"
    assert api.location("main", user(LOLA), lola, str(LOLA), place, edited=True) is None   # an update: quiet
    rows = engine.store.query("SELECT detail FROM audit WHERE kind = 'package.location_error'")
    assert [json.loads(r["detail"])["error"] for r in rows] == ["ValueError", "ValueError"]
    assert "41.28" not in json.dumps([r["detail"] for r in rows])
    update = {"update_id": 9, "message": {"chat": {"id": 1}, "location": dict(place), "venue": {"title": "Uy",
              "location": dict(place)}, "reply_to_message": {"location": dict(place)}}}
    kept = json.dumps(_journaled(update))
    assert "latitude" not in kept and "Uy" not in kept and "live_period" in kept
    assert update["message"]["location"]["latitude"] == CHILONZOR["lat"]                 # the original is untouched
    assert _message_of({"update_id": 1, "edited_message": {"chat": {"id": 1}, "text": "tuzatildi"}}) is None
    assert _message_of({"update_id": 1, "edited_message": {"chat": {"id": 1}, "location": place}})["edited"] is True
