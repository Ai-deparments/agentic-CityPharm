"""Bot users (docs/permissions.md → On the web page): everyone who writes to a company bot in a private chat is
remembered by their Telegram account — never by what they wrote — so the owner gives access on the web page to the
right @username. company.yaml `people:` stays the source of truth, and the running bot applies a change at once."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from agentco.apps.accounts.services import Auth
from agentco.envfile import write_env
from agentco.runtime.conversations import Contacts
from agentco.runtime.telegram import TelegramGateway
from agentco.apps.pages.services.people import BotUsers, BotUsersError
from test_auth import GOOD, Browser, site  # noqa: F401 (a fixture)
from test_permissions import HR, MARKET, OWNER, company

STRANGER, OTHER = 900001, 900002


def tg_user(uid, username=None, first="Aziz", last="", lang="uz"):
    return {"id": uid, "is_bot": False, "first_name": first, "last_name": last, "username": username, "language_code": lang}


def dm(gw, user, text):
    return gw.route({"message_id": 3, "chat": {"id": user["id"], "type": "private"}, "from": user, "text": text})


def test_the_bot_remembers_who_writes_but_never_what(tmp_path):
    api, engine, _ = company(tmp_path)
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    gw.me, gw.call = {"username": "demo_bot"}, (lambda method, **p: {"message_id": 1})
    stranger = tg_user(STRANGER, "aziz_k", "Aziz", "Karimov", "ru")
    told = dm(gw, stranger, "/start")                            # told once, in their language, that the request arrived
    assert told.startswith("Здравствуйте! Ваш запрос отправлен в Demo Burger.")
    assert dm(gw, stranger, "salom, men yangi xodimman") is None                    # not again today; nothing reaches an agent
    assert not engine.llm.calls
    dm(gw, tg_user(HR, "aziz_hr"), "/help")                       # a member too: the page shows their @username
    gw.route({"message_id": 4, "chat": {"id": -5, "type": "group"}, "from": tg_user(OTHER, "grp"), "text": "hi"})
    gw.route({"message_id": 5, "chat": {"id": OTHER, "type": "private"}, "from": {**tg_user(OTHER, "robot"), "is_bot": True},
              "text": "x"})                                          # groups and other bots are not remembered
    rows = {r["telegram_id"]: r for r in Contacts(engine.store).all()}
    assert set(rows) == {STRANGER, HR}
    s = rows[STRANGER]
    assert (s["username"], s["first_name"], s["last_name"], s["language"], s["front"], s["messages"]) == \
        ("aziz_k", "Aziz", "Karimov", "ru", "main", 2)
    assert "yangi xodim" not in json.dumps(engine.store.query("SELECT * FROM telegram_contacts"), default=str)


def test_a_stranger_hears_at_most_once_a_day_and_never_once_hidden(tmp_path):
    api, engine, _ = company(tmp_path, people=[{"name": "Otabek", "telegram_id": OWNER, "owner": True},
                                               {"name": "Aziz", "telegram_id": HR, "can_ask": ["hr"], "fronts": ["hr"]}],
                             fronts={"hr": {"type": "telegram", "token_env": "HR_BOT_TOKEN", "entry": "hr"}})
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    gw.me, gw.call = {"username": "demo_bot"}, (lambda method, **p: {"message_id": 1})
    stranger = tg_user(STRANGER, "kimdir", "Kimdir", lang="de")
    assert dm(gw, stranger, "hi").startswith("Salom! So'rovingiz Demo Burger ga yuborildi.")   # the company's language
    engine.store.execute("UPDATE telegram_contacts SET told_at = now() - interval '25 hours'")
    assert dm(gw, stranger, "hi again").startswith("Salom!") and dm(gw, stranger, "and again") is None
    engine.store.execute("UPDATE telegram_contacts SET told_at = now() - interval '25 hours'")
    Contacts(engine.store).hide(STRANGER, "egasi")
    assert dm(gw, stranger, "hello?") is None                     # "not ours": no more replies
    assert dm(gw, tg_user(HR, "aziz_hr"), "salom") is None         # one of the company, only on the HR bot: as before


def test_quiet_strangers_are_forgotten_and_hidden_ones_stay_hidden(tmp_path):
    from agentco.runtime.scheduler import daily_maintenance
    api, engine, _ = company(tmp_path)
    contacts = Contacts(engine.store)
    for uid in (STRANGER, OTHER, HR):
        contacts.saw("main", tg_user(uid, f"u{uid}"))
    engine.store.execute("UPDATE telegram_contacts SET last_seen = now() - interval '91 days'")
    contacts.saw("main", tg_user(OTHER, "u2"))                       # wrote again today
    assert daily_maintenance(engine, datetime(2026, 10, 7, 4, 30)) == "maintenance: telegram contacts 1"
    assert {r["telegram_id"] for r in contacts.all()} == {OTHER, HR}  # the quiet stranger only: a member stays
    assert contacts.hide(OTHER, "egasi") and contacts.get(OTHER)["hidden_by"] == "egasi"
    contacts.saw("main", tg_user(OTHER, "u2_new"))                   # writing again does not bring them back
    again = contacts.get(OTHER)
    assert again["hidden_at"] is not None and again["username"] == "u2_new"
    assert contacts.hide(OTHER, None) and contacts.get(OTHER)["hidden_at"] is None
    assert not contacts.hide(123, "x")


@pytest.fixture()
def page(tmp_path):
    api, engine, _ = company(tmp_path)
    folder = tmp_path / "client-demo"
    write_env(folder / ".env", {"TELEGRAM_BOT_TOKEN": "bot-token"})
    sent = []
    users = BotUsers(folder, lambda: engine.store, MARKET, telegram=lambda token, method, **p: sent.append((token, method, p)))
    contacts = Contacts(engine.store)
    contacts.saw("main", tg_user(STRANGER, "aziz_k", "Aziz", "Karimov", "ru"))
    contacts.saw("main", tg_user(OTHER, "aziz_2", "Aziz", "Karimov"))
    return users, api, engine, sent


def test_the_page_shows_who_waits_and_who_has_access(page):
    users, api, engine, _ = page
    view = users.overview("en")
    assert [w["username"] for w in view["waiting"]] == ["aziz_2", "aziz_k"]                 # the latest to write first
    assert all(w["same_name"] for w in view["waiting"])                                     # two Aziz Karimovs: check
    assert view["counts"] == {"waiting": 2, "members": 6, "hidden": 0}
    members = {m["name"]: m for m in view["members"]}
    assert view["members"][0]["name"] == "Otabek" and members["Otabek"]["owner"]
    assert members["Sardor"]["ask"] == {"everyone": False, "unset": False, "departments": ["taminot", "data"], "agents": [],
                                        "unknown": []} and members["Sardor"]["approver_for"] == ["taminot"]
    assert members["Kamola"]["ask"]["agents"] == ["taminot.category-buyer"]                 # a copy shows as its agent
    assert members["Eski"]["ask"]["unset"] and members["Dilshod"]["ask"]["everyone"]
    hr = next(d for d in view["departments"] if d["id"] == "hr")
    assert {"hr.recruiter", "hr.head"} <= {a["id"] for a in hr["agents"]} and view["fronts"] == [
        {"id": "main", "label": "Main bot", "type": "telegram"}]


def test_access_goes_to_the_right_account_and_the_bot_applies_it_at_once(page):
    users, api, engine, sent = page
    assert api.person(telegram_id=STRANGER) is None
    done = users.grant({"telegram_id": STRANGER, "name": "Aziz Karimov (oshxona)", "role": "Oshpaz",
                        "can_ask": ["hr", "hr.recruiter", "taminot.head"]}, "egasi", "en")
    assert done["told"] and done["username"] == "aziz_k" and done["message"].endswith("was told in Telegram.")
    token, method, params = sent[0]
    assert (token, method, params["chat_id"]) == ("bot-token", "sendMessage", STRANGER) and "доступ" in params["text"]
    person = api.person(telegram_id=STRANGER)                                               # the running bot sees it now
    assert person["can_ask"] == ["hr", "taminot.head"] and person["role"] == "Oshpaz"       # hr.recruiter is inside hr
    assert api.can_ask(person) == {a for a in engine.agents if a.startswith(("hr.", "taminot."))}
    view = users.overview("en")
    assert [w["telegram_id"] for w in view["waiting"]] == [OTHER] and view["counts"]["members"] == 7
    for body, code in (({"telegram_id": STRANGER, "name": "X", "can_ask": "*"}, "people.already"),
                       ({"telegram_id": OTHER, "name": "aziz", "can_ask": "*"}, "people.name_taken"),     # Aziz (HR) exists
                       ({"telegram_id": OTHER, "name": "Aziz 2", "can_ask": ["moliya"]}, "people.ask_unknown"),
                       ({"telegram_id": OTHER, "name": "Aziz 2", "can_ask": []}, "people.ask_empty"),
                       ({"telegram_id": OTHER, "name": " ", "can_ask": "*"}, "people.name_empty"),
                       ({"telegram_id": OTHER, "name": "Aziz 2", "can_ask": "*", "fronts": ["hr-bot"]}, "people.front_unknown"),
                       ({"telegram_id": 777, "name": "Kimdir", "can_ask": "*"}, "people.unknown_account")):
        with pytest.raises(BotUsersError) as err:
            users.grant(body, "egasi", "en")
        assert err.value.code == code
    users.change({"key": str(STRANGER), "can_ask": "*", "role": "Bosh oshpaz", "approver_for": ["hr", "nowhere"]}, "egasi", "en")
    person = api.person(telegram_id=STRANGER)
    assert person["can_ask"] == "*" and person["role"] == "Bosh oshpaz" and person["approver_for"] == ["hr"]
    assert person["name"] == "Aziz Karimov (oshxona)"                                       # the records know them by it
    for action in (users.change, users.remove):
        with pytest.raises(BotUsersError) as err:
            action({"key": str(OWNER), "can_ask": ["hr"]}, "egasi", "en")
        assert err.value.code == "people.owner"
    assert users.remove({"key": str(STRANGER)}, "egasi", "en")["message"].startswith("Aziz Karimov (oshxona) cannot use")
    assert api.person(telegram_id=STRANGER) is None
    assert {w["telegram_id"] for w in users.overview("en")["waiting"]} == {STRANGER, OTHER}   # waiting again


def test_approvals_can_be_given_for_one_agent_and_run_without_the_button(page):
    users, api, engine, _ = page
    users.grant({"telegram_id": STRANGER, "name": "Aziz Karimov (HR)", "can_ask": ["hr"],
                 "approver_for": ["hr.recruiter", "hr.nobody"], "auto_approve": ["hr.recruiter"]}, "egasi", "en")
    person = api.person(telegram_id=STRANGER)
    assert person["approver_for"] == ["hr.recruiter"] and person["auto_approve"] == ["hr.recruiter"]
    view = {m["name"]: m for m in users.overview("en")["members"]}
    assert view["Aziz Karimov (HR)"]["auto_approve"] == ["hr.recruiter"] and view["Otabek"]["auto_approve"] == []
    users.change({"key": str(STRANGER), "can_ask": ["hr"], "approver_for": ["hr"], "auto_approve": []}, "egasi", "en")
    person = api.person(telegram_id=STRANGER)
    assert person["approver_for"] == ["hr"] and "auto_approve" not in person
    users.change({"key": str(STRANGER), "can_ask": ["hr"], "approver_for": ["hr"]}, "egasi", "en")    # not sent: kept
    done = users.auto({"key": str(OWNER), "auto_approve": ["hr", "taminot.head", "gone"]}, "egasi", "en")
    assert done["message"].startswith("Otabek: saved.")
    assert api.person(telegram_id=OWNER)["auto_approve"] == ["hr", "taminot.head"]       # the owner's one setting
    users.auto({"key": str(OWNER), "auto_approve": "*"}, "egasi", "en")
    assert api.person(telegram_id=OWNER)["auto_approve"] == ["*"]
    users.auto({"key": str(OWNER), "auto_approve": []}, "egasi", "en")
    assert "auto_approve" not in api.person(telegram_id=OWNER)


def test_strangers_can_be_hidden_and_a_quiet_bot_keeps_quiet(page):
    users, api, engine, sent = page
    users.hide({"telegram_id": OTHER}, "egasi", "en")
    view = users.overview("en")
    assert [h["telegram_id"] for h in view["hidden"]] == [OTHER] and view["hidden"][0]["hidden_by"] == "egasi"
    with pytest.raises(BotUsersError) as err:
        users.hide({"telegram_id": HR}, "egasi", "en")                                     # a member: remove access first
    assert err.value.code == "people.hide_member"
    users.hide({"telegram_id": OTHER}, "egasi", "en", hidden=False)
    assert not users.overview("en")["hidden"]
    done = users.grant({"telegram_id": OTHER, "name": "Aziz 2", "can_ask": ["hr"], "notify": False}, "egasi", "en")
    assert not done["told"] and not sent


def test_only_people_who_may_manage_them_see_the_bots_users(site):  # noqa: F811
    server, engine, _ = site
    auth = Auth(engine.store)
    for name, role in (("egasi", "owner"), ("admin", "admin"), ("kuzatuvchi", "viewer")):
        auth.accounts.create(name, GOOD, roles=[role])
    Contacts(engine.store).saw("main", tg_user(STRANGER, "aziz_k", "Aziz", "Karimov"))
    seen = {}
    for name in ("kuzatuvchi", "admin", "egasi"):
        b = Browser(server)
        assert b.call("POST", "/api/auth/login", {"login": name, "password": GOOD})[0] == 200
        seen[name] = b.call("GET", "/api/people?lang=en")
    assert seen["kuzatuvchi"][0] == 403 and seen["admin"][0] == 200                        # admins too (migration 0008)
    status, body, _ = seen["egasi"]
    assert status == 200 and body["waiting"][0]["username"] == "aziz_k"
    viewer = Browser(server)
    viewer.call("POST", "/api/auth/login", {"login": "kuzatuvchi", "password": GOOD})
    assert viewer.call("POST", "/api/people/grant?lang=en", {"telegram_id": STRANGER, "name": "Aziz", "can_ask": "*"})[0] == 403
    owner = Browser(server)
    owner.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD})
    status, body, _ = owner.call("POST", "/api/people/grant?lang=en",
                                 {"telegram_id": STRANGER, "name": "Aziz Karimov", "can_ask": ["hr"], "notify": False})
    assert status == 200 and body["page"]["counts"]["waiting"] == 0
    status, body, _ = owner.call("POST", "/api/people/grant?lang=en", {"telegram_id": STRANGER, "name": "X", "can_ask": "*"})
    assert status == 409 and body["code"] == "people.already"
    assert owner.call("POST", "/api/people/nothing?lang=en", {})[0] == 404
    rows = [json.loads(r["detail"]) for r in engine.store.query("SELECT detail FROM audit WHERE kind = 'people.granted'")]
    assert rows == [{"telegram_id": STRANGER, "username": "aziz_k", "name": "Aziz Karimov", "can_ask": ["hr"], "told": False,
                     "user": "egasi", "ip": "127.0.0.1"}]                                    # every bot: no `fronts`
