"""Who may ask whom. A person's `can_ask` (departments, agents, "*") decides whom they reach — directly, and through the
agents working for them: delegation, notify and recall keep to the same limit, so asking one agent never opens another
department. The owner reaches everyone. Registration (invites) always says whom a new person may ask."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import yaml

from agentco import companyfile

from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime.api import CompanyAPI, FrontError
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.store import Store
from agentco.runtime.telegram import TelegramGateway
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
OWNER, DIRECTOR, SUPPLY, HR, BUYER, OLD = 1, 2, 3, 4, 5, 6
PEOPLE = [
    {"name": "Otabek", "telegram_id": OWNER, "owner": True},
    {"name": "Dilshod", "telegram_id": DIRECTOR, "role": "Bosh direktor", "can_ask": "*"},
    {"name": "Sardor", "telegram_id": SUPPLY, "role": "Ta'minot direktori", "can_ask": ["taminot", "data"], "approver_for": ["taminot"]},
    {"name": "Aziz", "telegram_id": HR, "role": "HR menejeri", "can_ask": ["hr"]},
    {"name": "Kamola", "telegram_id": BUYER, "role": "Xaridor", "can_ask": ["taminot.category-buyer#ingredientlar"]},
    {"name": "Eski", "telegram_id": OLD, "role": "Kassir"},                     # added before permissions: can ask everyone
]


@pytest.fixture(autouse=True)
def machine(tmp_path, monkeypatch):
    from agentco import service
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")


def company(tmp_path, people=PEOPLE, fronts=None, replies=("OK",)):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["people"], cfg["fronts"] = people, fronts or {}
    folder = tmp_path / "client-demo"
    folder.mkdir(exist_ok=True)
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, ScriptedLLM(list(replies) * 20), Store(), packages_path=[])
    return CompanyAPI(engine, folder, owner_chat=str(OWNER)), engine, plan


def test_the_plan_points_out_people_who_can_ask_everyone_and_unknown_names(tmp_path):
    people = PEOPLE + [{"name": "Nodira", "telegram_id": 7, "can_ask": ["moliya", "hr"]}]    # moliya is off in fast-food
    _, _, plan = company(tmp_path, people=people)
    assert any(w.startswith("Eski: no `can_ask`") for w in plan.warnings)
    assert any("Nodira: can_ask 'moliya' is not an installed" in w for w in plan.warnings)
    assert not any(w.startswith(("Dilshod", "Sardor", "Otabek")) for w in plan.warnings)


def test_whom_each_person_may_ask(tmp_path):
    api, engine, _ = company(tmp_path)
    who = {pid: api.person(telegram_id=pid) for pid in (OWNER, DIRECTOR, SUPPLY, HR, BUYER, OLD)}
    assert api.can_ask(who[OWNER]) is None and api.can_ask(who[DIRECTOR]) is None and api.can_ask(who[OLD]) is None
    supply = api.can_ask(who[SUPPLY])
    assert {"taminot.head", "taminot.category-buyer#ingredientlar", "data.head", "data.intake"} <= supply
    assert not any(a.startswith(("hr.", "sifat.", "leadership.")) for a in supply)
    assert api.can_ask(who[HR]) == {a for a in engine.agents if a.startswith("hr.")}
    assert api.can_ask(who[BUYER]) == {"taminot.category-buyer#ingredientlar"}
    assert api.expand(["taminot.head"]) == {a for a in engine.agents if a.startswith("taminot.")}      # a manager and their team
    assert api.expand(["leadership.coo"]) == set(engine.agents) - {"leadership.ceo"}                  # the COO: everyone below
    assert api.expand(["category-buyer"]) == {"taminot.category-buyer#ingredientlar", "taminot.category-buyer#qadoq"}


def test_the_main_bot_keeps_everyone_to_what_they_may_ask(tmp_path):
    api, engine, _ = company(tmp_path, replies=("Javob",))
    calls = []
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    gw.me, gw.call = {"username": "demo_bot"}, (lambda method, **p: calls.append((method, p)) or {"message_id": 1})
    dm = lambda uid, text: gw.route({"message_id": 3, "chat": {"id": uid, "type": "private"}, "from": {"id": uid}, "text": text})  # noqa: E731
    first = lambda: engine.llm.calls[-1]["system"][0]["text"]                  # noqa: E731
    assert dm(HR, "Kecha kim kelmadi?") == "Javob" and "hr.head" in first()                 # plain text: his own department, not the COO
    assert "They may only be helped by: HR" in engine.llm.calls[-1]["messages"][0]["content"]
    out = dm(HR, "/taminot bugungi qoldiq")
    assert out.startswith("Sizda bunga ruxsat yo'q") and "/hr" in out and "/taminot" not in out
    assert dm(HR, "/agent coo hisobot") .startswith("Sizda bunga ruxsat yo'q")              # the COO would open everything
    assert dm(SUPPLY, "/data qoldiqlar") == "Javob" and "data.head" in first()
    assert dm(BUYER, "Un narxi?") == "Javob" and "taminot.category-buyer#ingredientlar" in first()
    assert dm(BUYER, "/taminot hisobot").startswith("Sizda bunga ruxsat yo'q")              # not even her own manager
    assert dm(OWNER, "Umumiy holat?") == "Javob" and "leadership.coo" in first()
    assert dm(DIRECTOR, "/sifat tekshiruvlar") == "Javob" and "sifat.head" in first()
    help_hr = dm(HR, "/help")
    assert "/hr" in help_hr and "/rauf" in help_hr and "/taminot" not in help_hr and "/coo" not in help_hr
    menus = {p["scope"]["chat_id"]: [c["command"] for c in p["commands"]] for m, p in calls if m == "setMyCommands" and "scope" in p}
    assert "hr" in menus[HR] and "taminot" not in menus[HR]                                  # his own "/" menu
    gw.register_commands()                                                                    # on start: everyone's menu
    menus = {p["scope"]["chat_id"]: [c["command"] for c in p["commands"]] for m, p in calls if m == "setMyCommands" and "scope" in p}
    assert set(menus) >= {SUPPLY, HR, BUYER} and "data" in menus[SUPPLY] and "hr" not in menus[SUPPLY]
    assert ("deleteMyCommands", {"scope": {"type": "chat", "chat_id": DIRECTOR}}) in calls   # no limits: the bot's own menu


def test_delegation_notify_and_recall_keep_to_the_same_limit(tmp_path):
    api, engine, _ = company(tmp_path)
    engine.llm = ScriptedLLM([{"tool": "delegate", "input": {"to": "taminot.head", "task": "qoldiqlar"}},
                              {"tool": "notify", "input": {"to": "taminot.head", "text": "salom"}},
                              {"tool": "recall", "input": {"query": "narx"}}, "Bajarib bo'lmadi."])
    engine.store.remember("taminot.head", "taminot", "Un narxi 400 000")
    engine.store.remember("hr.head", "hr", "Oshpaz narxi kelishildi")
    turn = engine.run("leadership.coo", "Ta'minotdan qoldiqlarni ol", allowed={"leadership.coo"} | {a for a in engine.agents if a.startswith("hr.")})
    results = [b["content"] for m in engine.llm.calls[-1]["messages"] if m["role"] == "user" and isinstance(m["content"], list)
               for b in m["content"] if b.get("type") == "tool_result"]
    assert "not available to the person you are working for" in results[0]
    assert "you can notify only" in results[1]
    assert "Oshpaz" in results[2] and "Un narxi" not in results[2]                            # only notes of departments they reach
    assert turn.text == "Bajarib bo'lmadi." and engine.allowed() is None                      # the limit ends with the run
    kinds = [r["kind"] for r in engine.store._all("SELECT kind FROM audit")]
    assert "delegate_denied" in kinds and "notify_denied" in kinds
    engine.llm = ScriptedLLM([{"tool": "delegate", "input": {"to": "taminot.head", "task": "qoldiqlar"}}, "Qoldiq: 40", "Tayyor"])
    assert engine.run("leadership.coo", "Qoldiqlar?").text == "Tayyor"                         # no limit (owner, schedules)


def test_approved_groups_open_their_own_department_and_nothing_more(tmp_path):
    from agentco.groups import approve
    api, engine, _ = company(tmp_path, replies=("Guruh javobi",))
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    gw.me, gw.call = {"username": "demo_bot"}, (lambda method, **p: {"message_id": 1})
    approve(api.company_dir, "-100", "hr", title="HR")                                        # the HR department's group
    say = lambda uid, text: gw.route({"message_id": 9, "chat": {"id": -100, "type": "group"}, "from": {"id": uid}, "text": text})  # noqa: E731
    assert say(999, "@demo_bot kim kasal?") == "Guruh javobi" and "hr.head" in engine.llm.calls[-1]["system"][0]["text"]
    assert say(SUPPLY, "@demo_bot ta'til jadvali?") == "Guruh javobi"                         # Sardor is in the HR group: HR opens
    calls = len(engine.llm.calls)
    for uid in (999, SUPPLY, OWNER):                                                          # HR only, for everyone there
        assert say(uid, "/taminot qoldiq").startswith("Bu guruh faqat HR Departamenti uchun")
        assert say(uid, "/data qoldiq").startswith("Bu guruh faqat HR Departamenti uchun")
    assert len(engine.llm.calls) == calls


def test_registration_says_whom_a_person_may_ask(tmp_path):
    api, engine, _ = company(tmp_path, people=[PEOPLE[0]], fronts={"hr": {"entry": "hr", "reach": ["hr"], "label": "HR bot"}})
    main = TelegramGateway(engine, "t1", owner_chat=str(OWNER), api=api)
    hr = TelegramGateway(engine, "t2", owner_chat=str(OWNER), front="hr", api=api)
    for gw in (main, hr):
        gw.me, gw.call = {"username": f"demo_{gw.front}_bot"}, (lambda method, **p: {"message_id": 1})
    dm = lambda gw, uid, text: gw.route({"message_id": 3, "chat": {"id": uid, "type": "private"}, "from": {"id": uid, "first_name": "X"},  # noqa: E731
                                         "text": text})
    assert "Foydalanish: /invite" in dm(main, OWNER, "/invite Sardor Aliyev, Ta'minot direktori")
    assert "Topilmadi: moliya" in dm(main, OWNER, "/invite Sardor Aliyev, Ta'minot direktori, taminot moliya")
    reply = dm(main, OWNER, "/invite Sardor Aliyev, Ta'minot direktori, /taminot /data")
    code = reply.split("start=")[1].split()[0]
    dm(main, 30, f"/start {code}")
    assert api.person(telegram_id=30)["can_ask"] == ["taminot", "data"]
    everyone = dm(main, OWNER, "/invite Dilshod, Direktor, hammasi")
    dm(main, 31, f"/start {everyone.split('start=')[1].split()[0]}")
    assert api.person(telegram_id=31)["can_ask"] == "*"
    on_hr = dm(hr, OWNER, "/invite Aziz, HR menejeri")                                        # the HR bot: HR by default
    dm(hr, 32, f"/start {on_hr.split('start=')[1].split()[0]}")
    aziz = api.person(telegram_id=32)
    assert aziz["can_ask"] == ["hr"] and aziz["fronts"] == ["hr"]
    assert "Topilmadi: taminot" in dm(hr, OWNER, "/invite Nodira, HR, taminot")               # outside what the HR bot reaches


def test_cli_sets_and_shows_what_people_may_ask(tmp_path, capsys):
    from agentco import cli
    api, engine, _ = company(tmp_path)
    folder = api.company_dir
    company_args = ["--company", str(folder)]
    assert cli.main(["people", "set", "Eski", "--can-ask", "sifat,/data"] + company_args) == 0
    assert "Eski" in capsys.readouterr().out
    assert next(p for p in companyfile.load(folder / "company.yaml")["people"] if p["name"] == "Eski")["can_ask"] == ["sifat", "data"]
    assert cli.main(["people", "set", "Eski", "--can-ask", "nowhere"] + company_args) == 1
    assert "nowhere" in capsys.readouterr().out
    assert cli.main(["people", "set", "Otabek", "--can-ask", "hr"] + company_args) == 1                 # the owner: always everyone
    assert cli.main(["people", "set", "Aziz", "--can-ask", "all", "--approver", "hr"] + company_args) == 0
    person = next(p for p in companyfile.load(folder / "company.yaml")["people"] if p["name"] == "Aziz")
    assert person["can_ask"] == "*" and person["approver_for"] == ["hr"]
    assert cli.main(["people"] + company_args) == 0
    listing = capsys.readouterr().out
    assert "can ask: taminot, data" in listing and "can ask: sifat, data" in listing and "can ask: everyone" in listing


def test_the_api_applies_the_signed_in_persons_limits(tmp_path):
    from agentco.runtime.http_api import HttpFront
    key = "k" * 32
    api, engine, _ = company(tmp_path, replies=("API javobi",),
                             fronts={"app": {"type": "api", "entry": "coo", "reach": ["coo", "taminot"], "port": 8300,
                                             "acts_for": "*"}})
    api.fronts["app"]["port"] = 0
    front = HttpFront(api, "app", key).start()
    try:
        client = httpx.Client(base_url=front.url, headers={"Authorization": f"Bearer {key}"}, timeout=10)
        mine = {a["id"] for a in client.get("/v1/agents", params={"user": "Sardor"}).json()["agents"]}
        assert mine and all(a.startswith("taminot.") for a in mine)                         # his, within the app's reach
        assert client.get("/v1/agents", params={"user": "Sardor"}).json()["entry"] == "taminot.head"
        assert client.post("/v1/ask", json={"text": "x", "user": "Sardor", "agent": "coo"}).json()["error"] == "forbidden"
        assert client.post("/v1/ask", json={"text": "Qoldiq?", "user": "Sardor"}).json()["agent"] == "taminot.head"
        assert client.post("/v1/ask", json={"text": "x", "user": "Aziz"}).json()["error"] == "access"      # HR only: nothing here
        engine.llm = ScriptedLLM([{"tool": "delegate", "input": {"to": "hr.head", "task": "x"}}, "Faqat ta'minot."])
        client.post("/v1/ask", json={"text": "HR dan so'ra"})                               # the app itself, entry COO
        denied = [r for r in engine.store._all("SELECT kind, detail FROM audit") if r["kind"] == "delegate_denied"]
        assert denied and "hr.head" in denied[0]["detail"]                                   # the app's reach limits the COO too
    finally:
        front.stop()


def test_an_invite_can_open_one_agent_of_a_department_and_agents_lists_only_what_a_person_may_ask(tmp_path):
    api, engine, _ = company(tmp_path, people=[PEOPLE[0]])
    gw = TelegramGateway(engine, "t1", owner_chat=str(OWNER), api=api)
    gw.me, gw.call = {"username": "demo_bot"}, (lambda method, **p: {"message_id": 1})
    dm = lambda uid, text: gw.route({"message_id": 3, "chat": {"id": uid, "type": "private"},  # noqa: E731
                                     "from": {"id": uid, "first_name": "X"}, "text": text})
    usage = dm(OWNER, "/invite Zarina Karimova")
    assert "hr.recruiter" in usage and "/agents" in usage                          # the help shows one agent, not just departments
    link = dm(OWNER, "/invite Zarina Karimova, Rekruter, hr.recruiter")
    dm(40, f"/start {link.split('start=')[1].split()[0]}")
    zarina = api.person(telegram_id=40)
    assert zarina["can_ask"] == ["hr.recruiter"]
    mine = dm(40, "/agents")
    assert "`hr.recruiter`" in mine and "hr.head" not in mine and "taminot" not in mine
    assert "`hr.head`" in dm(OWNER, "/agents") and "`taminot.head`" in dm(OWNER, "/agents")     # the owner sees everyone
    assert dm(999, "/agents").startswith("Salom! So'rovingiz")                              # a stranger: only that the
    assert dm(999, "/agents") is None                                                       # company got the request
    assert api.ask("main", "salom", person=zarina).agent == "hr.recruiter"
    with pytest.raises(FrontError):
        api.ask("main", "salom", person=zarina, agent="hr.head")                            # the rest of HR stays closed
    ceo_prompt = engine.system_blocks(engine.agents["leadership.ceo"])[0]["text"]
    assert "/invite First Last, role" in ceo_prompt and "/agents" in ceo_prompt             # they can tell the owner how
    assert "/invite" not in engine.system_blocks(engine.agents["hr.head"])[0]["text"]
    coo_line = next(l for l in ceo_prompt.splitlines() if l.startswith("- leadership.coo:"))      # what each report's team reads
    assert "its team reads:" in coo_line and "builtin:" not in coo_line
    assert set(engine.team_tools("hr.head")) <= set(engine.team_tools("leadership.coo"))       # a manager's team includes its reports'


def test_an_agent_knows_who_asks_and_what_they_were_given(tmp_path):
    """"What access do I have?" — the agent's instructions carry the asker's own rights (Bot users, Roles), in code."""
    api, engine, _ = company(tmp_path)
    sardor = api.person(telegram_id=SUPPLY)
    api.ask("main", "menga qanaqa ruxsat berilgan?", person=sardor)
    said = "\n".join(b["text"] for b in engine.llm.calls[-1]["system"])
    assert "Who is asking:" in said and "may ask:" in said
    assert "decides approvals for:" in said and "Ta'minot" in said
    with engine.asking(api.person(telegram_id=OWNER)):
        assert "the owner" in engine.asker_brief()
    assert engine.asker_brief() == ""                                                   # a schedule: nobody asks
