"""Fronts: one company API, many doors — the main bot, an HR bot, an owner-only CEO bot, an HTTP API for the client's
own apps. Access, reach and approvals are decided in one place (runtime/api.py) for every front."""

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
from agentco.runtime.http_api import HttpFront
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.store import Store
from agentco.runtime.telegram import TelegramGateway
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
OWNER, AZIZ, MALIKA = 1, 777, 888


@pytest.fixture(autouse=True)
def machine(tmp_path, monkeypatch):
    """The platform's pointer to "the current company", per test (never the real one)."""
    from agentco import service
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")
FRONTS = {"hr": {"entry": "hr", "reach": ["hr"], "label": "HR bot"},
          "ceo": {"entry": "ceo", "access": "owner", "label": "CEO bot"},
          "app": {"type": "api", "entry": "taminot", "reach": ["taminot", "data"], "label": "Supply app",
                  "acts_for": ["Malika", "Aziz"]}}


def company(tmp_path, fronts=FRONTS, people=None):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["fronts"] = fronts
    cfg["people"] = people if people is not None else [
        {"name": "Otabek", "telegram_id": OWNER, "owner": True},
        {"name": "Aziz", "telegram_id": AZIZ, "role": "HR menejeri", "fronts": ["hr"], "approver_for": ["hr"]},
        {"name": "Malika", "telegram_id": MALIKA, "role": "Ta'minot"}]
    folder = tmp_path / "client-demo"
    folder.mkdir()
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    return folder, json.loads(json.dumps(client_org(plan), default=str))


def api_for(tmp_path, replies=("OK",), **kw):
    folder, org = company(tmp_path, **kw)
    engine = Engine(org, ScriptedLLM(list(replies) * 10), Store(), packages_path=[])
    return CompanyAPI(engine, folder, owner_chat=str(OWNER)), engine


def test_the_main_bot_is_a_front_and_fronts_resolve_to_agents(tmp_path):
    _, org = company(tmp_path)
    fronts = org["fronts"]
    assert fronts["main"] == {"id": "main", "type": "telegram", "label": "Main bot", "entry": "leadership.coo", "reach": ["*"],
                              "access": "members", "concurrency": None, "token_env": "TELEGRAM_BOT_TOKEN"}
    assert fronts["hr"]["entry"] == "hr.head" and set(fronts["hr"]["reach"]) == {a for a in org["agents"] if a.startswith("hr.")}
    assert fronts["hr"]["token_env"] == "HR_BOT_TOKEN" and fronts["ceo"]["entry"] == "leadership.ceo"
    assert fronts["app"]["key_env"] == "APP_API_KEY" and fronts["app"]["port"] == 8300 and fronts["app"]["entry"] == "taminot.head"
    assert "leadership.coo" not in fronts["app"]["reach"] and "data.head" in fronts["app"]["reach"]


@pytest.mark.parametrize("fronts, error", [
    ({"HR": {}}, "lowercase"),
    ({"hr": {"entry": "nobody"}}, "not an installed department"),
    ({"hr": {"reach": ["hr", "nowhere"]}}, "reach 'nowhere'"),
    ({"hr": {"token_env": "TELEGRAM_BOT_TOKEN"}}, "use the same TELEGRAM_BOT_TOKEN"),
    ({"a": {"type": "api"}, "b": {"type": "api"}}, "both listen on 127.0.0.1:8300"),
    ({"a": {"type": "api", "port": 80}}, "between 1024 and 65535"),
])
def test_bad_fronts_are_caught_at_plan_time(fronts, error):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "X", "industry_pack": "fast-food"}}, cat)
    cfg["fronts"] = fronts
    plan = resolve(cat, CompanyConfig(**cfg))
    assert any(error in e for e in plan.errors), plan.errors


def test_a_person_limited_to_a_front_that_does_not_exist_is_an_error():
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "X", "industry_pack": "fast-food"}}, cat)
    cfg["people"] = [{"name": "Aziz", "telegram_id": 5, "fronts": ["hr"]}]
    assert any("front 'hr'" in e for e in resolve(cat, CompanyConfig(**cfg)).errors)


def test_who_may_use_a_front_and_who_it_reaches(tmp_path):
    api, engine = api_for(tmp_path)
    owner, aziz, malika = (api.person(telegram_id=i) for i in (OWNER, AZIZ, MALIKA))
    assert api.may_use("main", owner) and api.may_use("ceo", owner)
    assert api.may_use("hr", aziz) and not api.may_use("main", aziz)            # invited through the HR bot: only that bot
    assert api.may_use("main", malika) and api.may_use("hr", malika)            # no `fronts`: every members front
    assert not api.may_use("ceo", malika) and not api.may_use("hr", None)       # owner-only front; nobody
    assert api.resolve("hr", None) == "hr.head" and api.resolve("hr", "Rauf") == "hr.recruiter"
    with pytest.raises(FrontError) as out:
        api.resolve("hr", "taminot")                                            # installed, but not this bot's
    assert out.value.code == "reach"
    with pytest.raises(FrontError) as out:
        api.resolve("hr", "nobody-at-all")
    assert out.value.code == "who"
    assert api.person(name="aziz") is aziz and api.person(name=str(MALIKA)) is malika and api.person(name="Nobody") is None


def test_ask_enforces_access_and_says_where_the_question_came_from(tmp_path):
    api, engine = api_for(tmp_path, replies=("Salom",))
    aziz = api.person(telegram_id=AZIZ)
    turn = api.ask("hr", "Nechta vakansiya ochiq?", person=aziz, where="private chat")
    assert turn.agent == "hr.head" and turn.text == "Salom"
    first = engine.llm.calls[0]["messages"][0]["content"]
    assert "Message from [PERSON_1] (HR menejeri) via HR bot, private chat" in first      # his name masked (test_masking)
    with pytest.raises(FrontError):
        api.ask("main", "salom", person=aziz)                                   # not his bot
    with pytest.raises(FrontError):
        api.ask("ceo", "salom", anonymous=True)                                 # owner-only fronts never take anonymous callers
    assert api.ask("hr", "salom", anonymous=True, display="Guruh").agent == "hr.head"   # a linked group vouches for its members


def test_invites_made_in_a_front_open_only_that_front(tmp_path):
    api, engine = api_for(tmp_path, people=[{"name": "Otabek", "telegram_id": OWNER, "owner": True}])
    owner = api.person(telegram_id=OWNER)
    with pytest.raises(FrontError) as out:
        api.invite("hr", None, "Aziz")
    assert out.value.code == "owner_only"
    code = api.invite("hr", owner, "Aziz Karimov", "HR menejeri")
    person = api.join("hr", code, 4242)
    assert person["fronts"] == ["hr"] and api.may_use("hr", person) and not api.may_use("main", person)
    listed = companyfile.load(api.company_dir / "company.yaml")["people"]
    assert {"name": "Aziz Karimov", "telegram_id": 4242, "role": "HR menejeri", "owner": False, "approver_for": [],
            "can_ask": ["hr"], "fronts": ["hr"]} in listed                         # the HR bot's invite: HR only
    with pytest.raises(FrontError) as out:
        api.invite("main", owner, "Malika")                                     # the main bot needs to be told whom they may ask
    assert out.value.code == "invite"
    wide = api.join("main", api.invite("main", owner, "Malika", can_ask="*"), 5151)
    assert "fronts" not in wide and api.may_use("hr", wide)                     # the main bot's invites open every members front
    with pytest.raises(FrontError):
        api.join("hr", code, 9999)                                              # single use


def test_approvals_are_decided_by_the_right_person_on_the_right_front(tmp_path):
    api, engine = api_for(tmp_path)
    owner, aziz, malika = (api.person(telegram_id=i) for i in (OWNER, AZIZ, MALIKA))
    hr_req = engine.store.create_approval("hr.recruiter", "hr.head", "Job ad on hh.uz", 900000, "hiring a cook")
    fin_req = engine.store.create_approval("taminot.head", "leadership.coo", "Buy flour", 5000000, "stock")
    assert [a["id"] for a in api.pending("hr", aziz)] == [hr_req]                # his department, on his bot
    assert {a["id"] for a in api.pending("main", owner)} == {hr_req, fin_req} and api.pending("hr", malika) == []
    with pytest.raises(FrontError) as out:
        api.decide("hr", aziz, fin_req, True)                                   # not visible on the HR bot
    assert out.value.code == "approval_missing"
    with pytest.raises(FrontError) as out:
        api.decide("main", malika, fin_req, True)
    assert out.value.code == "approval_denied"
    assert api.decide("hr", aziz, hr_req, True) == "#%d tasdiqlandi.\nOK" % hr_req          # the agent that asked does it now
    told = engine.llm.calls[-1]["messages"][-1]["content"]
    assert f"/approve {hr_req}: approved by [PERSON_1]" in str(told) and "do not ask for approval again" in str(told)
    again = engine.store.approved_like("hr.recruiter", "Job ad on hh.uz", 0)
    assert again["id"] == hr_req                                    # asking again for it is answered "approved", no new request


def test_asking_again_for_what_was_approved_creates_no_second_request(tmp_path):
    api, engine = api_for(tmp_path, replies=[{"tool": "request_approval", "input": {"action": "Bitta poster", "reason": "x"}},
                                             "So'rov yuborildi."])
    engine.run("taminot.head", "Poster kerak")
    first, = engine.store.pending_approvals()
    engine.store.decide_approval(first["id"], True, "Otabek")
    engine.run("taminot.head", "Poster kerak")
    assert engine.store.pending_approvals() == []                                # the same action: already approved
    assert f'approved as #{first["id"]} by [PERSON_1]' in str(engine.llm.calls[-1]["messages"][-1]["content"])


def test_an_hr_bot_answers_as_hr_and_nothing_else(tmp_path):
    api, engine = api_for(tmp_path, replies=("HR javobi",))
    calls = []
    hr = TelegramGateway(engine, "hr-token", owner_chat=str(OWNER), front="hr", api=api)
    main = TelegramGateway(engine, "main-token", owner_chat=str(OWNER), front="main", api=api)
    for gw in (hr, main):
        gw.me = {"username": f"demo_{gw.front}_bot"}
        gw.call = lambda method, _gw=gw, **p: calls.append((_gw.front, method, p)) or {"message_id": 1}
    dm = lambda gw, uid, text: gw.route({"message_id": 3, "chat": {"id": uid, "type": "private"}, "from": {"id": uid}, "text": text})  # noqa: E731
    assert dm(hr, AZIZ, "Kecha kim ishga kelmadi?") == "HR javobi"
    assert engine.llm.calls[-1]["system"][0]["text"].count("hr.head") >= 1      # the HR head answered
    assert dm(main, AZIZ, "salom") is None                                      # the main bot is not his
    out = dm(hr, AZIZ, "/taminot bugungi qoldiq")
    assert out.startswith("Bu bot bu savolga javob bermaydi") and "/hr" in out and "/taminot" not in out
    assert dm(hr, OWNER, "/rauf oshpaz kerak") == "HR javobi" and engine.llm.calls[-1]["system"][0]["text"].count("hr.recruiter") >= 1
    help_text = dm(hr, AZIZ, "/help")
    assert "Hamza" in help_text and "/hr" in help_text and "/rauf" in help_text and "/taminot" not in help_text
    hr.register_commands()
    menu = [c["command"] for f, m, p in calls if f == "hr" and m == "setMyCommands" for c in p["commands"]]
    assert {"help", "hr", "rauf", "approve"} <= set(menu) and "taminot" not in menu and "coo" not in menu
    main.register_commands()
    main_menu = [c["command"] for f, m, p in calls if f == "main" and m == "setMyCommands" for c in p["commands"]]
    assert {"coo", "hr", "taminot"} <= set(main_menu) and "rauf" not in main_menu


def test_an_owner_only_bot_ignores_everyone_else(tmp_path):
    api, engine = api_for(tmp_path, replies=("CEO javobi",))
    ceo = TelegramGateway(engine, "ceo-token", owner_chat=str(OWNER), front="ceo", api=api)
    ceo.me, ceo.call = {"username": "demo_ceo_bot"}, (lambda method, **p: {"message_id": 1})
    dm = lambda uid, text: ceo.route({"message_id": 3, "chat": {"id": uid, "type": "private"}, "from": {"id": uid}, "text": text})  # noqa: E731
    assert dm(OWNER, "Oylik natijalar?") == "CEO javobi" and "leadership.ceo" in engine.llm.calls[-1]["system"][0]["text"]
    assert dm(MALIKA, "salom") is None
    group = {"message_id": 4, "chat": {"id": -9, "type": "group"}, "from": {"id": MALIKA}, "text": "@demo_ceo_bot salom"}
    assert ceo.route(group) is None                                             # not even through a group


# ------------------------------------------------------------------ the HTTP API front

KEY = "k" * 32


@pytest.fixture()
def http(tmp_path):
    api, engine = api_for(tmp_path, replies=("Un 40 qop qoldi.",))
    api.fronts["app"]["port"] = 0                                               # any free port for the test
    front = HttpFront(api, "app", KEY).start()
    client = httpx.Client(base_url=front.url, headers={"Authorization": f"Bearer {KEY}"}, timeout=10)
    yield front, client, api, engine
    client.close()
    front.stop()


def test_http_api_needs_its_key_and_shows_only_its_reach(http):
    front, client, api, engine = http
    assert httpx.get(f"{front.url}/v1/health").json() == {"ok": True, "db": "ok"}
    assert httpx.get(f"{front.url}/v1/agents").status_code == 401
    assert httpx.get(f"{front.url}/v1/agents", headers={"Authorization": "Bearer wrong"}).status_code == 401
    info = client.get("/v1/front").json()
    assert info["entry"] == "taminot.head" and info["company"] == "Demo Burger" and set(info["departments"]) == {"taminot", "data"}
    ids = {a["id"] for a in client.get("/v1/agents").json()["agents"]}
    assert "taminot.head" in ids and "data.head" in ids and not any(i.startswith("hr.") for i in ids)


def test_http_api_asks_and_refuses_what_the_front_cannot_reach(http):
    front, client, api, engine = http
    r = client.post("/v1/ask", json={"text": "Un qancha qoldi?", "user": "Malika"})
    body = r.json()
    assert r.status_code == 200 and body["answer"] == "Un 40 qop qoldi." and body["agent"] == "taminot.head"
    assert "Message from [PERSON_1] (Ta'minot) via Supply app" in engine.llm.calls[-1]["messages"][0]["content"]
    assert client.post("/v1/ask", json={"text": "Un?", "agent": "data"}).json()["agent"] == "data.head"   # the app itself
    assert client.post("/v1/ask", json={"text": "Tekshiruv?", "agent": "sifat"}).json()["error"] == "reach"
    assert client.post("/v1/ask", json={"text": "Kassa?", "agent": "moliya"}).status_code == 404         # not installed
    assert client.post("/v1/ask", json={"text": "x", "user": "Aziz"}).json()["error"] == "access"         # HR-only person
    assert client.post("/v1/ask", json={"text": "x", "user": "Nobody"}).status_code == 403
    assert client.post("/v1/ask", json={"text": ""}).status_code == 400
    assert client.post("/v1/ask", content=b"not json", headers={"Content-Type": "application/json"}).status_code == 400
    assert client.post("/v1/nothing", json={}).status_code == 404


def test_http_api_streams_the_steps_then_the_answer(http):
    front, client, api, engine = http
    with client.stream("POST", "/v1/ask", json={"text": "Un qancha qoldi?", "stream": True}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        raw = "".join(r.iter_text())
    kinds = [line[7:] for line in raw.splitlines() if line.startswith("event: ")]
    assert kinds[0] == "start" and "turn_start" in kinds and "turn_end" in kinds and kinds[-1] == "done"
    done = json.loads([line for line in raw.splitlines() if line.startswith("data: ")][-1][6:])
    assert done["answer"] == "Un 40 qop qoldi." and done["agent"] == "taminot.head"
    assert front.runs == {}                                                      # nothing left behind


def test_http_api_approvals_and_the_busy_limit(http):
    front, client, api, engine = http
    req = engine.store.create_approval("taminot.head", "leadership.coo", "Buy flour", 5000000, "stock")
    assert client.get("/v1/approvals", params={"user": "Malika"}).json()["error"] == "approvals"   # off for apps
    assert client.post(f"/v1/approvals/{req}", json={"decision": "approve", "user": "Malika"}).json()["error"] == "approvals"
    api.fronts["app"]["approvals"] = True                                       # the company switches them on …
    assert client.get("/v1/approvals", params={"user": "Otabek"}).json()["error"] == "acts_for"    # … never as the owner
    api.fronts["app"]["as_owner"] = True                                        # … unless the company says so too
    assert client.get("/v1/approvals").status_code == 403                       # approvals belong to a person
    assert client.get("/v1/approvals", params={"user": "Malika"}).json()["approvals"] == []
    listed = client.get("/v1/approvals", params={"user": "Otabek"}).json()["approvals"]
    assert [a["id"] for a in listed] == [req] and listed[0]["action"] == "Buy flour"
    assert client.post(f"/v1/approvals/{req}", json={"decision": "approve", "user": "Malika"}).status_code == 403
    r = client.post(f"/v1/approvals/{req}", json={"decision": "approve", "user": "Otabek"})
    assert r.status_code == 200 and r.json()["decision"] == "approve"
    assert client.post(f"/v1/approvals/{req}", json={"decision": "approve", "user": "Otabek"}).status_code == 404
    for _ in range(4):
        front.slots.acquire()
    front.queue_seconds = 0.2                                                     # a question waits a moment, then:
    try:
        busy = client.post("/v1/ask", json={"text": "Un?"})
        assert busy.status_code == 429 and busy.headers["Retry-After"] == "5"
    finally:
        for _ in range(4):
            front.slots.release()


def test_http_api_documents_itself_and_answers_every_mistake_as_json(http):
    from agentco.apps.api import schemas
    front, client, api, engine = http
    assert httpx.get(f"{front.url}/v1/openapi.json").status_code == 401                 # like every call but health
    doc = client.get("/v1/openapi.json").json()
    assert {"/v1/health", "/v1/front", "/v1/agents", "/v1/ask", "/v1/approvals", "/v1/conversations/{conversation}"} \
        <= set(doc["paths"]) and doc["components"]["securitySchemes"]["FrontKey"]["scheme"] == "bearer"
    schemas.FrontInfo.model_validate(client.get("/v1/front").json())                    # the document says what comes
    schemas.Agents.model_validate(client.get("/v1/agents").json())
    answer = client.post("/v1/ask", json={"text": "Un?", "user": "Malika"})
    assert schemas.Answer.model_validate(answer.json()).answer == "Un 40 qop qoldi."
    wrong = client.get("/v1/ask")
    assert (wrong.status_code, wrong.json()["error"], wrong.headers["allow"]) == (405, "method", "POST")
    assert client.get("/").json() == {"error": "not_found", "message": "no such endpoint"}
    assert client.post("/v1/ask", json=["not", "an", "object"]).json()["error"] == "body"
    assert client.post("/v1/ask", json={"text": "x" * 70000}).json()["error"] == "body"          # over 64 KB
    assert client.post("/v1/ask", json={"text": {"a": 1}}).json() == {"error": "body", "message": "text: Input should be a valid string"}
    assert client.post("/v1/ask", json={"text": "x" * 8001}).json()["error"] == "text"
    assert client.post("/v1/conversations/web-1/new", json={"user": "Malika"}).json()["reset"] in (True, False)


def test_an_unread_chunked_body_closes_its_connection(http):
    """A chunked body the API refused unread (a wrong key) must not be read as the next request on the connection."""
    import socket
    front, client, api, engine = http
    host, port = front.url.split("//")[1].split(":")
    hidden = b"GET /v1/front HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer " + KEY.encode() + b"\r\n\r\n"
    chunked = hex(len(hidden))[2:].encode() + b"\r\n" + hidden + b"\r\n0\r\n\r\n"
    first = (b"POST /v1/ask HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer wrong-wrong-wrong-wrong\r\n"
             b"Content-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n" + chunked)
    with socket.create_connection((host, int(port)), timeout=5) as s:
        s.sendall(first)
        got = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            got += chunk
    assert got.count(b"HTTP/1.1 ") == 1 and b" 401 " in got and b"Connection: close" in got
    assert b'"entry"' not in got                                                       # the hidden request never ran


def test_an_api_front_refuses_a_short_key(tmp_path):
    api, _ = api_for(tmp_path)
    with pytest.raises(ValueError):
        HttpFront(api, "app", "short")


# ------------------------------------------------------------------ managing fronts: CLI, doctor, the real runtime

def installed(tmp_path, people=None):
    from agentco.envfile import write_env
    from agentco.setup_wizard import save_company
    cat = load_catalog(MARKET)
    cfg, notes, qs = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["backup"] = {"enabled": False}          # test companies share one test database: no backups of it
    cfg["people"] = people or [{"name": "Otabek", "telegram_id": OWNER, "owner": True}]
    folder = save_company(tmp_path / "client-demo-burger", cfg, notes, qs)
    from agentco.runtime.store import scratch_url
    write_env(folder / ".env", {"ANTHROPIC_API_KEY": "sk-ant-dummy", "DATABASE_URL": scratch_url()})
    return folder


def test_cli_adds_lists_and_removes_fronts(tmp_path, monkeypatch, capsys):
    import getpass
    from agentco import checks, cli
    from agentco.checks import Check
    from agentco.envfile import read_env
    folder = installed(tmp_path, people=[{"name": "Otabek", "telegram_id": OWNER, "owner": True},
                                         {"name": "Aziz", "telegram_id": AZIZ, "fronts": ["hr"]}])
    data = companyfile.load(folder / "company.yaml")
    data["fronts"] = {"hr": {"entry": "hr", "reach": ["hr"]}}                       # Aziz's bot exists before the CLI runs
    (folder / "company.yaml").write_text(yaml.safe_dump(data, allow_unicode=True))
    company = ["--company", str(folder)]
    assert cli.main(["front", "add", "app", "--api", "--entry", "taminot", "--reach", "taminot,data", "--label", "Supply app"] + company) == 0
    out = capsys.readouterr().out
    assert "Supply app: HTTP API at http://127.0.0.1:8300" in out and "APP_API_KEY" in out
    key = read_env(folder / ".env")["APP_API_KEY"]
    assert len(key) >= 32 and key not in out                                        # the key never reaches the terminal
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": "123:ABC")
    monkeypatch.setattr(checks, "telegram_bot", lambda token, call=None: (Check(True, "tg.ok", "@demo_ceo_bot"), {"username": "demo_ceo_bot"}))
    assert cli.main(["front", "add", "ceo", "--entry", "ceo", "--access", "owner", "--label", "CEO bot"] + company) == 0
    assert "CEO bot: Telegram bot @demo_ceo_bot → Ali · " in capsys.readouterr().out
    assert cli.main(["front", "add", "ceo2", "--entry", "ceo"] + company) == 1                # the same bot twice
    assert "belongs to the front 'ceo'" in capsys.readouterr().out
    assert cli.main(["front", "add", "x", "--api", "--entry", "nobody"] + company) == 1
    assert "not an installed department" in capsys.readouterr().out
    assert cli.main(["front", "list"] + company) == 0
    listing = capsys.readouterr().out
    assert "● app" in listing and "● ceo" in listing and "○ hr" in listing and "HR_BOT_TOKEN is not in .env" in listing
    assert "only the owner" in listing.lower() or "owner only" in listing
    saved = companyfile.load(folder / "company.yaml")["fronts"]
    assert saved["app"] == {"type": "api", "label": "Supply app", "entry": "taminot", "reach": ["taminot", "data"], "port": 8300}
    assert saved["ceo"] == {"type": "telegram", "label": "CEO bot", "entry": "ceo", "access": "owner"}
    assert cli.main(["front", "remove", "hr"] + company) == 0
    assert "Aziz could use only this front" in capsys.readouterr().out
    people = companyfile.load(folder / "company.yaml")["people"]
    assert next(p for p in people if p["name"] == "Aziz")["fronts"] == []                     # no bot at all, never every bot
    assert cli.main(["front", "remove", "main"] + company) == 1


def test_doctor_checks_every_front(tmp_path):
    from agentco import service
    from agentco.checks import Check
    from agentco.envfile import write_env
    folder = installed(tmp_path)
    data = companyfile.load(folder / "company.yaml")
    data["fronts"] = {"hr": {"entry": "hr", "reach": ["hr"], "label": "HR bot"}, "app": {"type": "api", "label": "Website"}}
    (folder / "company.yaml").write_text(yaml.safe_dump(data, allow_unicode=True))
    write_env(folder / ".env", {"HR_BOT_TOKEN": "bad"})
    report = service.doctor(folder, check_claude=lambda key, models: Check(True, "claude.ok"),
                            check_telegram=lambda token: Check(token == "good", "tg.ok" if token == "good" else "tg.bad", "Unauthorized"))
    codes = {c[0]: c for c in report}
    assert codes["dr.front_bad"][3]["label"] == "HR bot" and codes["dr.front_missing"][3]["env"] == "APP_API_KEY"
    write_env(folder / ".env", {"HR_BOT_TOKEN": "good"})
    report = service.doctor(folder, check_claude=lambda key, models: Check(True, "claude.ok"),
                            check_telegram=lambda token: Check(token == "good", "tg.ok", "@demo_hr_bot"))
    assert ("dr.front_ok", True, "", {"label": "HR bot", "detail": "@demo_hr_bot", "id": "hr"}) in report


def test_the_real_runtime_opens_an_api_front(tmp_path):
    import socket
    import time as _time
    from agentco import service
    from agentco.envfile import write_env
    folder = installed(tmp_path)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    data = companyfile.load(folder / "company.yaml")
    data["fronts"] = {"app": {"type": "api", "entry": "taminot", "reach": ["taminot"], "port": port, "label": "Supply app"}}
    (folder / "company.yaml").write_text(yaml.safe_dump(data, allow_unicode=True))
    write_env(folder / ".env", {"APP_API_KEY": KEY})
    st = service.start(folder, wait=60)
    try:
        assert st["running"], service._tail(folder / "logs" / "runtime.log")
        log = (folder / "logs" / "runtime.log").read_text()
        assert f"API http://127.0.0.1:{port} (app)" in log and "Telegram off" in log
        for _ in range(50):
            try:
                if httpx.get(f"http://127.0.0.1:{port}/v1/health", timeout=2).json() == {"ok": True}:
                    break
            except httpx.HTTPError:
                _time.sleep(0.2)
        agents = httpx.get(f"http://127.0.0.1:{port}/v1/agents", headers={"Authorization": f"Bearer {KEY}"}, timeout=5).json()
        assert agents["entry"] == "taminot.head" and all(a["department"] == "taminot" for a in agents["agents"])
        assert [f["id"] for f in service.status(folder)["fronts"]] == ["main", "app"]
    finally:
        service.stop(folder)
