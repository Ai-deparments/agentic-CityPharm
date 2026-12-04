"""The owner's Telegram account, changed on the Bot users page (docs/permissions.md → The owner's Telegram): only the
dashboard's owner may do it (people.owner is OWNER_ONLY: no role gives it, not even an admin's); the new owner is an
account that has written to a bot, so the bot can reach it; company.yaml `people:` and `channels.owner_chat` change
together, the previous owner keeps access to every agent or leaves, the running company restarts so the owner's
notices go to the new chat, the new owner is told, and it is audited."""

from __future__ import annotations

import json

import pytest

from agentco.apps.accounts.services import Auth
from agentco.apps.pages.services.people import BotUsersError
from agentco.runtime.conversations import Contacts
from agentco.switch import read_company
from test_auth import GOOD, Browser, site  # noqa: F401 (a fixture)
from test_bot_users import OTHER, STRANGER, page, tg_user  # noqa: F401 (a fixture)
from test_permissions import HR, OWNER


def test_the_owner_becomes_another_account_and_the_previous_one_keeps_access(page):  # noqa: F811
    users, api, engine, sent = page
    restarted = []
    users.restart = lambda folder: restarted.append(folder) or True
    folder = users.company_dir
    done = users.make_owner({"telegram_id": STRANGER, "name": "Aziz Karimov"}, "egasi", "en")
    assert done["restarted"] and restarted == [folder] and done["kept"] and done["previous"]["name"] == "Otabek"
    assert done["message"] == ("Aziz Karimov is now the owner in the bots: every notice and approval goes to them. The "
                               "company was restarted to apply it. Previous owner: Otabek.")
    new, old = api.person(telegram_id=STRANGER), api.person(telegram_id=OWNER)        # the running bot sees it now
    assert new["owner"] and new["name"] == "Aziz Karimov"
    assert not old["owner"] and old["can_ask"] == "*"
    assert read_company(folder / "company.yaml")[1]["channels"]["owner_chat"] == str(STRANGER)
    assert sum(bool(p.get("owner")) for p in read_company(folder / "company.yaml")[1]["people"]) == 1
    token, method, params = sent[-1]
    assert params["chat_id"] == STRANGER and "владелец" in params["text"]               # told, in their language
    assert users.overview("en")["members"][0]["name"] == "Aziz Karimov"


def test_a_member_becomes_the_owner_and_the_previous_one_can_leave(page):  # noqa: F811
    users, api, engine, _ = page
    Contacts(engine.store).saw("main", tg_user(HR, "aziz_hr", "Aziz"))
    before = api.person(telegram_id=HR)
    assert before.get("can_ask") or before.get("fronts")
    done = users.make_owner({"telegram_id": HR, "keep_previous": False}, "egasi", "en")
    assert not done["restarted"] and done["message"].startswith("Aziz is now the owner in the bots. Restart the company")
    person = api.person(telegram_id=HR)
    assert person["owner"] and person["name"] == "Aziz"                                 # their name in the company stays
    assert "can_ask" not in person and "fronts" not in person                           # the owner reaches everything
    assert api.person(telegram_id=OWNER) is None                                        # the previous owner left


def test_what_cannot_become_the_owner(page):  # noqa: F811
    users, *_ = page
    for body, code in (({"telegram_id": OWNER}, "people.owner_unknown"),                # never wrote to the bot here
                       ({"telegram_id": 777, "name": "X"}, "people.owner_unknown"),
                       ({"telegram_id": "abc"}, "people.unknown_account"),
                       ({"telegram_id": STRANGER, "name": " "}, "people.name_empty"),
                       ({"telegram_id": STRANGER, "name": "sardor"}, "people.name_taken")):
        with pytest.raises(BotUsersError) as err:
            users.make_owner(body, "egasi", "en")
        assert err.value.code == code, body
    users.make_owner({"telegram_id": STRANGER, "name": "Aziz Karimov"}, "egasi", "en")
    with pytest.raises(BotUsersError) as err:
        users.make_owner({"telegram_id": STRANGER, "name": "Aziz Karimov"}, "egasi", "en")
    assert err.value.code == "people.owner_same"


def test_only_the_dashboards_owner_may_change_it_and_it_is_audited(site):  # noqa: F811
    server, engine, _ = site
    auth = Auth(engine.store)
    for name, role in (("egasi", "owner"), ("admin", "admin")):
        auth.accounts.create(name, GOOD, roles=[role])
    Contacts(engine.store).saw("main", tg_user(STRANGER, "aziz_k", "Aziz", "Karimov"))
    seen = {}
    for name in ("admin", "egasi"):
        b = Browser(server)
        assert b.call("POST", "/api/auth/login", {"login": name, "password": GOOD})[0] == 200
        seen[name] = b
    assert seen["admin"].call("GET", "/api/people?lang=en")[1]["can_owner"] is False   # Bot users, yes; the owner, no
    status, body, _ = seen["admin"].call("POST", "/api/people/owner?lang=en", {"telegram_id": STRANGER, "name": "Aziz"})
    assert status == 403
    assert seen["egasi"].call("GET", "/api/people?lang=en")[1]["can_owner"] is True
    status, body, _ = seen["egasi"].call("POST", "/api/people/owner?lang=en", {"telegram_id": STRANGER, "name": "Aziz Karimov"})
    assert status == 200 and body["page"]["can_owner"] and body["page"]["members"][0]["name"] == "Aziz Karimov"
    (row,) = [json.loads(r["detail"]) for r in engine.store.query("SELECT detail FROM audit WHERE kind = 'people.owner_changed'")]
    assert (row["telegram_id"], row["username"], row["name"], row["user"]) == (STRANGER, "aziz_k", "Aziz Karimov", "egasi")
    assert seen["egasi"].call("POST", "/api/people/owner?lang=en", {"telegram_id": STRANGER})[0] == 409
