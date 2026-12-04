"""Roles the owner makes (docs/permissions.md → Roles): company.yaml `roles:` — whom a role's holders may ask (or nobody),
which approvals they decide, which features apply to them — held through the staff list (employees.roles) and/or
`people:` (roles: [...]). A person's rights are the union, computed in code (agentco/roles.py effective, through
CompanyAPI.person) and enforced there and in the engine: someone whose roles reach no agent ("Xodim") is refused by every
agent with a short note of what they can use, and still checks in. The attendance package expects at work the staff
list's people who hold a role with `attendance`. The Roles page changes roles (people.manage), the Staff page gives them
(staff.manage), both audited. The staff list's own connector answers real data unless company.yaml says otherwise."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest
import yaml
from pydantic import ValidationError

from agentco import roles
from agentco.apps.accounts.services import Auth
from agentco.apps.staff.models import Employee
from agentco.catalog import load_catalog
from agentco.resolver import resolve
from agentco.runtime.api import FrontError
from agentco.schema import CompanyConfig
from agentco.switch import add as switch_add
from agentco.switch import read_company, write_company
from test_attendance_checkin import book, marks
from test_attendance_checkin import company as checkin_company
from test_attendance_checkin import now  # noqa: F401 (a fixture)
from test_auth import GOOD, Browser, site  # noqa: F401 (a fixture)
from test_permissions import HR, MARKET, OWNER, PEOPLE, company

HEADER = "# Demo Burger — kept by hand"
XODIM, REKRUTER, RAHBAR = 800001, 800002, 800003          # Telegram accounts of people known only through the staff list


@pytest.fixture(autouse=True)
def machine(tmp_path, monkeypatch):
    from agentco import service
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")


def employee(engine, name, telegram_id=None, roles_=(), branch=None, schedule=None, left=False):
    """Someone on the staff list (the Staff page's table), bound to a Telegram account when `telegram_id` is given."""
    with engine.store.using():
        people = engine.store.manager(Employee)
        row = people.add({"full_name": name, "roles": list(roles_), "branch": branch, "schedule": schedule})
        if telegram_id:
            people.filter(id=row["id"]).update(telegram_id=telegram_id, telegram_name=name)
        if left:
            people.leave(row["id"], date(2026, 10, 1))
    return row["id"]


def usual_roles(folder):
    """Xodim (no agents, attendance), Rekruter (the recruiter, attendance), Rahbar (everyone, every approval)."""
    roles.save(folder, None, {"name": {"en": "Employee", "uz": "Xodim"}, "can_ask": [], "features": ["attendance"]})
    roles.save(folder, None, {"name": {"en": "Recruiter", "uz": "Rekruter"}, "can_ask": ["hr.recruiter"],
                              "features": ["attendance"]})
    roles.save(folder, None, {"name": {"en": "Manager", "uz": "Rahbar"}, "can_ask": "*", "approver_for": "*"})
    return roles.roles(folder)


def private(gw, uid, text, lang="en"):
    """A private message, read in the language the front would answer it in (TelegramGateway._answer)."""
    sender = {"id": uid, "is_bot": False, "first_name": "Aziz", "language_code": lang}
    with gw.engine.reading(gw.api.reader_language(gw.api.person(telegram_id=uid), sender)):
        return gw.route({"message_id": 9, "chat": {"id": uid, "type": "private"}, "text": text, "from": sender})


# ------------------------------------------------------------------ company.yaml `roles:`

def test_roles_in_company_yaml_are_checked_and_editing_them_keeps_the_rest(tmp_path):
    base = {"company": {"id": "x", "name": "X", "industry_pack": "fast-food"}}
    with pytest.raises(ValidationError):
        CompanyConfig(**base, roles={"Bad Id": {"name": "x"}})
    cfg = CompanyConfig(**base, roles={"xodim": {"name": {"en": "Employee", "uz": "Xodim"}, "can_ask": None,
                                                 "features": "attendance"}})
    assert cfg.roles["xodim"].can_ask == [] and cfg.roles["xodim"].features == ["attendance"]

    api, engine, _ = company(tmp_path)
    folder = api.company_dir
    header, data = read_company(folder / "company.yaml")
    data["groups"] = [{"chat": "-1001", "title": "Ofis", "status": "approved", "department": "hr"}]
    write_company(folder / "company.yaml", [HEADER], data)
    rid, entry, made = roles.save(folder, None, {"name": {"en": "Cashier", "uz": "Kassir"}, "can_ask": ["taminot", "hr"],
                                                 "approver_for": ["taminot"]})
    assert (rid, made) == ("kassir", True) and entry["can_ask"] == ["taminot", "hr"]
    with pytest.raises(roles.RoleError) as err:                                  # the same name twice
        roles.save(folder, None, {"name": "kassir"})
    assert err.value.code == "roles.taken"
    with pytest.raises(roles.RoleError) as err:
        roles.save(folder, None, {"name": {"en": " ", "uz": ""}})
    assert err.value.code == "roles.name"
    roles.save(folder, "kassir", {"name": {"en": "Cashier", "uz": "Kassir"}, "can_ask": "all", "features": []})
    assert roles.roles(folder)["kassir"]["can_ask"] == "*"
    text = (folder / "company.yaml").read_text()
    header, data = read_company(folder / "company.yaml")
    assert text.startswith(HEADER) and data["groups"][0]["chat"] == "-1001" and len(data["people"]) == len(PEOPLE)

    data["people"][3]["roles"] = ["kassir", "nowhere"]                          # Aziz holds it (and one that is not there)
    data["roles"]["odd"] = {"name": "Odd", "can_ask": ["moliya"], "approver_for": ["moliya"], "features": ["telepathy",
                                                                                                       "attendance"]}
    write_company(folder / "company.yaml", header, data)
    plan = resolve(load_catalog(MARKET), CompanyConfig(**data))
    assert plan.ok and plan.roles["kassir"]["can_ask"] == "*"
    said = "\n".join(plan.warnings)
    assert "Role 'odd': can_ask 'moliya' is not an installed department" in said
    assert "Role 'odd': approver_for 'moliya' is not an installed department" in said
    assert "Role 'odd': the feature 'telepathy' is not offered by any package" in said
    assert "the feature 'attendance' comes with the package attendance-checkin, which is not installed" in said
    assert "Aziz: role 'nowhere' is not in `roles:`" in said
    data["people"][5]["roles"] = ["kassir"]                                     # Eski: no can_ask, but a role says it
    write_company(folder / "company.yaml", header, data)
    plan = resolve(load_catalog(MARKET), CompanyConfig(**data))
    assert not any(w.startswith("Eski: no `can_ask`") for w in plan.warnings)

    role, held = roles.remove(folder, "kassir")
    header, data = read_company(folder / "company.yaml")
    assert held == 2 and "kassir" not in data["roles"] and data["people"][3]["roles"] == ["nowhere"]
    assert "roles" not in data["people"][5]
    assert roles.add_starter(folder, offered=[]) == ["xodim", "rahbar"]          # no package offers attendance here
    assert roles.roles(folder)["xodim"] == {"name": {"en": "Employee", "uz": "Xodim"}, "can_ask": [], "approver_for": [],
                                            "features": []}
    assert roles.roles(folder)["rahbar"]["approver_for"] == ["*"] and roles.add_starter(folder) == []


# ------------------------------------------------------------------ one person's rights

def test_a_person_s_rights_are_their_entry_s_and_their_roles_together():
    defs = {"xodim": roles.clean({"name": "Xodim", "can_ask": [], "features": ["attendance"]}),
            "rekruter": roles.clean({"name": "Rekruter", "can_ask": ["hr.recruiter"], "approver_for": ["hr"],
                                     "features": ["attendance", "reports"]}),
            "rahbar": roles.clean({"name": "Rahbar", "can_ask": "*", "approver_for": "*"})}
    entry = {"name": "Aziz", "telegram_id": 4, "role": "HR menejeri", "can_ask": ["taminot"], "approver_for": ["taminot"],
             "roles": ["rekruter"]}
    worker = {"id": 7, "full_name": "Aziz Karimov", "position": "Sotuvchi", "branch": "chilonzor", "telegram_id": 4,
              "roles": ["xodim", "gone"], "status": "active"}
    p = roles.effective(entry, worker, defs)
    assert p["can_ask"] == ["taminot", "hr.recruiter"] and p["approver_for"] == ["taminot", "hr"]
    assert p["features"] == ["attendance", "reports"] and p["roles"] == ["rekruter", "xodim"]
    assert (p["name"], p["role"], p["employee"], p["branch"]) == ("Aziz", "HR menejeri", 7, "chilonzor")
    boss = roles.effective(None, {**worker, "roles": ["rahbar", "xodim"]}, defs)
    assert boss["can_ask"] == "*" and boss["approver_for"] == ["*"] and boss["source"] == "staff"
    assert (boss["name"], boss["role"], boss["owner"]) == ("Aziz Karimov", "Sotuvchi", False)
    staff_only = roles.effective(None, worker, defs)
    assert staff_only["can_ask"] == [] and staff_only["features"] == ["attendance"]
    # binding alone is not access; a role the company no longer has gives nothing
    assert roles.effective(None, {**worker, "roles": []}, defs) is None
    assert roles.effective(None, {**worker, "roles": ["gone"]}, defs) is None
    # someone with no role keeps their entry as it was (the old "no can_ask = everyone" too)
    old = {"name": "Eski", "telegram_id": 6}
    assert roles.effective(old, None, defs) is old
    assert roles.effective(old, {**worker, "roles": []}, defs) == {**old, "employee": 7, "branch": "chilonzor"}
    # …but once they hold a role, no can_ask adds nothing beyond it
    assert roles.effective({**old, "roles": ["xodim"]}, None, defs)["can_ask"] == []


def test_the_running_company_merges_people_and_the_staff_list_and_leaves_everyone_else_as_before(tmp_path):
    api, engine, _ = company(tmp_path)
    assert api.person(telegram_id=HR) == PEOPLE[3]                         # no roles: exactly the entry, no staff list read
    employee(engine, "Lola Saidova", XODIM, ["xodim"], branch="chilonzor")
    assert api.person(telegram_id=XODIM) is None                            # the company has no such role yet
    folder = api.company_dir
    usual_roles(folder)
    assert api.person(telegram_id=HR) == PEOPLE[3]                           # holds none, not on the staff list
    lola = api.person(telegram_id=XODIM)
    assert lola["name"] == "Lola Saidova" and lola["source"] == "staff" and lola["can_ask"] == []
    assert lola["features"] == ["attendance"] and lola["branch"] == "chilonzor" and api.may_use("main", lola)
    assert api.principal("main", lola) == set() and api.can_ask(lola) == set()
    gone = employee(engine, "Eski Xodim", REKRUTER, ["rekruter"])
    assert api.person(telegram_id=REKRUTER)["roles"] == ["rekruter"]
    with engine.store.using():
        engine.store.manager(Employee).leave(gone, date(2026, 10, 1))
    assert api.person(telegram_id=REKRUTER) is None                          # someone who left has no roles
    employee(engine, "Aziz", HR, ["rahbar"])                                   # Aziz (people: HR) is also on the staff list
    aziz = api.person(telegram_id=HR)
    assert aziz["name"] == "Aziz" and aziz["can_ask"] == "*" and aziz["approver_for"] == ["*"]
    assert api.can_ask(aziz) is None and api.can_decide(aziz, {"approver": "taminot.head"})
    assert api.person(name="Aziz")["can_ask"] == "*"                          # an app naming him gets the same


# ------------------------------------------------------------------ in the bot

def test_an_employee_with_only_xodim_is_refused_by_every_agent_but_checks_in_privately(tmp_path, now):
    gw, api, engine, folder, _ = checkin_company(tmp_path)
    usual_roles(folder)
    employee(engine, "Lola Saidova", XODIM, ["xodim"], branch="chilonzor")
    calls = len(engine.llm.calls)
    for text in ("Salom, bugun nechta buyurtma bor?", "/hr kim kasal?", "/agents", "/new", "/hr"):
        said = private(gw, XODIM, text)
        assert said.startswith("Here you can use:") and "/davomat" in said and "/keldim" in said, text
        assert "AI agents are for the people the company gave them to" in said
    assert private(gw, XODIM, "/help") == private(gw, XODIM, "/start")
    assert len(engine.llm.calls) == calls                                       # nothing reached a model
    with pytest.raises(FrontError) as err:                                     # the rule is CompanyAPI's, for every front
        api.ask("main", "salom", person=api.person(telegram_id=XODIM))
    assert err.value.code == "no_agents"
    menu = [p for m, p in gw.sent if m == "setMyCommands" and p.get("scope", {}).get("chat_id") == XODIM][-1]
    assert [c["command"] for c in menu["commands"]] == ["help", "davomat", "keldim", "ketdim", "til"]
    assert private(gw, XODIM, "/til ru") == "Язык: русский. Теперь пишу вам по-русски."       # kept on her staff record
    assert api.person(telegram_id=XODIM)["language"] == "ru"
    assert private(gw, XODIM, "/keldim") is None                                # sent by the front itself
    assert [m["person"] for m in marks(engine)] == ["Lola Saidova"]
    said = [p["text"] for m, p in gw.sent if m == "sendMessage" and str(p["chat_id"]) == str(XODIM)]
    assert said[-1].startswith("✅ Lola Saidova")


def test_a_role_without_the_feature_cannot_check_in_privately_and_the_reply_is_in_their_language(tmp_path, now):
    gw, api, engine, folder, _ = checkin_company(tmp_path)
    usual_roles(folder)
    roles.save(folder, "rekruter", {"name": {"en": "Recruiter", "uz": "Rekruter"}, "can_ask": ["hr.recruiter"]})
    employee(engine, "Malika", REKRUTER, ["rekruter"])
    employee(engine, "Nodir", XODIM, ["xodim"])
    assert private(gw, REKRUTER, "/keldim") == ("This isn't one of the things you can use here. Ask your manager if you "
                                                 "need it.")
    assert private(gw, XODIM, "nima gap", lang="ru").startswith("Здесь вам доступно:")
    assert not marks(engine)
    assert private(gw, HR, "/keldim") is None and len(marks(engine)) == 1        # people with no role: as before


def test_a_rekruter_employee_reaches_only_the_recruiter(tmp_path):
    api, engine, _ = company(tmp_path, replies=("Rekruter javobi",))
    folder = api.company_dir
    usual_roles(folder)
    employee(engine, "Malika", REKRUTER, ["rekruter"])
    from agentco.runtime.telegram import TelegramGateway
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    gw.me, gw.sent = {"username": "demo_bot"}, []
    gw.call = lambda method, **p: gw.sent.append((method, p)) or {"message_id": len(gw.sent)}
    malika = api.person(telegram_id=REKRUTER)
    assert api.principal("main", malika) == {"hr.recruiter"}
    assert api.ask("main", "Vakansiyalar?", person=malika).agent == "hr.recruiter"   # the COO is not hers: the recruiter
    for agent in ("hr", "leadership.coo", "taminot", "hr.payroll"):
        with pytest.raises(FrontError) as err:
            api.ask("main", "salom", person=malika, agent=agent)
        assert err.value.code == "forbidden", agent
    assert private(gw, REKRUTER, "Vakansiyalar qanday?") == "Rekruter javobi"
    assert engine.store.query("SELECT agent FROM runs ORDER BY id DESC LIMIT 1")[0]["agent"] == "hr.recruiter"
    assert private(gw, REKRUTER, "/taminot narxlar?").startswith("You don't have access to that.")
    menu = [p for m, p in gw.sent if m == "setMyCommands" and p.get("scope", {}).get("chat_id") == REKRUTER][-1]
    commands = [c["command"] for c in menu["commands"]]
    assert "taminot" not in commands and "hr" not in commands and "coo" not in commands


# ------------------------------------------------------------------ attendance: who is expected at work

def test_attendance_expects_the_staff_list_s_people_who_hold_an_attendance_role(tmp_path, now):
    gw, api, engine, folder, _ = checkin_company(tmp_path)
    tools = book(engine)
    before = [p["employee"] for p in tools["attendance_day"](date="2026-10-15")["people"]]
    assert "Aziz Karimov" in before and "Malika" in before                        # no role gives attendance: `staff:`
    usual_roles(folder)
    header, data = read_company(folder / "company.yaml")
    data["branches"] = [{"id": "chilonzor", "name": "Chilonzor"}, {"id": "yunusobod-2", "name": "Yunusobod 2"}]
    write_company(folder / "company.yaml", header, data)
    employee(engine, "Lola Saidova", HR, ["xodim"], branch="chilonzor", schedule={"start": "08:00", "end": "17:00",
                                                                                     "days_off": ["sun"]})
    employee(engine, "Kamola", None, ["rekruter"], branch="yunusobod-2")       # expected, no Telegram yet
    employee(engine, "Rahbar Aka", 7, ["rahbar"])                                # no attendance role: not expected
    employee(engine, "Eski", None, ["xodim"], left=True)                         # left: not expected
    now(datetime(2026, 10, 15, 8, 20))
    assert gw.route({"message_id": 9, "chat": {"id": -1001, "type": "supergroup", "title": "Ofis"},
                     "from": {"id": HR, "is_bot": False, "first_name": "Aziz"}, "text": "/keldim"}) is None
    said = [p["text"] for m, p in gw.sent if m == "sendMessage" and str(p["chat_id"]) == "-1001"][-1]
    assert said.startswith("⏰ Lola Saidova") and "20 daq" in said                 # her own 08:00 start, from her record
    now(datetime(2026, 10, 15, 12, 0))
    day = tools["attendance_day"](date="2026-10-15")
    people = {p["employee"]: p for p in day["people"]}
    assert set(people) == {"Lola Saidova", "Kamola"}                               # `staff:` is not read any more
    assert people["Lola Saidova"]["status"] == "late" and people["Lola Saidova"]["branch"] == "Chilonzor"
    assert people["Kamola"]["status"] == "absent" and people["Kamola"]["branch"] == "Yunusobod 2"
    assert [p["employee"] for p in tools["attendance_day"](date="2026-10-15", branch="yunusobod-2")["people"]] == ["Kamola"]
    assert [p["employee"] for p in tools["attendance_day"](date="2026-10-15", branch="Chilonzor")["people"]] == ["Lola Saidova"]
    schedules = tools["work_schedules"]()
    assert {p["employee"]: p["linked"] for p in schedules["people"]} == {"Kamola": False, "Lola Saidova": True}
    assert "Staff page" in schedules["note"] and any("staff: in the package's settings is not read" in x
                                                    for x in schedules["problems"])
    said = json.dumps([day, schedules])
    assert str(HR) not in said and "telegram" not in said.lower().replace("telegram account", "")


# ------------------------------------------------------------------ the pages

def test_roles_are_made_on_the_roles_page_given_on_staff_and_bot_users_and_audited(site):  # noqa: F811
    server, engine, _ = site
    auth = Auth(engine.store)
    for name, role in (("egasi", "owner"), ("admin", "admin"), ("kuzatuvchi", "viewer")):
        auth.accounts.create(name, GOOD, roles=[role])
    browsers = {}
    for name in ("kuzatuvchi", "admin"):
        b = Browser(server)
        assert b.call("POST", "/api/auth/login", {"login": name, "password": GOOD})[0] == 200
        browsers[name] = b
    viewer, admin = browsers["kuzatuvchi"], browsers["admin"]
    assert viewer.call("GET", "/api/roles?lang=en")[0] == 403
    assert viewer.call("POST", "/api/roles/starter?lang=en", {})[0] == 403
    status, body, _ = admin.call("GET", "/api/roles?lang=en")
    assert status == 200 and body["roles"] == [] and [r["id"] for r in body["starter"]] == ["xodim", "rahbar"]
    assert admin.call("POST", "/api/roles/starter?lang=en", {}, csrf=False)[0] == 403       # no CSRF value
    status, body, _ = admin.call("POST", "/api/roles/starter?lang=en", {})
    assert status == 200 and body["added"] == ["xodim", "rahbar"] and body["page"]["starter"] == []
    status, body, _ = admin.call("POST", "/api/roles/save?lang=en", {"name": {"en": "Recruiter", "uz": "Rekruter"},
                                                                     "can_ask": ["nowhere"]})
    assert status == 400 and body["code"] == "roles.ask_unknown"
    status, body, _ = admin.call("POST", "/api/roles/save?lang=en", {"name": {"en": "Recruiter", "uz": "Rekruter"},
                                                                     "can_ask": [], "features": ["telepathy"]})
    assert status == 400 and body["code"] == "roles.feature"
    status, body, _ = admin.call("POST", "/api/roles/save?lang=en", {"name": {"en": "Recruiter", "uz": "Rekruter"},
                                                                     "can_ask": ["hr.recruiter"], "approver_for": ["hr"]})
    assert status == 200 and body["role"]["id"] == "rekruter" and body["made"] is True
    rekruter = next(r for r in body["page"]["roles"] if r["id"] == "rekruter")
    assert rekruter["ask"]["agents"] == ["hr.recruiter"] and rekruter["holders"] == {"staff": 0, "people": 0}
    status, body, _ = admin.call("POST", "/api/roles/save?lang=en", {"id": "rekruter", "name": {"en": "Recruiter",
                                                                     "uz": "Rekruter"}, "can_ask": ["hr"]})
    assert status == 200 and body["made"] is False and body["message"].startswith("Role «Recruiter» is saved")
    assert admin.call("POST", "/api/roles/save?lang=en", {"name": {"en": "Manager"}})[1]["code"] == "roles.taken"

    status, body, _ = admin.call("POST", "/api/staff/add?lang=en", {"full_name": "Lola Saidova", "roles": ["xodim"]})
    assert status == 200 and body["employee"]["roles"] == ["xodim"]
    lola = body["employee"]["id"]
    assert admin.call("POST", "/api/staff/change?lang=en", {"id": lola, "roles": ["nobody"]})[1]["code"] == "staff.role"
    status, body, _ = admin.call("POST", "/api/staff/change?lang=en", {"id": lola, "roles": ["xodim", "rekruter"]})
    assert status == 200 and body["page"]["roles"][0] == {"id": "xodim", "name": "Employee", "features": []}
    assert next(e for e in body["page"]["employees"] if e["id"] == lola)["roles"] == ["xodim", "rekruter"]
    assert next(r for r in admin.call("GET", "/api/roles?lang=uz")[1]["roles"] if r["id"] == "xodim")["holders"]["staff"] == 1
    status, body, _ = admin.call("POST", "/api/roles/remove?lang=en", {"id": "xodim"})
    assert status == 200 and body["held"] == {"people": 0, "staff": 1}
    with engine.store.using():
        assert engine.store.manager(Employee).one(lola)["roles"] == ["rekruter"]
    assert admin.call("POST", "/api/roles/remove?lang=en", {"id": "xodim"})[0] == 404

    rows = [(r["kind"], json.loads(r["detail"])) for r in
            engine.store.query("SELECT kind, detail FROM audit WHERE kind LIKE 'people.role%%' OR kind LIKE 'staff.%%' "
                               "ORDER BY id")]
    assert [k for k, _ in rows] == ["people.role_added", "people.role_added", "people.role_added", "people.role_changed",
                                    "staff.added", "staff.roles", "people.role_removed"]
    assert rows[0][1] == {"role": "xodim", "name": "Employee", "can_ask": [], "approver_for": [], "features": [],
                          "starter": True, "user": "admin", "ip": "127.0.0.1"}
    assert rows[3][1]["was"]["can_ask"] == ["hr.recruiter"] and rows[3][1]["can_ask"] == ["hr"]
    assert rows[4][1]["roles"] == ["xodim"]
    assert rows[5][1] == {"id": lola, "name": "Lola Saidova", "roles": ["xodim", "rekruter"], "was": ["xodim"],
                          "user": "admin", "ip": "127.0.0.1"}
    assert rows[6][1] == {"role": "xodim", "name": "Employee", "held_people": 0, "held_staff": 1, "user": "admin",
                          "ip": "127.0.0.1"}


def test_bot_users_gives_roles_and_lists_staff_who_use_the_bots_through_them(tmp_path):
    from agentco.apps.pages.services.people import BotUsers, BotUsersError
    from agentco.runtime.conversations import Contacts
    api, engine, _ = company(tmp_path)
    folder = api.company_dir
    usual_roles(folder)
    contacts = Contacts(engine.store)
    for uid, first in ((900, "Nodir"), (XODIM, "Lola")):
        contacts.saw("main", {"id": uid, "is_bot": False, "first_name": first, "username": first.lower()})
    employee(engine, "Lola Saidova", XODIM, ["xodim"])
    page = BotUsers(folder, lambda: engine.store, MARKET)
    seen = page.overview("en")
    assert [w["telegram_id"] for w in seen["waiting"]] == [900]                  # Lola uses the bot through her role
    lola = next(m for m in seen["members"] if m["telegram_id"] == XODIM)
    assert (lola["source"], lola["roles"], lola["key"]) == ("staff", ["xodim"], lola["key"])
    assert {"id": "xodim", "name": "Employee"} in seen["roles"]
    with pytest.raises(BotUsersError) as err:
        page.grant({"telegram_id": 900, "name": "Nodir", "can_ask": [], "roles": ["nobody"]}, "owner", "en")
    assert err.value.code == "roles.unknown"
    with pytest.raises(BotUsersError) as err:
        page.grant({"telegram_id": 900, "name": "Nodir", "can_ask": []}, "owner", "en")
    assert err.value.code == "people.ask_empty"
    done = page.grant({"telegram_id": 900, "name": "Nodir", "can_ask": [], "roles": ["rekruter"], "notify": False},
                      "owner", "en")
    assert done["person"]["can_ask"] == [] and done["person"]["roles"] == ["rekruter"]
    assert api.principal("main", api.person(telegram_id=900)) == {"hr.recruiter"}
    page.change({"key": "900", "can_ask": ["taminot"], "roles": []}, "owner", "en")
    header, data = read_company(folder / "company.yaml")
    nodir = next(p for p in data["people"] if p["telegram_id"] == 900)
    assert nodir["can_ask"] == ["taminot"] and "roles" not in nodir
    member = next(m for m in page.overview("en")["members"] if m["telegram_id"] == HR)
    assert member["ask"]["everyone"] is False and member["roles"] == []


# ------------------------------------------------------------------ the staff list's connector: real by default

def test_the_staff_list_answers_real_data_unless_company_yaml_says_otherwise(tmp_path):
    cat = load_catalog(MARKET)
    api, engine, plan = company(tmp_path)
    assert (plan.connectors["staff"].connector, plan.connectors["staff"].mode) == ("registry", "real")
    assert cat.connectors["registry"].first_mode() == "real"
    own = {"registry", "marketing-page"}           # the platform's own data (the staff list, the Marketing pages' copy)
    assert all(cat.connectors[c].first_mode() == "real" for c in own)
    assert all(c.first_mode() in ("mock", "off") for c in cat.connectors.values() if c.id not in own)
    header, data = read_company(api.company_dir / "company.yaml")
    data["connectors"]["staff"] = {"use": "registry", "mode": "mock"}
    assert resolve(cat, CompanyConfig(**data)).connectors["staff"].mode == "mock"
    data["connectors"].pop("staff")
    assert resolve(cat, CompanyConfig(**data)).connectors["staff"].mode == "real"
    switch_add(cat, data, "registry")
    assert data["connectors"]["staff"] == {"use": "registry", "mode": "real"}
    assert yaml.safe_load((MARKET / "connectors" / "registry" / "connector.yaml").read_text())["default_mode"] == "real"



def test_staff_managers_alone_cannot_give_a_role_that_opens_agents_or_approvals(tmp_path):
    from test_staff import setup_company
    from agentco.apps.pages.services.staff import StaffError
    page, folder, engine, gw, _ = setup_company(tmp_path)
    data = yaml.safe_load((folder / "company.yaml").read_text())
    data["roles"] = {"xodim": {"name": {"en": "Employee", "uz": "Xodim"}, "can_ask": [], "approver_for": [], "features": []},
                     "rahbar": {"name": {"en": "Manager", "uz": "Rahbar"}, "can_ask": "*", "approver_for": ["*"], "features": []},
                     "kassir": {"name": {"en": "Cashier"}, "can_ask": [], "approver_for": ["moliya"], "features": []}}
    (folder / "company.yaml").write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    lola = page.add({"full_name": "Lola", "roles": ["xodim"]}, "en", may_grant_access=False)["employee"]   # no access: fine
    for opening in (["rahbar"], ["xodim", "kassir"]):                    # every agent; approvals
        with pytest.raises(StaffError) as refused:
            page.change({"id": lola["id"], "roles": opening}, "en", may_grant_access=False)
        assert refused.value.code == "staff.role_access"
    with pytest.raises(StaffError):
        page.add({"full_name": "Boss", "roles": ["rahbar"]}, "en", may_grant_access=False)
    boss = page.add({"full_name": "Boss", "roles": ["rahbar"]}, "en")["employee"]          # people.manage may
    assert page.change({"id": boss["id"], "roles": []}, "en", may_grant_access=False)["employee"]["roles"] == []   # taking away: yes
