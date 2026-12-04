"""The company's own staff list (docs/staff.md): branches in company.yaml with a position and a radius, people in the
`employees` table with one Telegram account each — bound through a one-time link the bot accepts — imported from Excel
or CSV without ever reading a personal column, shown on the Staff page to staff.view and changed by staff.manage
(audited), and read by the HR and leadership agents through the `registry` connector without phones or accounts."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pytest
import yaml

from agentco import companyfile
from pydantic import ValidationError

from agentco import branches as places
from agentco import contracts
from agentco.apps.accounts.services import Auth
from agentco.apps.pages.services.staff import Staff, StaffError, personal_column, phone
from agentco.apps.staff.managers import token_hash
from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.envfile import write_env
from agentco.resolver import resolve
from agentco.runtime.connectors import load_python_tools, load_tools
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.telegram import TelegramGateway
from agentco.schema import Branch, CompanyConfig
from agentco.switch import read_company, write_company
from test_auth import GOOD, Browser, site  # noqa: F401 (a fixture)
from test_data import xlsx
from test_permissions import MARKET, OWNER, company

HEADER = "# Demo Burger — kept by hand"
STRANGER, SECOND = 700001, 700002


def setup_company(tmp_path, locations=("Chilonzor", "Yunusobod")):
    """Demo Burger (fast-food: HR, Procurement … installed) with two locations, its bot token, and the Staff page."""
    api, engine, plan = company(tmp_path)
    folder = api.company_dir
    header, data = read_company(folder / "company.yaml")
    data["company"]["locations"] = list(locations)
    write_company(folder / "company.yaml", [HEADER], data)
    write_env(folder / ".env", {"TELEGRAM_BOT_TOKEN": "main-token"})
    asked = []

    def telegram(token, method, **params):
        asked.append((token, method, params))
        return {"id": 42, "is_bot": True, "username": "demo_bot"} if method == "getMe" else True
    page = Staff(folder, lambda: engine.store, MARKET, telegram=telegram)
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    gw.me, gw.sent = {"username": "demo_bot"}, []
    gw.call = lambda method, **p: gw.sent.append((method, p)) or {"message_id": len(gw.sent)}
    return page, folder, engine, gw, asked


def start(gw, uid, payload, lang="en", username=None, first="Aziz"):
    return gw.route({"message_id": 9, "chat": {"id": uid, "type": "private"}, "text": f"/start {payload}",
                     "from": {"id": uid, "is_bot": False, "first_name": first, "username": username, "language_code": lang}})


def audit(engine, prefix="staff."):
    return [(r["kind"], json.loads(r["detail"])) for r in
            engine.store.query("SELECT kind, detail FROM audit WHERE kind LIKE %s ORDER BY id", (prefix + "%",))]


# ------------------------------------------------------------------ branches

def test_a_position_is_read_from_coordinates_or_a_maps_link_and_the_radius_is_bounded():
    for typed in ("41.2995, 69.2401", "41.2995 69.2401", "41.2995;69.2401", "geo:41.2995,69.2401",
                  "https://maps.google.com/?q=41.2995,69.2401",
                  "https://www.google.com/maps/search/?api=1&query=41.2995%2C69.2401",
                  "https://www.google.com/maps/@41.2995,69.2401,17z",
                  "https://www.google.com/maps/place/Chilonzor/@41.30,69.25,15z/data=!3m1!4b1!4m6!3m5!8m2!3d41.2995!4d69.2401",
                  "https://yandex.uz/maps/?ll=69.240100%2C41.299500&z=16",
                  "https://yandex.ru/maps/?pt=69.2401,41.2995&z=17&l=map",
                  "yandex.uz/maps/10335/tashkent/?ll=69.30%2C41.31&mode=whatshere&whatshere%5Bpoint%5D=69.2401%2C41.2995&z=17"):
        assert places.position(typed) == (41.2995, 69.2401), typed          # Yandex writes the longitude first
    assert places.position("") is None and places.position(None) is None
    for wrong, code in (("https://maps.app.goo.gl/AbCd123", "branch.short_link"),
                        ("https://yandex.uz/maps/-/CDqZ4K3n", "branch.short_link"),
                        ("Chilonzor 9-kvartal", "branch.position"), ("91, 69", "branch.position"),
                        ("41.2, 181", "branch.position"), ("0, 0", "branch.position"),
                        ("https://www.google.com/maps/place/Chilonzor", "branch.position"),
                        ("https://example.com/?q=41.2995,69.2401", "branch.position")):
        with pytest.raises(places.BranchError) as err:
            places.position(wrong)
        assert err.value.code == code, wrong
    assert places.radius(None) == 50 and places.radius("") == 50 and places.radius("75") == 75 and places.radius(10) == 10
    assert places.radius(1000) == 1000 and places.radius("120,4") == 120
    for wrong in (9, 1001, "-5", "far", float("nan")):
        with pytest.raises(places.BranchError) as err:
            places.radius(wrong)
        assert err.value.code == "branch.radius"
    with pytest.raises(ValidationError):
        Branch(id="a", name="A", radius_m=5)
    with pytest.raises(ValidationError):
        Branch(id="a", name="A", lat=41.3)                                       # a position needs both
    with pytest.raises(ValidationError):
        Branch(id="Bad Id", name="A")


def test_branches_live_in_company_yaml_and_the_old_locations_are_branches_without_a_position(tmp_path):
    page, folder, engine, gw, _ = setup_company(tmp_path)
    assert [(b["id"], b["name"], b["lat"], b["source"]) for b in places.branches(folder)] == [
        ("chilonzor", "Chilonzor", None, "locations"), ("yunusobod", "Yunusobod", None, "locations")]
    page.branch_change({"id": "chilonzor", "address": "Chilonzor 9-kvartal", "position": "41.2995, 69.2401",
                        "radius_m": 80}, "en")
    added = page.branch_add({"name": "Sergeli", "position": "https://yandex.uz/maps/?pt=69.22,41.22", "radius_m": ""}, "en")
    assert added["branch"]["id"] == "sergeli" and added["message"] == "Branch «Sergeli» added."
    header, data = read_company(folder / "company.yaml")
    assert header[0] == HEADER and data["company"]["locations"] == ["Chilonzor", "Yunusobod"]   # the copies keep working
    assert data["branches"] == [
        {"id": "chilonzor", "name": "Chilonzor", "address": "Chilonzor 9-kvartal", "lat": 41.2995, "lon": 69.2401,
         "radius_m": 80, "active": True},
        {"id": "sergeli", "name": "Sergeli", "address": "", "lat": 41.22, "lon": 69.22, "radius_m": 50, "active": True}]
    assert [b["id"] for b in places.branches(folder)] == ["chilonzor", "sergeli", "yunusobod"]   # listed once each
    for body, code in (({"name": "chilonzor"}, "branch.taken"), ({"name": " "}, "branch.name"),
                       ({"name": "Olmazor", "position": "https://maps.app.goo.gl/x"}, "branch.short_link"),
                       ({"name": "Olmazor", "radius_m": 5000}, "branch.radius")):
        with pytest.raises(StaffError) as err:
            page.branch_add(body, "en")
        assert err.value.code == code
    with pytest.raises(StaffError) as err:
        page.branch_remove({"id": "yunusobod"}, "uz")
    assert err.value.code == "branch.location" and "nofaol" in str(err.value)
    page.branch_change({"id": "sergeli", "active": False}, "en")
    assert places.find(places.branches(folder), "SERGELI")["active"] is False
    page.branch_remove({"id": "sergeli"}, "en")
    assert [b["id"] for b in places.branches(folder)] == ["chilonzor", "yunusobod"]
    cat = load_catalog(MARKET)
    data["branches"].append(dict(data["branches"][0]))                       # the same id twice: the plan refuses it
    plan = resolve(cat, CompanyConfig(**data))
    assert any("Branch 'chilonzor' is listed twice" in e for e in plan.errors)


# ------------------------------------------------------------------ people

def test_a_night_shift_ends_the_next_morning(tmp_path):
    page, folder, engine, gw, _ = setup_company(tmp_path)
    night = page.add({"full_name": "Bobur", "schedule": {"start": "22:00", "end": "06:00"}}, "en")["employee"]
    assert night["schedule"] == {"start": "22:00", "end": "06:00", "days_off": []}
    changed = page.change({"id": night["id"], "schedule": {"start": "20:00", "end": "08:00", "days_off": ["sat"]}}, "en")
    assert changed["employee"]["schedule"] == {"start": "20:00", "end": "08:00", "days_off": ["sat"]}


def test_people_are_added_checked_changed_and_marked_as_left_never_deleted(tmp_path):
    page, folder, engine, gw, _ = setup_company(tmp_path)
    done = page.add({"full_name": "  Aziz   Karimov ", "position": "Sotuvchi", "department": "hr", "branch": "chilonzor",
                     "phone": "90 123 45 67", "start_date": "01.03.2025",
                     "schedule": {"start": "09:00", "end": "18:00", "days_off": ["sun", "sat"]}}, "en")
    aziz = done["employee"]
    assert done["message"] == "Aziz Karimov is on the staff list."
    assert (aziz["full_name"], aziz["phone"], str(aziz["start_date"]), aziz["status"], aziz["roles"]) == \
        ("Aziz Karimov", "+998901234567", "2025-03-01", "active", [])
    assert aziz["schedule"] == {"start": "09:00", "end": "18:00", "days_off": ["sat", "sun"]}
    for body, code in (({"full_name": "aziz karimov", "phone": "+998 90 123-45-67"}, "staff.duplicate"),
                       ({"full_name": "Aziz Karimov", "branch": "chilonzor"}, "staff.duplicate"),
                       ({"full_name": ""}, "staff.name"), ({"full_name": "X", "department": "nowhere"}, "staff.department"),
                       ({"full_name": "X", "branch": "olmazor"}, "staff.branch"), ({"full_name": "X", "phone": "12-34"}, "staff.phone"),
                       ({"full_name": "X", "phone": "call me"}, "staff.phone"),
                       ({"full_name": "X", "start_date": "yesterday"}, "staff.date"),
                       ({"full_name": "X", "notes": "pasport AA1234567"}, "staff.personal"),
                       ({"full_name": "X", "notes": "JSHSHIR 31234567890123"}, "staff.personal"),
                       ({"full_name": "X", "schedule": {"start": "09:00", "end": "09:00"}}, "staff.schedule"),
                       ({"full_name": "X", "schedule": {"start": "09:00", "end": "18:00", "days_off": ["holiday"]}}, "staff.schedule")):
        with pytest.raises(StaffError) as err:
            page.add(body, "en")
        assert err.value.code == code, body
    assert page.add({"full_name": "Aziz Karimov", "branch": "yunusobod"}, "en")["employee"]["id"]   # another Aziz elsewhere
    changed = page.change({"id": aziz["id"], "position": "Katta sotuvchi", "phone": ""}, "uz")
    assert changed["changed"] == ["phone", "position"] and changed["message"] == "Aziz Karimov: saqlandi."
    assert changed["employee"]["phone"] is None and changed["employee"]["department"] == "hr"   # only what was sent
    with pytest.raises(StaffError) as err:
        page.change({"id": 999999, "position": "x"}, "en")
    assert err.value.code == "staff.missing" and err.value.status == 404
    left = page.leave({"id": aziz["id"]}, "en")
    assert left["employee"]["status"] == "left" and left["employee"]["end_date"] is not None
    with pytest.raises(StaffError) as err:
        page.leave({"id": aziz["id"]}, "en")
    assert err.value.code == "staff.is_left"
    view = page.overview("en")
    assert view["counts"]["total"] == 2 and view["counts"]["active"] == 1 and view["counts"]["left"] == 1   # still listed
    row = next(e for e in view["employees"] if e["id"] == aziz["id"])
    assert row["department_name"] == "HR" and row["branch_name"] == "Chilonzor" and "telegram_id" not in row
    assert view["counts"]["branches"] == {"yunusobod": 1} and view["agents"] == "real"      # the company's own list
    assert page.back({"id": aziz["id"]}, "en")["employee"]["end_date"] is None


def test_the_bots_language_for_a_person_is_set_on_the_page_and_checked(tmp_path):
    page, folder, engine, gw, _ = setup_company(tmp_path)
    aziz = page.add({"full_name": "Aziz Karimov", "branch": "chilonzor", "language": "ru"}, "en")["employee"]
    assert aziz["language"] == "ru"
    assert page.change({"id": aziz["id"], "language": ""}, "en")["employee"]["language"] is None   # the company's
    changed = page.change({"id": aziz["id"], "language": "uz"}, "en")
    assert changed["changed"] == ["language"] and changed["employee"]["language"] == "uz"
    assert next(e for e in page.overview("en")["employees"] if e["id"] == aziz["id"])["language"] == "uz"
    with pytest.raises(StaffError) as err:
        page.change({"id": aziz["id"], "language": "de"}, "en")
    assert err.value.code == "staff.language"
    with pytest.raises(Exception):                                          # the database refuses it itself too
        engine.store.execute("UPDATE employees SET language = 'de' WHERE id = %s", (aziz["id"],))


def test_the_database_keeps_the_list_s_rules_itself(tmp_path):
    page, folder, engine, gw, _ = setup_company(tmp_path)
    store = engine.store
    store.execute("INSERT INTO employees (full_name, telegram_id) VALUES ('Bir', 11)")
    for sql in ("INSERT INTO employees (full_name, telegram_id) VALUES ('Ikki', 11)",          # one account, one person
                "INSERT INTO employees (full_name, phone) VALUES ('Uch', '90 123')",
                "INSERT INTO employees (full_name, status, telegram_id) VALUES ('Tort', 'left', 12)",
                "INSERT INTO employees (full_name, invite_token_hash) VALUES ('Besh', repeat('a', 64))",
                "INSERT INTO employees (full_name, invite_token_hash, invite_expires) VALUES ('Olti', 'secret', now())",
                "INSERT INTO employees (full_name, start_date, end_date) VALUES ('Yetti', '2026-01-02', '2026-01-01')",
                "INSERT INTO employees (full_name, branch) VALUES ('Sakkiz', 'Not An Id')",
                "INSERT INTO employees (full_name, roles) VALUES ('Toqqiz', '{}')",
                "INSERT INTO employees (full_name) VALUES ('')"):
        with pytest.raises(Exception):
            store.execute(sql)


# ------------------------------------------------------------------ binding a Telegram account

def test_an_invite_binds_one_telegram_account_to_one_employee_and_gives_no_access(tmp_path):
    page, folder, engine, gw, asked = setup_company(tmp_path)
    aziz = page.add({"full_name": "Aziz Karimov", "branch": "chilonzor", "phone": "+998901234567"}, "en")["employee"]
    lola = page.add({"full_name": "Lola Saidova"}, "en")["employee"]
    invited = page.invite({"id": aziz["id"]}, "en")
    link = invited["link"]
    assert link.startswith("https://t.me/demo_bot?start=emp_") and len(link.split("emp_")[1]) >= 32
    assert asked[-1] == ("main-token", "getMe", {}) and invited["days"] == 7
    assert invited["message"] == "A link for Aziz Karimov, valid for 7 days. Send it to them now: it is shown only once."
    token = link.split("emp_")[1]
    row = engine.store.query("SELECT invite_token_hash, invite_expires FROM employees WHERE id = %s", (aziz["id"],))[0]
    assert row["invite_token_hash"] == token_hash(token) and token not in json.dumps(engine.store.query(
        "SELECT * FROM employees"), default=str)                               # only its hash is kept
    assert page.overview("en")["employees"][0]["invited"] is True

    said = start(gw, STRANGER, f"emp_{token}", lang="ru", username="aziz_k")
    assert said == "✅ Вы зарегистрированы как сотрудник Demo Burger: Aziz Karimov, Chilonzor."
    bound = engine.store.query("SELECT telegram_id, telegram_name, invite_token_hash FROM employees WHERE id = %s",
                               (aziz["id"],))[0]
    assert bound == {"telegram_id": STRANGER, "telegram_name": "Aziz (@aziz_k)", "invite_token_hash": None}
    assert start(gw, STRANGER, f"emp_{token}") == "You are already registered as Aziz Karimov."
    assert start(gw, SECOND, f"emp_{token}") == "This link is invalid, already used or expired. Ask HR for a new one."
    assert gw.route({"message_id": 10, "chat": {"id": STRANGER, "type": "private"}, "text": "salom",
                     "from": {"id": STRANGER, "is_bot": False, "first_name": "Aziz"}}) is not None   # a waiting note, no agent
    assert not engine.llm.calls                                                 # bound is not access to the agents

    second = page.invite({"id": lola["id"]}, "uz")["link"].split("emp_")[1]
    assert start(gw, STRANGER, f"emp_{second}", lang="uz") == \
        "Bu Telegram akkaunt boshqa xodimga ulangan. Xato bo'lsa, kadrlar bo'limidan uni uzishni so'rang."
    assert start(gw, SECOND, f"emp_{second}", lang="en", first="Lola").startswith("✅ You're now registered at Demo Burger "
                                                                                  "as Lola Saidova.")
    for body, code in (({"id": aziz["id"]}, "staff.bound"),):
        with pytest.raises(StaffError) as err:
            page.invite(body, "en")
        assert err.value.code == code
    assert page.unbind({"id": aziz["id"]}, "en")["employee"]["telegram_id"] is None       # a lost phone
    with pytest.raises(StaffError) as err:
        page.unbind({"id": aziz["id"]}, "en")
    assert err.value.code == "staff.not_bound"
    again = page.invite({"id": aziz["id"]}, "en")["link"].split("emp_")[1]
    engine.store.execute("UPDATE employees SET invite_expires = now() - interval '1 minute' WHERE id = %s", (aziz["id"],))
    assert start(gw, STRANGER, f"emp_{again}").startswith("This link is invalid")          # expired
    newer = page.invite({"id": aziz["id"]}, "en")["link"].split("emp_")[1]
    page.leave({"id": aziz["id"]}, "en")                                                   # left: the link stops working
    assert start(gw, STRANGER, f"emp_{newer}").startswith("This link is invalid")
    with pytest.raises(StaffError) as err:
        page.invite({"id": aziz["id"]}, "en")
    assert err.value.code == "staff.is_left"
    kinds = audit(engine)
    assert [k for k, _ in kinds] == ["staff.bound", "staff.bind_refused", "staff.bind_refused", "staff.bind_refused",
                                     "staff.bound", "staff.bind_refused", "staff.bind_refused"]
    assert kinds[0][1] == {"front": "main", "telegram_id": STRANGER, "employee": aziz["id"], "name": "Aziz Karimov"}
    assert [d["why"] for k, d in kinds if k == "staff.bind_refused"] == ["already", "bad", "taken", "bad", "bad"]
    every = json.dumps(engine.store.query("SELECT detail FROM audit"))
    assert token not in every and second not in every and "998901234567" not in every


def test_a_link_without_a_bot_is_never_made_and_the_old_invites_still_work(tmp_path):
    page, folder, engine, gw, _ = setup_company(tmp_path)
    aziz = page.add({"full_name": "Aziz Karimov"}, "en")["employee"]
    write_env(folder / ".env", {"TELEGRAM_BOT_TOKEN": ""})
    with pytest.raises(StaffError) as err:
        page.invite({"id": aziz["id"]}, "en")
    assert err.value.code == "staff.no_bot" and err.value.status == 503
    assert engine.store.query("SELECT invite_token_hash FROM employees")[0]["invite_token_hash"] is None
    code = engine.store.create_invite("Nodira", "Kassir", can_ask=["hr"])           # /invite's links: untouched
    said = start(gw, SECOND, code, first="Nodira")
    assert "Nodira" in said and any(p.get("name") == "Nodira" for p in companyfile.load(folder / "company.yaml")["people"])


# ------------------------------------------------------------------ importing a file

STAFF_CSV = """Xodimlar ro'yxati,,,,,,,,
№,F.I.Sh,Telefon,Lavozim,Bo'lim,Filial,Ishga kirgan sana,Tug'ilgan sana,Pasport raqami
1,Aziz Karimov,90 123 45 67,Katta sotuvchi,HR,Chilonzor,01.03.2025,12.05.1990,AA1234567
2,Dilnoza Rahimova,,Kassir,HR Departamenti,chilonzor,2024-09-10,01.01.1995,AB7654321
3,Jasur Toshmatov,+998 93 555 66 77,Omborchi,Ombor,Sergeli,15.01.2026,,
4,Jasur Toshmatov,+998935556677,Omborchi,Ombor,Sergeli,15.01.2026,,
5,,90 000 00 00,Qorovul,,,,,
6,Malika Yusupova,qo'ng'iroq qiling,Sotuvchi,Procurement,Yunusobod,kecha,,
Jami,,,,,,,,
"""


def test_an_import_guesses_the_columns_adds_and_updates_and_never_reads_personal_columns(tmp_path):
    page, folder, engine, gw, _ = setup_company(tmp_path)
    aziz = page.add({"full_name": "Aziz Karimov", "phone": "+998901234567", "position": "Sotuvchi"}, "en")["employee"]
    dilnoza = page.add({"full_name": "Dilnoza Rahimova", "branch": "chilonzor"}, "en")["employee"]
    kept = page.add({"full_name": "Bobur Aliyev", "branch": "yunusobod"}, "en")["employee"]
    body = STAFF_CSV.encode("utf-8")
    seen = page.import_preview("xodimlar.csv", body, None, None, None, "en")
    assert seen["header_row"] == 2 and seen["personal"] == ["Tug'ilgan sana", "Pasport raqami"]
    assert "Pasport raqami" not in seen["headers"] and "Tug'ilgan sana" not in seen["headers"]   # never offered
    assert seen["guess"] == {"phone": "Telefon", "position": "Lavozim", "department": "Bo'lim", "branch": "Filial",
                             "start_date": "Ishga kirgan sana", "full_name": "F.I.Sh"}
    assert all("AA1234567" not in json.dumps(r) and "1990" not in json.dumps(r) for r in seen["rows"])
    plan = seen["plan"]
    assert (plan["add"], plan["update"], plan["same"]) == (2, 2, 0)
    assert [(s["row"], s["why"]) for s in plan["skipped"]] == [(6, "the same person as row 5"), (7, "no name"),
                                                               (9, "a total line")]
    assert {(n["row"], n["what"]) for n in plan["notes"]} == {
        (5, "no department 'Ombor' here: left out"), (6, "no department 'Ombor' here: left out"),
        (8, "phone 'qo'ng'iroq qiling' unreadable: left out"), (8, "start date 'kecha' unreadable: left out")}
    assert plan["new_branches"] == ["Sergeli"] and [a["name"] for a in plan["adding"]] == ["Jasur Toshmatov", "Malika Yusupova"]
    assert {u["name"]: u["fields"] for u in plan["updating"]} == {
        "Aziz Karimov": ["branch", "department", "position", "start_date"],
        "Dilnoza Rahimova": ["department", "position", "start_date"]}
    assert engine.store.query("SELECT count(*) AS n FROM employees")[0]["n"] == 3          # a preview changes nothing
    assert "branches" not in read_company(folder / "company.yaml")[1]

    done = page.import_apply("xodimlar.csv", body, None, None, seen["columns"], "en")
    assert (done["added"], done["updated"], done["skipped"]) == (2, 2, 3) and done["new_branches"] == ["Sergeli"]
    assert done["message"] == "Imported: 2 added, 2 updated, 3 skipped."
    rows = {r["full_name"]: r for r in engine.store.query("SELECT * FROM employees")}
    assert set(rows) == {"Aziz Karimov", "Dilnoza Rahimova", "Bobur Aliyev", "Jasur Toshmatov", "Malika Yusupova"}
    assert rows["Aziz Karimov"]["id"] == aziz["id"] and rows["Aziz Karimov"]["position"] == "Katta sotuvchi"
    assert (rows["Aziz Karimov"]["department"], rows["Aziz Karimov"]["branch"]) == ("hr", "chilonzor")
    assert rows["Dilnoza Rahimova"]["id"] == dilnoza["id"] and str(rows["Dilnoza Rahimova"]["start_date"]) == "2024-09-10"
    assert rows["Bobur Aliyev"]["id"] == kept["id"]                                     # not in the file: never deleted
    assert (rows["Jasur Toshmatov"]["phone"], rows["Jasur Toshmatov"]["branch"]) == ("+998935556677", "sergeli")
    assert rows["Malika Yusupova"]["department"] == "taminot" and rows["Malika Yusupova"]["phone"] is None
    assert places.find(places.branches(folder), "Sergeli")["lat"] is None                # a new branch, no position yet
    dumped = json.dumps(engine.store.query("SELECT * FROM employees"), default=str)
    assert "AA1234567" not in dumped and "1990" not in dumped and "12.05" not in dumped
    again = page.import_preview("xodimlar.csv", body, None, None, seen["columns"], "en")["plan"]
    assert (again["add"], again["update"], again["same"]) == (0, 0, 4)                   # the same file again: nothing new


def test_an_excel_file_with_its_own_sheet_and_dates_and_the_import_s_guards(tmp_path, monkeypatch):
    page, folder, engine, gw, _ = setup_company(tmp_path)
    book = xlsx({"Eslatma": [["Bu varaq bo'sh emas"]],
                 "Xodimlar": [["ФИО", "Должность", "Филиал", "Дата приема", "Адрес"],
                              ["Olim Qodirov", "Kassir", "Yunusobod", 45931, "Chilonzor 1-1"],
                              ["Sevara Nazarova", "Kassir", "Yunusobod", 45200, None]]},
                date_cells={("Xodimlar", 1, 3), ("Xodimlar", 2, 3)})
    first = page.import_preview("staff.xlsx", book, None, None, None, "en")
    assert first["sheets"] == ["Eslatma", "Xodimlar"] and first["plan"] is None and first["code"] == "staff.import_name"
    seen = page.import_preview("staff.xlsx", book, "Xodimlar", None, None, "uz")
    assert seen["personal"] == ["Адрес"] and seen["guess"] == {"position": "Должность", "branch": "Филиал",
                                                                "start_date": "Дата приема", "full_name": "ФИО"}
    done = page.import_apply("staff.xlsx", book, "Xodimlar", None, None, "uz")
    assert done["added"] == 2 and done["message"] == "Yuklandi: 2 ta qo'shildi, 0 ta yangilandi, 0 ta o'tkazib yuborildi."
    olim = engine.store.query("SELECT * FROM employees WHERE full_name = 'Olim Qodirov'")[0]
    assert str(olim["start_date"]) == "2025-10-01" and olim["branch"] == "yunusobod"

    for name, data, sheet, columns, code in (
            ("staff.txt", b"F.I.Sh\nAziz", None, None, "staff.import_type"),
            ("../staff.csv", b"F.I.Sh\nAziz", None, None, "staff.import_type"),
            ("staff.xlsx", b"not a zip", None, None, "file.bad"),
            ("staff.xlsx", book, "Yo'q", None, "staff.import_sheet"),
            ("staff.xlsx", book, "Xodimlar", {"full_name": "ФИО", "notes": "x", "position": "Адрес"}, "staff.import_personal"),
            ("staff.xlsx", book, "Xodimlar", {"full_name": "ФИО", "position": "ФИО"}, "staff.import_twice"),
            ("staff.xlsx", book, "Xodimlar", {"full_name": "Ism"}, "staff.import_column"),
            ("staff.xlsx", book, "Xodimlar", {"position": "Должность"}, "staff.import_name")):
        with pytest.raises(StaffError) as err:
            page.import_apply(name, data, sheet, None, columns, "en")
        assert err.value.code == code, (name, code)
    monkeypatch.setattr("agentco.apps.pages.services.staff.IMPORT_MB", 0)
    with pytest.raises(StaffError) as err:
        page.import_preview("staff.xlsx", book, None, None, None, "en")
    assert err.value.code == "staff.too_big" and err.value.status == 413
    monkeypatch.setattr("agentco.apps.pages.services.staff.IMPORT_MB", 10)
    monkeypatch.setattr("agentco.apps.pages.services.staff.IMPORT_MAX", 1)
    with pytest.raises(StaffError) as err:
        page.import_apply("staff.xlsx", book, "Xodimlar", None, None, "en")
    assert err.value.code == "staff.import_many"
    assert all(personal_column(c) for c in ("Tugʻilgan sana", "Pasport", "Passport №", "JSHSHIR", "ПИНФЛ", "Oylik maosh",
                                            "Зарплата", "Yashash manzili", "Home address", "Photo", "Jinsi"))
    assert not any(personal_column(c) for c in ("F.I.Sh", "Telefon", "Lavozim", "Filial", "Ishga kirgan sana", "Bo'lim"))
    assert phone("901234567") == "+998901234567" and phone(998901234567.0) == "+998901234567" and phone(None) is None


# ------------------------------------------------------------------ the page's API

def test_only_staff_viewers_see_the_list_managers_change_it_and_every_change_is_audited(site, monkeypatch):  # noqa: F811
    server, engine, _ = site
    auth = Auth(engine.store)
    for name, role in (("egasi", "owner"), ("admin", "admin"), ("kuzatuvchi", "viewer")):
        auth.accounts.create(name, GOOD, roles=[role])
    from agentco.apps.core.site import current
    folder = current().company_dir
    write_env(folder / ".env", {"TELEGRAM_BOT_TOKEN": "main-token"})
    monkeypatch.setattr("agentco.runtime.telegram.tg_call",
                        lambda token, method, **p: {"username": "demo_bot"} if method == "getMe" else True)
    seen = {}
    for name in ("kuzatuvchi", "admin", "egasi"):
        b = Browser(server)
        assert b.call("POST", "/api/auth/login", {"login": name, "password": GOOD})[0] == 200
        seen[name] = (b, b.call("GET", "/api/staff?lang=en"))
    assert seen["kuzatuvchi"][1][0] == 403 and seen["admin"][1][0] == 200 and seen["egasi"][1][0] == 200
    me = seen["admin"][0].call("GET", "/api/auth/me")[1]
    assert {"staff.view", "staff.manage"} <= set(me["permissions"])                     # admins have both (staff.0001)
    viewer, admin = seen["kuzatuvchi"][0], seen["admin"][0]
    assert viewer.call("POST", "/api/staff/add?lang=en", {"full_name": "Aziz Karimov"})[0] == 403
    assert admin.call("POST", "/api/staff/add?lang=en", {"full_name": "Aziz Karimov"}, csrf=False)[0] == 403   # no CSRF
    assert admin.call("POST", "/api/staff/add?lang=en", raw=b"full_name=Aziz", ctype="application/x-www-form-urlencoded")[0] == 415
    status, body, _ = admin.call("POST", "/api/staff/add?lang=en", {"full_name": "Aziz Karimov", "phone": "901234567",
                                                                    "branch": "nowhere"})
    assert status == 400 and body["code"] == "staff.branch"
    status, body, _ = admin.call("POST", "/api/staff/branches/add?lang=en", {"name": "Chilonzor", "position": "41.2995, 69.2401"})
    assert status == 200 and body["page"]["branches"][0]["lat"] == 41.2995
    status, body, _ = admin.call("POST", "/api/staff/add?lang=en", {"full_name": "Aziz Karimov", "phone": "901234567",
                                                                    "branch": "chilonzor"})
    assert status == 200 and body["page"]["counts"]["active"] == 1 and body["page"]["employees"][0]["phone"] == "+998901234567"
    aziz = body["employee"]["id"]
    status, body, _ = admin.call("POST", "/api/staff/invite?lang=en", {"id": aziz})
    assert status == 200 and body["link"].startswith("https://t.me/demo_bot?start=emp_")
    link = body["link"]
    csv = "F.I.Sh,Lavozim,Filial\nLola Saidova,Kassir,Chilonzor\n".encode()
    status, body, _ = admin.call("POST", "/api/staff/import/preview?lang=en&name=x.csv", raw=csv, ctype="text/csv")
    assert status == 200 and body["plan"]["add"] == 1 and body["guess"]["full_name"] == "F.I.Sh"
    cols = json.dumps({"full_name": "F.I.Sh", "position": "Lavozim", "branch": "Filial"})
    from urllib.parse import quote
    status, body, _ = admin.call("POST", f"/api/staff/import/apply?lang=en&name=x.csv&columns={quote(cols)}", raw=csv,
                                 ctype="text/csv")
    assert status == 200 and body["added"] == 1 and body["page"]["counts"]["active"] == 2
    assert admin.call("POST", "/api/staff/import/apply?lang=en&name=x.csv&columns=%5B%5D", raw=csv, ctype="text/csv")[0] == 400
    assert admin.call("POST", "/api/staff/leave?lang=en", {"id": aziz})[0] == 200
    assert admin.call("POST", "/api/staff/remove?lang=en", {"id": aziz})[0] == 404       # nobody is deleted
    assert admin.call("GET", "/api/staff/add?lang=en")[0] == 404
    assert viewer.call("POST", "/api/staff/import/preview?lang=en&name=x.csv", raw=csv, ctype="text/csv")[0] == 403
    rows = [(r["kind"], json.loads(r["detail"])) for r in
            engine.store.query("SELECT kind, detail FROM audit WHERE kind LIKE 'staff.%' ORDER BY id")]
    assert [k for k, _ in rows] == ["staff.branch_added", "staff.added", "staff.invited", "staff.imported", "staff.left"]
    assert rows[1][1] == {"id": aziz, "name": "Aziz Karimov", "branch": "chilonzor", "user": "admin", "ip": "127.0.0.1"}
    assert rows[3][1]["added"] == 1 and rows[3][1]["file"] == "x.csv"
    everything = json.dumps(rows)
    assert "901234567" not in everything and link.split("emp_")[1] not in everything and "Lola" not in everything


# ------------------------------------------------------------------ what the agents read

def test_the_registry_answers_the_staff_contract_without_phones_or_accounts(tmp_path):
    demo = load_python_tools("registry", "tools.py", "mock", MARKET)
    for tool in ("list_employees", "branches"):
        answer = demo[tool]()
        assert answer["demo"] is True and contracts.check_answer("staff", tool, answer) == []
    page, folder, engine, gw, _ = setup_company(tmp_path)
    page.branch_change({"id": "chilonzor", "position": "41.2995, 69.2401", "address": "Chilonzor 9"}, "en")
    aziz = page.add({"full_name": "Aziz Karimov", "position": "Sotuvchi", "department": "hr", "branch": "chilonzor",
                     "phone": "+998901234567", "start_date": "2025-03-01"}, "en")["employee"]
    page.add({"full_name": "Lola Saidova", "position": "Kassir", "department": "taminot", "branch": "yunusobod"}, "en")
    gone = page.add({"full_name": "Eski Xodim", "branch": "chilonzor", "phone": "+998935556677"}, "en")["employee"]
    page.leave({"id": gone["id"]}, "en")
    engine.store.execute("UPDATE employees SET telegram_id = 555, telegram_name = 'Aziz (@aziz_k)' WHERE id = %s", (aziz["id"],))
    tools = load_python_tools("registry", "tools.py", "real", MARKET, store=engine.store, company_dir=folder)
    everyone = tools["list_employees"]()
    assert contracts.check_answer("staff", "list_employees", everyone) == []
    assert [e["name"] for e in everyone["employees"]] == ["Aziz Karimov", "Lola Saidova"] and everyone["total"] == 2
    assert everyone["employees"][0] == {"name": "Aziz Karimov", "position": "Sotuvchi", "department": "HR Departamenti",
                                        "branch": "Chilonzor", "start_date": "2025-03-01", "end_date": None,
                                        "status": "active", "telegram_bound": True, "has_phone": True,
                                        "hours": None, "hours_next": None}          # the company's hours
    assert everyone["counts"] == {"branches": [{"branch": "Chilonzor", "employees": 1}, {"branch": "Yunusobod", "employees": 1}],
                                  "departments": [{"department": "HR Departamenti", "employees": 1},
                                                  {"department": "Ta'minot Departamenti", "employees": 1}]}
    said = json.dumps([tools["list_employees"](status="all"), tools["branches"]()])
    assert "998" not in said and "555" not in said and "aziz_k" not in said and "phone\": \"" not in said
    assert [e["name"] for e in tools["list_employees"](branch="chilonzor", status="all")["employees"]] == \
        ["Aziz Karimov", "Eski Xodim"]
    assert [e["name"] for e in tools["list_employees"](department="Procurement")["employees"]] == ["Lola Saidova"]
    assert [e["name"] for e in tools["list_employees"](query="kassir")["employees"]] == ["Lola Saidova"]
    assert tools["list_employees"](status="left")["employees"][0]["end_date"] is not None
    assert tools["list_employees"](branch="Olmazor")["error"] == "No branch 'Olmazor'"
    assert "error" in tools["list_employees"](department="nowhere") and "error" in tools["list_employees"](status="maybe")
    places_said = tools["branches"]()
    assert contracts.check_answer("staff", "branches", places_said) == []
    assert places_said["branches"][0] == {"id": "chilonzor", "name": "Chilonzor", "address": "Chilonzor 9", "has_position": True,
                                          "radius_m": 50, "active": True, "employees": 1}
    outside = load_python_tools("registry", "tools.py", "real", MARKET)          # `agentco check`: no database there
    assert outside["list_employees"]()["unavailable"] is True


def test_hr_and_leadership_agents_ask_the_staff_list_real_unless_the_company_chose_demo(tmp_path):
    page, folder, engine, gw, _ = setup_company(tmp_path)
    plan = resolve(load_catalog(MARKET), CompanyConfig(**read_company(folder / "company.yaml")[1]))
    assert plan.ok, plan.errors
    for agent in ("hr.head", "hr.analyst", "leadership.coo", "leadership.ceo"):
        if agent in plan.agents:
            assert {"staff:list_employees", "staff:branches"} <= set(plan.agents[agent].tools), agent
    assert all("staff:list_employees" not in a.tools for a in plan.agents.values() if a.id.startswith("hr.recruiter"))
    staff = plan.connectors["staff"]
    assert (staff.connector, staff.mode) == ("registry", "real")       # the only system, the company's own data: real
    page.add({"full_name": "Aziz Karimov", "branch": "chilonzor"}, "en")
    real = load_tools(staff.__dict__, MARKET, store=engine.store, company_dir=folder)
    assert real["list_employees"]()["employees"][0]["name"] == "Aziz Karimov"
    org = json.loads(json.dumps(client_org(plan), default=str))
    running = Engine(org, ScriptedLLM(["OK"]), engine.store, company_dir=folder, packages_path=[])   # the engine binds it
    assert running.connector_tools["staff"]["list_employees"]()["employees"][0]["branch"] == "Chilonzor"
    assert page.overview("en")["agents"] == "real"
    header, data = read_company(folder / "company.yaml")
    data.setdefault("connectors", {})["staff"] = {"use": "registry", "mode": "mock"}      # a company that asks for demo staff
    assert resolve(load_catalog(MARKET), CompanyConfig(**data)).connectors["staff"].mode == "mock"
    write_company(folder / "company.yaml", header, data)
    assert page.overview("en")["agents"] == "demo"


def test_invite_expiry_is_seven_days(tmp_path):
    page, folder, engine, gw, _ = setup_company(tmp_path)
    aziz = page.add({"full_name": "Aziz Karimov"}, "en")["employee"]
    page.invite({"id": aziz["id"]}, "en")
    row = engine.store.query("SELECT invite_expires - now() AS left FROM employees")[0]["left"]
    assert timedelta(days=6, hours=23) < row <= timedelta(days=7)
