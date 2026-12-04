"""Telegram groups (docs/fronts.md → Groups): a group the bot is added to waits for the company's approval, silent;
approved on the Groups page, in the terminal or with the owner's button, it works only with the department it was
given — for everyone in it, the owner included — and a blocked group gets nothing (the bot leaves it). company.yaml
`groups:` is the source of truth, applied by the running bot without a restart."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from agentco import companyfile
from pydantic import ValidationError

from agentco import groups as registry
from agentco.apps.accounts.services import Auth
from agentco.apps.pages.services.groups import Groups, GroupsError
from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.envfile import write_env
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime.api import CompanyAPI
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.store import Store
from agentco.runtime.telegram import TelegramGateway, _message_of
from agentco.schema import CompanyConfig, Group
from agentco.switch import read_company, write_company
from test_auth import GOOD, Browser, site  # noqa: F401 (a fixture)
from test_permissions import MARKET, PEOPLE, OWNER, SUPPLY, HR

STRANGER = 900001
GROUP = {"id": -1001, "type": "supergroup", "title": "HR jamoasi"}
HEADER = "# Demo Burger — kept by hand\n# second line of the header"


@pytest.fixture(autouse=True)
def machine(tmp_path, monkeypatch):
    from agentco import service
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")


def company(tmp_path, replies=("Javob",), **extra):
    """Demo Burger with Finance switched on, its people (test_permissions), and `extra` keys in company.yaml."""
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["departments"]["moliya"] = True
    cfg["people"] = PEOPLE
    for key, value in extra.items():
        if key == "departments":
            cfg["departments"].update(value)
        else:
            cfg[key] = value
    folder = tmp_path / "client-demo"
    folder.mkdir(exist_ok=True)
    (folder / "company.yaml").write_text(HEADER + "\n\n" + yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, ScriptedLLM(list(replies) * 20), Store(), packages_path=[])
    api = CompanyAPI(engine, folder, owner_chat=str(OWNER))
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    gw.me, gw.sent = {"username": "demo_bot"}, []
    gw.call = lambda method, **p: gw.sent.append((method, p)) or {"message_id": len(gw.sent)}
    return gw, api, engine, folder


def user(uid, username=None, first="Aziz", last=""):
    return {"id": uid, "is_bot": False, "first_name": first, "last_name": last, "username": username}


def say(gw, uid, text, chat=GROUP, **more):
    return gw.route({"message_id": 9, "chat": chat, "from": user(uid), "text": text, **more})


def bot_added(n, by, chat=GROUP, old="left", new="member"):
    """The update Telegram sends when someone adds the bot to a group (or removes it: new="left"/"kicked")."""
    bot = {"id": 42, "is_bot": True, "first_name": "Demo", "username": "demo_bot"}
    return {"update_id": n, "my_chat_member": {"chat": chat, "from": by, "date": 1,
                                               "old_chat_member": {"status": old, "user": bot},
                                               "new_chat_member": {"status": new, "user": bot}}}


def press(n, uid, data, message_id=77):
    """A press on an inline button under a message the bot sent to `uid`'s private chat."""
    return {"update_id": n, "callback_query": {"id": f"cb{n}", "from": user(uid), "data": data,
                                               "message": {"message_id": message_id, "chat": {"id": uid, "type": "private"},
                                                           "date": 1}}}


def sent_to(gw, chat):
    return [p for m, p in gw.sent if m == "sendMessage" and str(p["chat_id"]) == str(chat) and p.get("text") != "⏳"]


def listed(folder):
    return companyfile.load(folder / "company.yaml")["groups"]


def system(engine):
    return engine.llm.calls[-1]["system"][0]["text"]


# ------------------------------------------------------------------ waiting for approval

def test_a_bot_added_to_a_group_waits_silently_and_the_owner_is_told_once(tmp_path):
    gw, api, engine, folder = company(tmp_path)
    gw.handle_updates([bot_added(1, user(OWNER, "otabek", "Otabek", "Zairov"))], wait=True)
    (entry,) = listed(folder)
    assert {k: entry[k] for k in ("chat", "title", "front", "status", "added_by")} == {
        "chat": "-1001", "title": "HR jamoasi", "front": "main", "status": "pending", "added_by": "Otabek Zairov (@otabek) · 1"}
    assert entry["added_at"].startswith("20") and entry["added_at"].endswith("+05:00")       # the company's clock
    (notice,) = sent_to(gw, -1001)                                                             # once, in the company's language
    assert "tasdiqlashini kutyapti" in notice["text"] and "Demo Burger" in notice["text"]
    (owner,) = sent_to(gw, OWNER)
    assert "HR jamoasi" in owner["text"] and "Otabek Zairov (@otabek) · 1" in owner["text"] and "Guruhlar" in owner["text"]
    buttons = [b for row in owner["reply_markup"]["inline_keyboard"] for b in row]
    assert {"text": "HR Departamenti", "callback_data": "grp:ok:-1001:hr"} in buttons
    assert buttons[-1]["callback_data"] == "grp:no:-1001" and all(len(b["callback_data"]) <= 64 for b in buttons)
    before = len(gw.sent)
    for uid in (OWNER, STRANGER, HR):                                       # pending: nothing for anyone, the owner too
        assert say(gw, uid, "@demo_bot salom, kim kasal?") is None
        assert say(gw, uid, "/hr ta'til jadvali") is None
    assert not engine.llm.calls and len(sent_to(gw, -1001)) == 1 and len(gw.sent) == before
    kinds = [r["kind"] for r in engine.store.query("SELECT kind FROM audit")]
    assert kinds.count("people.group_added") == 1


def test_a_group_that_writes_first_is_listed_too_and_hears_once(tmp_path):
    gw, api, engine, folder = company(tmp_path)
    other = {"id": -2002, "type": "group", "title": "Oshxona"}
    assert say(gw, STRANGER, "@demo_bot salom", chat=other) is None
    assert say(gw, STRANGER, "@demo_bot salom?", chat=other) is None
    assert [g["status"] for g in listed(folder)] == ["pending"] and len(sent_to(gw, -2002)) == 1
    assert not engine.llm.calls


def test_a_new_api_without_a_company_folder_answers_no_group(tmp_path):
    gw, api, engine, folder = company(tmp_path)
    api.company_dir = None                                                    # nowhere to list it: silent, nothing written
    assert say(gw, OWNER, "@demo_bot salom") is None and not gw.sent and not engine.llm.calls


# ------------------------------------------------------------------ approved: one department, for everyone there

def test_the_owner_approves_with_a_button_and_the_group_reaches_only_its_department(tmp_path):
    gw, api, engine, folder = company(tmp_path, replies=("HR javobi",))
    gw.handle_updates([bot_added(1, user(OWNER))], wait=True)
    gw.handle_updates([press(2, HR, "grp:ok:-1001:hr")], wait=True)              # not the owner: refused
    assert sent_to(gw, HR)[-1]["text"].startswith("Guruhlarni faqat kompaniya egasi")
    assert listed(folder)[0]["status"] == "pending"
    gw.handle_updates([press(3, OWNER, "grp:ok:-1001:hr")], wait=True)
    assert sent_to(gw, OWNER)[-1]["text"] == "✅ «HR jamoasi» guruhi tasdiqlandi: endi u yerda faqat HR Departamenti javob beradi."
    assert ("editMessageReplyMarkup", {"chat_id": str(OWNER), "message_id": 77, "reply_markup": {"inline_keyboard": []}}) in gw.sent
    assert sent_to(gw, -1001)[-1]["text"].startswith("✅ Guruh tasdiqlandi: bu yerda HR Departamenti javob beradi.")
    g = listed(folder)[0]
    assert (g["status"], g["department"]) == ("approved", "hr")
    rows = [json.loads(r["detail"]) | {"agent": r["agent"]} for r in
            engine.store.query("SELECT agent, detail FROM audit WHERE kind = 'people.group_approved'")]
    assert rows == [{"chat": "-1001", "title": "HR jamoasi", "front": "main", "department": "hr", "via": "telegram",
                     "agent": "Otabek"}]

    assert say(gw, STRANGER, "@demo_bot kim kasal?") == "HR javobi"               # someone not in people: HR answers
    assert "hr.head" in system(engine)
    assert "This group works only with HR Departamenti" in engine.llm.calls[-1]["messages"][0]["content"]
    calls = len(engine.llm.calls)
    for uid in (OWNER, SUPPLY, STRANGER):                                         # finance in the HR group: no one, the owner too
        out = say(gw, uid, "/moliya bugungi kassa qoldig'i")
        assert out == "Bu guruh faqat HR Departamenti uchun. Boshqa bo'limlarga bot bilan shaxsiy chatda yozing."
        assert say(gw, uid, "@demo_bot /taminot un qoldig'i").startswith("Bu guruh faqat HR Departamenti uchun")
    assert len(engine.llm.calls) == calls                                          # nothing reached a model
    assert say(gw, OWNER, "@demo_bot ta'til jadvali?") == "HR javobi" and "hr.head" in system(engine)

    engine.llm = ScriptedLLM([{"tool": "notify", "input": {"to": "moliya.head", "text": "kassa?"}}, "Faqat HR."])
    assert say(gw, OWNER, "@demo_bot kassadagi pulni moliyadan so'rab ber") == "Faqat HR."   # the owner's work too
    results = [b["content"] for m in engine.llm.calls[-1]["messages"] if m["role"] == "user" and isinstance(m["content"], list)
               for b in m["content"] if b.get("type") == "tool_result"]
    assert "you can notify only" in results[0]
    assert say(gw, OWNER, "/start") and "/hr" in say(gw, OWNER, "/help") and "/moliya" not in say(gw, OWNER, "/help")


def test_a_group_given_one_agent_sends_plain_questions_to_it(tmp_path):
    gw, api, engine, folder = company(tmp_path, replies=("Rekruter javobi",))
    registry.approve(folder, "-1001", "hr", agent="hr.recruiter", title="HR jamoasi")
    assert say(gw, STRANGER, "@demo_bot vakansiyalar?") == "Rekruter javobi" and "hr.recruiter" in system(engine)
    assert say(gw, STRANGER, "/hr kim kasal?") == "Rekruter javobi" and "hr.head" in system(engine)   # within HR


def test_block_silences_the_group_and_the_bot_leaves(tmp_path):
    gw, api, engine, folder = company(tmp_path)
    registry.approve(folder, "-1001", "hr", title="HR jamoasi")
    gw.handle_updates([press(1, OWNER, "grp:no:-1001")], wait=True)
    assert sent_to(gw, OWNER)[-1]["text"].startswith("🚫 «HR jamoasi» guruhi bloklandi")
    assert ("leaveChat", {"chat_id": -1001}) in gw.sent and listed(folder)[0]["status"] == "blocked"
    gw.sent.clear()
    assert say(gw, OWNER, "@demo_bot salom") is None and not engine.llm.calls
    assert gw.sent == [("leaveChat", {"chat_id": -1001})]                      # still there: it leaves again, says nothing
    gw.handle_updates([bot_added(2, user(OWNER), old="member", new="left")], wait=True)
    assert listed(folder)[0]["status"] == "blocked"                              # leaving keeps it blocked
    gw.sent.clear()
    gw.handle_updates([bot_added(3, user(STRANGER))], wait=True)                 # someone adds it again: it leaves
    assert gw.sent == [("leaveChat", {"chat_id": -1001})] and listed(folder)[0]["status"] == "blocked"


def test_removed_from_a_group_it_is_left_and_added_again_it_waits_again(tmp_path):
    gw, api, engine, folder = company(tmp_path)
    registry.approve(folder, "-1001", "hr", title="HR jamoasi")
    gw.handle_updates([bot_added(1, user(OWNER), old="member", new="kicked")], wait=True)
    assert listed(folder)[0]["status"] == "left" and not gw.sent
    gw.handle_updates([bot_added(2, user(STRANGER, "kimdir", "Kimdir"))], wait=True)
    g = listed(folder)[0]
    assert (g["status"], g["department"], g["added_by"]) == ("pending", "hr", "Kimdir (@kimdir) · 900001")
    assert len(sent_to(gw, -1001)) == 1 and len(sent_to(gw, OWNER)) == 1          # a new notice, and the owner told again


def test_a_group_that_becomes_a_supergroup_keeps_what_it_had(tmp_path):
    gw, api, engine, folder = company(tmp_path, replies=("HR javobi",))
    registry.approve(folder, "-55", "hr", title="HR")
    old, new = {"id": -55, "type": "group", "title": "HR"}, {"id": -1009, "type": "supergroup", "title": "HR"}
    gw.route({"message_id": 1, "chat": new, "from": user(OWNER), "migrate_from_chat_id": -55})
    gw.route({"message_id": 2, "chat": old, "from": user(OWNER), "migrate_to_chat_id": -1009})
    assert [(g["chat"], g["status"]) for g in listed(folder)] == [("-1009", "approved")] and not gw.sent
    assert say(gw, STRANGER, "@demo_bot salom", chat=new) == "HR javobi"


def test_the_old_setup_links_still_work_as_approved_groups(tmp_path):
    gw, api, engine, folder = company(tmp_path, replies=("HR javobi",), departments={"hr": {"enabled": True, "telegram_chat": "-500"}})
    group = {"id": -500, "type": "group", "title": "HR"}
    assert api.group("main", "-500") == {"chat": "-500", "front": "main", "title": "", "status": "approved",
                                         "department": "hr", "agent": None, "source": "setup"}
    assert say(gw, STRANGER, "@demo_bot kim kasal?", chat=group) == "HR javobi" and "hr.head" in system(engine)
    assert say(gw, SUPPLY, "/taminot qoldiq", chat=group).startswith("Bu guruh faqat HR Departamenti uchun")
    assert not (folder / "company.yaml").read_text().count("groups:")              # nothing listed: it was approved already
    view = Groups(folder, MARKET).overview("en")
    (row,) = view["groups"]
    assert (row["chat"], row["status"], row["source"], row["department"]) == ("-500", "approved", "setup", "hr")
    with pytest.raises(GroupsError) as err:
        Groups(folder, MARKET).remove({"chat": "-500", "front": "main"}, "en")
    assert err.value.code == "groups.linked"
    Groups(folder, MARKET).block({"chat": "-500", "front": "main"}, "en")          # an entry of its own wins over the link
    api.reload_people()
    assert say(gw, STRANGER, "@demo_bot salom", chat=group) is None and ("leaveChat", {"chat_id": -500}) in gw.sent


# ------------------------------------------------------------------ company.yaml

def test_company_yaml_keeps_its_other_keys_and_header_and_the_plan_checks_groups(tmp_path):
    gw, api, engine, folder = company(tmp_path, voice={"agents": [], "terms": ["QQS"]})
    before = companyfile.load(folder / "company.yaml")
    entry, new = registry.add_pending(folder, "-1001", "HR jamoasi", added_by="Otabek · 1")
    assert new and not registry.add_pending(folder, "-1001", "HR jamoasi")[1]   # once
    registry.approve(folder, -1001, "hr", agent="hr.recruiter")
    registry.add_pending(folder, "-77", "Kassa")
    registry.block(folder, "-77")
    registry.unblock(folder, "-77")
    text = (folder / "company.yaml").read_text()
    assert text.startswith(HEADER + "\n\n")
    assert "groups:" not in text                                                   # the company's own data: beside it
    after = companyfile.load(folder / "company.yaml")
    assert {k: v for k, v in after.items() if k != "groups"} == before
    assert [(g["chat"], g["status"], g.get("department"), g.get("agent")) for g in after["groups"]] == [
        ("-1001", "approved", "hr", "hr.recruiter"), ("-77", "pending", None, None)]
    after["groups"][0]["features"] = {"attendance": {"enabled": True}}             # a package's feature (attendance)
    cat = load_catalog(MARKET)
    plan = resolve(cat, CompanyConfig(**after))
    assert plan.ok and [w for w in plan.warnings if "Group" in w] == [
        "Group 'HR jamoasi' (-1001): the feature 'attendance' comes with the package attendance-checkin, which is not "
        "installed (./bin/agentco add attendance-checkin); it does nothing there"]
    with_it = {**after, "packages": {**(after.get("packages") or {}), "attendance-checkin": True}}
    assert not any("Group" in w for w in resolve(cat, CompanyConfig(**with_it)).warnings)
    with pytest.raises(registry.GroupError) as err:
        registry.unblock(folder, "-77")
    assert err.value.code == "groups.not_blocked"
    with pytest.raises(registry.GroupError) as err:
        registry.approve(folder, "-77", "hr", agent="moliya.head")
    assert err.value.code == "groups.agent"
    with pytest.raises(registry.GroupError) as err:
        registry.approve(folder, "-77", "nowhere", known={"hr": ["hr.head"]})
    assert err.value.code == "groups.department"
    registry.remove(folder, "-77")
    assert [g["chat"] for g in listed(folder)] == ["-1001"]

    for bad in ({"chat": "-1", "status": "approved"}, {"chat": "abc"}, {"chat": "-1", "department": "hr", "agent": "moliya.head"},
                {"chat": "-1", "features": ["attendance"]}, {"chat": "-1", "status": "maybe"}):
        with pytest.raises(ValidationError):
            Group(**bad)
    assert Group(chat=-100123).chat == "-100123"
    twice = {**after, "groups": [after["groups"][0], after["groups"][0]]}
    assert any("listed twice" in e for e in resolve(cat, CompanyConfig(**twice)).errors)
    gone = {**after, "groups": [{"chat": "-5", "status": "approved", "department": "yuridik"},
                                {"chat": "-6", "front": "nobot", "status": "pending"}]}
    warnings = resolve(cat, CompanyConfig(**gone)).warnings
    assert any("'yuridik' is not installed" in w for w in warnings) and any("'nobot'" in w for w in warnings)


def test_the_running_bot_applies_a_change_made_elsewhere_without_a_restart(tmp_path):
    import os
    gw, api, engine, folder = company(tmp_path, replies=("HR javobi",))
    assert say(gw, STRANGER, "@demo_bot salom") is None                         # listed as pending by the bot
    Groups(folder, MARKET).approve({"chat": "-1001", "front": "main", "department": "hr"}, "en")   # the page, another process
    os.utime(folder / "company.yaml", ns=(1, 1))                                 # a file time that surely differs
    assert say(gw, STRANGER, "@demo_bot salom") == "HR javobi"
    assert gw.chat_to_agent == {"-1001": "hr.head"}


# ------------------------------------------------------------------ the Groups page

@pytest.fixture()
def page(tmp_path):
    gw, api, engine, folder = company(tmp_path, fronts={"hrbot": {"entry": "hr", "reach": ["hr"], "label": "HR bot"}})
    write_env(folder / ".env", {"TELEGRAM_BOT_TOKEN": "main-token", "HRBOT_BOT_TOKEN": "hr-token"})
    told = []
    groups = Groups(folder, MARKET, telegram=lambda token, method, **p: told.append((token, method, p)))
    registry.add_pending(folder, "-1001", "HR jamoasi", added_by="Otabek · 1")
    registry.add_pending(folder, "-2002", "Ta'minot", front="hrbot")
    header, data = read_company(folder / "company.yaml")
    data["groups"][0]["added_at"], data["groups"][1]["added_at"] = "2026-10-15T09:00:00+05:00", "2026-10-15T10:00:00+05:00"
    write_company(folder / "company.yaml", header, data)
    return groups, folder, told, gw


def test_the_page_lists_waiting_groups_first_and_approves_within_what_each_bot_reaches(page):
    groups, folder, told, gw = page
    registry.approve(folder, "-3003", "taminot", title="Omborchilar")
    view = groups.overview("en")
    assert [(g["chat"], g["status"], g["front"]) for g in view["groups"]] == [
        ("-2002", "pending", "hrbot"), ("-1001", "pending", "main"), ("-3003", "approved", "main")]   # newest waiting first
    assert view["counts"] == {"pending": 2, "approved": 1, "blocked": 0, "left": 0}
    assert view["groups"][2]["department_name"] == "Procurement" and view["groups"][1]["added_by"] == "Otabek · 1"
    fronts = {f["id"]: f for f in view["fronts"]}
    assert fronts["hrbot"]["departments"] == ["hr"] and "moliya" in fronts["main"]["departments"]
    hr = next(d for d in view["departments"] if d["id"] == "hr")
    assert {"id": "hr.recruiter", "name": "Rekruter", "persona": "Rauf"} in hr["agents"] or \
        any(a["id"] == "hr.recruiter" for a in hr["agents"])

    for body, code in (({"chat": "-2002", "front": "hrbot", "department": "moliya"}, "groups.reach"),     # the HR bot: HR only
                       ({"chat": "-1001", "front": "main", "department": ""}, "groups.no_department"),
                       ({"chat": "-1001", "front": "main", "department": "nowhere"}, "groups.department"),
                       ({"chat": "-1001", "front": "main", "department": "hr", "agent": "moliya.head"}, "groups.agent"),
                       ({"chat": "-9", "front": "main", "department": "hr"}, "groups.missing"),
                       ({"chat": "x", "front": "main", "department": "hr"}, "groups.chat")):
        with pytest.raises(GroupsError) as err:
            groups.approve(body, "en")
        assert err.value.code == code
    done = groups.approve({"chat": "-1001", "front": "main", "department": "hr", "agent": "hr.recruiter"}, "en")
    assert done["told"] and done["message"] == "«HR jamoasi» is approved: only HR answers there. The group was told in Telegram."
    token, method, params = told[-1]
    assert (token, method, params["chat_id"]) == ("main-token", "sendMessage", -1001) and "HR Departamenti" in params["text"]
    assert groups.approve({"chat": "-1001", "front": "main", "department": "moliya"}, "uz")["message"] == \
        "«HR jamoasi» endi Moliya Departamenti bilan ishlaydi."
    done = groups.block({"chat": "-2002", "front": "hrbot"}, "en")
    assert done["left"] and told[-1] == ("hr-token", "leaveChat", {"chat_id": -2002})
    assert groups.unblock({"chat": "-2002", "front": "hrbot"}, "en")["message"] == "«Ta'minot» is waiting for approval again."
    assert groups.remove({"chat": "-2002", "front": "hrbot"}, "en")["message"] == "«Ta'minot» is off the list."
    assert [g["chat"] for g in groups.overview("en")["groups"]] == ["-1001", "-3003"]


def test_only_people_who_may_manage_people_see_and_change_groups_and_every_change_is_audited(site):  # noqa: F811
    server, engine, _ = site
    auth = Auth(engine.store)
    for name, role in (("egasi", "owner"), ("admin", "admin"), ("kuzatuvchi", "viewer")):
        auth.accounts.create(name, GOOD, roles=[role])
    from agentco.apps.core.site import current
    folder = current().company_dir
    registry.add_pending(folder, "-1001", "HR jamoasi", added_by="Otabek · 1")
    seen = {}
    for name in ("kuzatuvchi", "admin", "egasi"):
        b = Browser(server)
        assert b.call("POST", "/api/auth/login", {"login": name, "password": GOOD})[0] == 200
        seen[name] = (b, b.call("GET", "/api/groups?lang=en"))
    assert seen["kuzatuvchi"][1][0] == 403 and seen["admin"][1][0] == 200
    viewer, owner = seen["kuzatuvchi"][0], seen["egasi"][0]
    assert viewer.call("POST", "/api/groups/approve?lang=en", {"chat": "-1001", "front": "main", "department": "hr"})[0] == 403
    assert owner.call("POST", "/api/groups/approve?lang=en", {"chat": "-1001", "front": "main", "department": "hr"},
                      csrf=False)[0] == 403                                      # no CSRF header: refused
    status, body, _ = owner.call("POST", "/api/groups/approve?lang=en", {"chat": "-1001", "front": "main", "department": "hr"})
    assert status == 200 and body["page"]["counts"]["approved"] == 1 and not body["told"]   # no bot token here: not told
    assert body["message"] == "«HR jamoasi» is approved: only HR answers there."
    status, body, _ = owner.call("POST", "/api/groups/approve?lang=en", {"chat": "-1001", "front": "main", "department": "nowhere"})
    assert status == 400 and body["code"] == "groups.department"
    assert owner.call("POST", "/api/groups/block?lang=en", {"chat": "-1001", "front": "main"})[0] == 200
    assert owner.call("POST", "/api/groups/nothing?lang=en", {})[0] == 404
    assert owner.call("GET", "/api/groups/block?lang=en")[0] == 404                   # another method: as the pages always answer
    rows = [(r["kind"], json.loads(r["detail"])) for r in
            engine.store.query("SELECT kind, detail FROM audit WHERE kind LIKE 'people.group_%' ORDER BY id")]
    assert rows == [("people.group_approved", {"chat": "-1001", "front": "main", "title": "HR jamoasi", "department": "hr",
                                               "told": False, "user": "egasi", "ip": "127.0.0.1"}),
                    ("people.group_blocked", {"chat": "-1001", "front": "main", "title": "HR jamoasi", "left": False,
                                              "user": "egasi", "ip": "127.0.0.1"})]


# ------------------------------------------------------------------ the terminal

def test_the_terminal_lists_approves_and_blocks_groups(tmp_path, capsys):
    from agentco import cli
    gw, api, engine, folder = company(tmp_path)
    registry.add_pending(folder, "-1001", "HR jamoasi", added_by="Otabek · 1")
    args = ["--company", str(folder)]
    assert cli.main(["groups"] + args) == 0
    out = capsys.readouterr().out
    assert "Telegram groups (1):" in out and "HR jamoasi  (-1001)" in out and "waiting for approval" in out
    assert cli.main(["groups", "approve", "-1001", "--department", "nowhere"] + args) == 1
    assert "not installed" in capsys.readouterr().out
    assert cli.main(["groups", "approve", "-1001", "--department", "hr", "--agent", "hr.recruiter"] + args) == 0
    assert "only HR answers there" in capsys.readouterr().out
    assert (listed(folder)[0]["department"], listed(folder)[0]["agent"]) == ("hr", "hr.recruiter")
    assert cli.main(["groups", "block", "-1001"] + args) == 0 and listed(folder)[0]["status"] == "blocked"
    assert cli.main(["groups", "unblock", "-1001"] + args) == 0 and listed(folder)[0]["status"] == "pending"
    assert cli.main(["groups", "block"] + args) == 1 and "chat id" in capsys.readouterr().out


def test_buttons_and_member_updates_are_read_as_the_bot_expects():
    assert _message_of(press(1, OWNER, "grp:ok:-1001:hr"))["text"] == "/group_approve -1001 hr"
    assert _message_of(press(1, OWNER, "grp:no:-1001"))["text"] == "/group_block -1001"
    assert _message_of(press(1, OWNER, "grp:ok:-1001")) is None and _message_of(press(1, OWNER, "grp:no:-1001:hr")) is None
    assert _message_of(press(1, OWNER, "grp:ok:1001:hr")) is None                   # a group's id is negative
    change = _message_of(bot_added(1, user(OWNER)))
    assert change["member_change"] == {"old": "left", "new": "member"} and change["chat"] == GROUP
