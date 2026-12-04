"""Telegram bots on Data → Connections (agentco/apps/pages/services/bots.py): the company's bots listed with who answers
in each and whether its token is saved — never a token —, a bot added for one agent exactly as `agentco front add`
adds it (the token checked with Telegram first, saved only in .env), the seller desk's own bot for customers through
the Marketing page's code, and a bot removed with its token. Telegram is never called: getMe is faked."""

from __future__ import annotations

import json
import stat
import threading
from types import SimpleNamespace

import pytest

from agentco import service
from agentco.apps.accounts.services import Auth
from agentco.apps.pages.services.bots import SELLER_ID, Bots
from agentco.apps.pages.services.data import Data, DataError
from agentco.config.server import UIServer
from agentco.envfile import read_env, write_env
from agentco.runtime.store import scratch_url
from agentco.runtime.telegram import TelegramError
from agentco.switch import read_company, write_company
from test_auth import GOOD, Browser
from test_permissions import company



def tok(n):
    """A token of @BotFather's form that is plainly not a real one (and that scripts/guard.py does not take for one)."""
    return f"7712345{n:03d}:TEST_not_a_real_bot_token_for_the_tests_{n:04d}"


TOKEN, HR_TOKEN, MAIN_TOKEN, SELLER_TOKEN = tok(1), tok(2), tok(3), tok(4)


class Restarts:
    def __init__(self):
        self.count = 0

    def __call__(self, folder):
        self.count += 1
        return True


class Telegram:
    """getMe as Telegram answers it: the bot's @name, or a refusal for the tokens in `bad`."""

    def __init__(self, username="ombor_bot", bad=()):
        self.calls, self.username, self.bad = [], username, set(bad)

    def __call__(self, token, method, **kw):
        self.calls.append((token, method))
        if token in self.bad:
            raise TelegramError(method, "Unauthorized", 401)
        return {"id": 1, "is_bot": True, "username": self.username}


@pytest.fixture()
def demo(tmp_path):
    company(tmp_path, fronts={"hr": {"entry": "hr", "reach": ["hr"], "label": "HR bot"},
                              "app": {"type": "api", "entry": "taminot", "label": "Supply app"}})
    folder = tmp_path / "client-demo"
    write_env(folder / ".env", {"DATABASE_URL": scratch_url(), "TELEGRAM_BOT_TOKEN": MAIN_TOKEN, "HR_BOT_TOKEN": HR_TOKEN})
    restarts, tg = Restarts(), Telegram()
    return folder, Bots(folder, restart=restarts, tg=tg), restarts, tg


def org_of(folder):
    return json.loads(service.ensure_build(folder).read_text(encoding="utf-8"))


def test_the_bots_are_listed_with_who_answers_and_never_a_token(demo):
    folder, bots, _, _ = demo
    page = bots.overview("en")
    assert MAIN_TOKEN not in json.dumps(page) and HR_TOKEN not in json.dumps(page)
    assert [(b["id"], b["kind"], b["set"], b["env"]) for b in page["bots"]] == [
        ("main", "main", True, "TELEGRAM_BOT_TOKEN"), ("hr", "front", True, "HR_BOT_TOKEN")]   # the API front is no bot
    hr = page["bots"][1]
    assert hr["label"] == "HR bot" and hr["agent"] == "hr.head" and hr["department"] and hr["agent_name"]
    org = org_of(folder)
    listed = [a["id"] for d in page["departments"] for a in d["agents"]]
    assert sorted(listed) == sorted(org["agents"]) and page["seller"] == {"agent": None, "bot": False}


def test_a_bot_is_added_for_one_agent_as_front_add_does_and_its_token_stays_in_env(demo):
    folder, bots, restarts, tg = demo
    done = bots.add("Ombor boti", "taminot.head", f"  {TOKEN} ", "en")
    assert tg.calls == [(TOKEN, "getMe")]                                    # checked with Telegram before anything
    assert done["id"] == "ombor-boti" and done["kind"] == "front" and done["bot"] == "ombor_bot" and done["restarted"]
    assert TOKEN not in json.dumps(done) and restarts.count == 1
    spec = read_company(folder / "company.yaml")[1]["fronts"]["ombor-boti"]
    assert spec == {"type": "telegram", "label": "Ombor boti", "entry": "taminot.head", "reach": ["taminot"]}   # the head: its team
    env = read_env(folder / ".env")
    assert env["OMBOR_BOTI_BOT_TOKEN"] == TOKEN and stat.S_IMODE((folder / ".env").stat().st_mode) == 0o600
    assert json.loads((folder / "run" / "bots.json").read_text()) == {"ombor-boti": "ombor_bot"}   # its @name, no token
    row = next(b for b in bots.overview("en")["bots"] if b["id"] == "ombor-boti")
    assert row["set"] and row["username"] == "ombor_bot" and row["agent"] == "taminot.head"
    org = org_of(folder)
    leaf = next(a for a in org["agents"] if a.startswith("hr.") and not any(v.get("reports_to") == a for v in org["agents"].values()))
    bots.add("Bitta xodim", leaf, tok(5), "en")
    assert read_company(folder / "company.yaml")[1]["fronts"]["bitta-xodim"]["reach"] == [leaf]   # an agent alone: itself
    assert org_of(folder)["fronts"]["bitta-xodim"]["reach"] == [leaf] and restarts.count == 2


def test_a_wrong_or_reused_token_or_a_missing_choice_is_refused_and_nothing_changes(demo):
    folder, bots, restarts, tg = demo
    before = ((folder / "company.yaml").read_text(), dict(read_env(folder / ".env")))
    cases = [("", "taminot.head", TOKEN, "bots.no_label"), ("x" * 61, "taminot.head", TOKEN, "bots.label_bad"),
             ("Ombor", "nobody.here", TOKEN, "bots.no_agent"), ("Ombor", "taminot.head", "123:ABC", "bots.token_format"),
             ("Ombor", "taminot.head", TOKEN + "\nDATABASE_URL=x", "bots.token_format"),
             ("Ombor", "taminot.head", HR_TOKEN, "bots.same_token"), ("Ombor", "taminot.head", MAIN_TOKEN, "bots.same_token")]
    for label, agent, token, code in cases:
        with pytest.raises(DataError) as refused:
            bots.add(label, agent, token, "en")
        assert refused.value.code == code, (label, agent, code)
    assert tg.calls == []                                                    # none of them reached Telegram
    with pytest.raises(DataError) as same:
        bots.add("Ombor", "taminot.head", HR_TOKEN, "uz")
    assert "HR bot" in str(same.value) and same.value.status == 409
    tg.bad.add(TOKEN)
    with pytest.raises(DataError) as rejected:
        bots.add("Ombor", "taminot.head", TOKEN, "en")
    assert rejected.value.code == "tg.bad" and str(rejected.value) == "Telegram rejected the bot token"
    assert ((folder / "company.yaml").read_text(), dict(read_env(folder / ".env"))) == before and restarts.count == 0


def test_a_name_never_takes_another_fronts_id_or_another_keys_env_name(demo):
    folder, bots, _, _ = demo
    write_env(folder / ".env", {"SELLER_BOT_TOKEN": SELLER_TOKEN})          # the seller desk's bot (no seller here)
    ids = [bots.add(label, "taminot.head", tok(10 + n), "en")["id"]
           for n, label in enumerate(["HR", "Seller", "123", "Склад бот", "Main"])]
    assert ids == ["hr-2", "seller-2", "bot-123", "sklad-bot", "main-2"]
    env = read_env(folder / ".env")
    assert env["SELLER_BOT_TOKEN"] == SELLER_TOKEN and env["SELLER_2_BOT_TOKEN"] == tok(11)
    with pytest.raises(DataError) as seller:
        bots.add("Boshqa", "taminot.head", SELLER_TOKEN, "en")              # the seller's customers' bot: not a front
    assert seller.value.code == "bots.seller_token"


def test_removing_a_bot_takes_its_token_and_never_the_main_one(demo):
    folder, bots, restarts, _ = demo
    header, cfg = read_company(folder / "company.yaml")
    cfg["people"] = cfg["people"] + [{"name": "Zuhra", "telegram_id": 4242, "fronts": ["hr"]}]
    write_company(folder / "company.yaml", header, cfg)
    with pytest.raises(DataError) as main:
        bots.remove("main", "en")
    assert main.value.code == "fr.main"
    with pytest.raises(DataError) as api:
        bots.remove("app", "en")                                             # an API front is not a bot
    assert api.value.code == "bots.missing" and "app" in read_company(folder / "company.yaml")[1]["fronts"]
    done = bots.remove("hr", "en")
    assert done["stranded"] == ["Zuhra"] and "Zuhra could use only this bot" in done["message"] and restarts.count == 1
    assert "hr" not in read_company(folder / "company.yaml")[1]["fronts"] and "HR_BOT_TOKEN" not in read_env(folder / ".env")
    assert [b["id"] for b in bots.overview("en")["bots"]] == ["main"]


# ------------------------------------------------------------------ the seller desk's own bot
@pytest.fixture()
def shop(tmp_path, monkeypatch):
    company(tmp_path)
    folder = tmp_path / "client-demo"
    header, cfg = read_company(folder / "company.yaml")
    cfg["departments"]["marketing"] = {"enabled": True, "agents": {"seller": True}}
    cfg.setdefault("packages", {}).update({"seller-guide": True, "seller-desk": True})
    write_company(folder / "company.yaml", header, cfg)
    write_env(folder / ".env", {"DATABASE_URL": scratch_url(), "TELEGRAM_BOT_TOKEN": MAIN_TOKEN})
    from agentco.apps.seller import channels as ch
    asked = []

    def tg_call(token, method, http_timeout=30, **params):
        asked.append((token, method))
        return {"is_bot": True, "username": "dokon_bot"} if method == "getMe" else {"url": ""}
    monkeypatch.setattr(ch, "tg_call", tg_call)
    from agentco.apps.pages.services.seller import Seller
    seller = Seller(SimpleNamespace(company_dir=folder, org=lambda: org_of(folder)), lambda: None)   # Marketing's own code
    restarts, tg = Restarts(), Telegram("other_bot")
    return folder, Bots(folder, restart=restarts, tg=tg), restarts, tg, (lambda: seller), asked


def test_a_bot_for_the_seller_becomes_the_desks_bot_for_customers(shop):
    folder, bots, restarts, tg, seller, asked = shop
    assert "marketing.seller" in org_of(folder)["agents"]
    page = bots.overview("en")
    assert page["seller"] == {"agent": "marketing.seller", "bot": False}
    assert any(a["seller"] for d in page["departments"] for a in d["agents"] if a["id"] == "marketing.seller")
    before = (folder / "company.yaml").read_text()
    with pytest.raises(DataError) as forbidden:                             # without seller.manage
        bots.add("Do'kon", "marketing.seller", TOKEN, "en")
    assert forbidden.value.code == "bots.seller_forbidden" and "SELLER_BOT_TOKEN" not in read_env(folder / ".env")
    done = bots.add("Do'kon", "marketing.seller", TOKEN, "en", seller=seller)
    assert done["kind"] == "seller" and done["id"] == SELLER_ID and done["bot"] == "dokon_bot" and done["restarted"]
    assert "Marketing → Messages" in done["message"] and TOKEN not in json.dumps(done)
    assert read_env(folder / ".env")["SELLER_BOT_TOKEN"] == TOKEN and (folder / "company.yaml").read_text() == before
    assert (TOKEN, "getMe") in asked and tg.calls == [] and restarts.count == 1   # checked by the seller's own code
    row = bots.overview("en")["bots"][-1]
    assert (row["id"], row["kind"], row["access"], row["username"], row["agent"]) == \
        (SELLER_ID, "seller", "customers", "dokon_bot", "marketing.seller")
    other = tok(6)                                                            # the desk has its bot: a front, for staff
    staff = bots.add("Sotuvchi (xodimlar)", "marketing.seller", other, "en", seller=seller)
    assert staff["kind"] == "front" and tg.calls == [(other, "getMe")]
    spec = read_company(folder / "company.yaml")[1]["fronts"][staff["id"]]
    assert spec["entry"] == "marketing.seller" and spec["reach"] == ["marketing.seller"]
    with pytest.raises(DataError):
        bots.remove(SELLER_ID, "en")                                          # without seller.manage
    gone = bots.remove(SELLER_ID, "en", seller=seller)
    assert gone["kind"] == "seller" and "SELLER_BOT_TOKEN" not in read_env(folder / ".env") and restarts.count == 3
    assert SELLER_ID not in json.loads((folder / "run" / "bots.json").read_text())


# ------------------------------------------------------------------ on the page: permissions and the audit
def test_the_bots_endpoints_need_their_permissions_and_are_audited_without_the_token(tmp_path, monkeypatch):
    api, engine, _ = company(tmp_path)
    folder = tmp_path / "client-demo"
    from agentco.runtime import telegram
    monkeypatch.setattr(telegram, "tg_call", lambda token, method, **kw: {"is_bot": True, "username": "kassa_bot"})
    import http.client
    connection = http.client.HTTPConnection                                  # adding a bot resolves the plan twice
    monkeypatch.setattr(http.client, "HTTPConnection",                       # (checked, then built): give it time on a
                        lambda host, port, timeout=None: connection(host, port, timeout=180))   # slow test disk
    auth = Auth(engine.store)
    auth.accounts.create("egasi", GOOD, roles=["owner"])
    auth.accounts.create("korish", GOOD + "v", roles=["viewer"])
    server = UIServer(folder, 0, token="k" * 20, auth=auth, data=Data(folder, restart=lambda f: False))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        viewer, owner = Browser(server), Browser(server)
        viewer.call("POST", "/api/auth/login", {"login": "korish", "password": GOOD + "v"})
        owner.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD})
        body = {"label": "Kassa", "agent": "taminot.head", "token": TOKEN}
        assert viewer.call("POST", "/api/data/bots/add", body)[1]["code"] == "auth.forbidden"
        assert viewer.call("POST", "/api/data/bots/remove", {"id": "kassa"})[1]["code"] == "auth.forbidden"
        assert owner.call("GET", "/api/data/bots/add")[0] == 404                  # a change is a POST only
        assert owner.call("POST", "/api/data/bots/add", body, csrf=False)[0] == 403   # and carries the CSRF value
        assert owner.call("GET", "/api/data/connections")[0] == 200            # the page first, as people open it
        status, done, _ = owner.call("POST", "/api/data/bots/add", body)
        assert status == 200 and done["id"] == "kassa" and done["bot"] == "kassa_bot"
        status, refused, _ = owner.call("POST", "/api/data/bots/add", dict(body, label="Kassa 2"))
        assert status == 409 and refused["code"] == "bots.same_token"
        status, page, _ = owner.call("GET", "/api/data/connections?lang=uz")
        assert status == 200 and TOKEN not in json.dumps(page) and page["systems"]
        assert [b["id"] for b in page["bots"]["bots"]] == ["main", "kassa"] and page["bots"]["bots"][1]["username"] == "kassa_bot"
        assert owner.call("POST", "/api/data/bots/remove", {"id": "main"})[0] == 400
        assert owner.call("POST", "/api/data/bots/remove", {"id": "kassa"})[0] == 200
        rows = [(r["kind"], json.loads(r["detail"])) for r in
                engine.store.query("SELECT kind, detail FROM audit WHERE agent='web' AND kind LIKE 'data.bot%%' ORDER BY id")]
        assert [(k, d["user"], d["id"]) for k, d in rows] == [("data.bot_added", "egasi", "kassa"),
                                                             ("data.bot_removed", "egasi", "kassa")]
        assert rows[0][1]["agent"] == "taminot.head" and rows[0][1]["bot"] == "kassa_bot" and rows[0][1]["env"] == "KASSA_BOT_TOKEN"
        assert TOKEN not in json.dumps(rows)
    finally:
        server.shutdown()
        server.server_close()
