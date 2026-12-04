"""The freeze (docs/permissions.md → Freeze): one switch the owner flips in seconds — `agentco freeze on|off|status` on
the server, or /freeze and /unfreeze in their own chat with the bot. While it is on, agents still answer questions, but
nothing changes the outside world, asks for money, runs an approved call or spends: each is refused in code and
audited (`frozen_refused`). Flipping it is audited with who did it; unfreezing restores everything. The switch is a row
of the company's database, so the running runtime sees a change made in another process within seconds."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from agentco.runtime.api import FrontError
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.store import Store
from test_marketing import OWNER, budget
from test_marketing import company as marketing

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def machine(tmp_path, monkeypatch):
    from agentco import service
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")


def results(engine):
    """Every tool result the model read in its last call, in order."""
    return [json.loads(b["content"]) for m in engine.llm.calls[-1]["messages"] if m["role"] == "user"
            and isinstance(m["content"], list) for b in m["content"] if b.get("type") == "tool_result"]


def refused(engine):
    return [json.loads(r["detail"]) for r in engine.store.query(
        "SELECT detail FROM audit WHERE kind = 'frozen_refused' ORDER BY id")]


def test_a_frozen_company_answers_but_changes_asks_for_money_and_spends_nothing(tmp_path):
    made = []
    api, engine, told = marketing(tmp_path, [
        {"tool": "ads:set_daily_budget", "input": {"campaign_id": "demo-c1", "daily_budget": 12}},
        {"tool": "request_approval", "input": {"action": "Bannerlar", "amount_uzs": 2_000_000, "reason": "aksiya"}},
        {"tool": "request_approval", "input": {"action": "Yangi post g'oyasi", "reason": "ko'rib chiqing"}},
        "Kompaniya hozir muzlatilgan, hech narsa o'zgartirilmadi."])
    engine.connector_tools.setdefault("creative", {})["generate_image"] = \
        lambda **kw: made.append(kw) or {"ok": True, "preview": "rasm", "cost": 0.04, "url": "https://cdn.example/x.png"}
    owner = api.person(telegram_id=OWNER)
    engine.store.set_frozen(True, "Otabek", via="test")
    turn = api.ask("main", "Byudjetni 12 ga oshir, bannerga pul so'ra", person=owner, agent="marketing.ads")
    assert turn.text == "Kompaniya hozir muzlatilgan, hech narsa o'zgartirilmadi."   # it still answers
    write, money, plain = results(engine)
    assert write["frozen"] is True and "muzlatilgan" in write["error"]
    assert money["frozen"] is True
    assert plain["status"] == "pending"                                 # no amount: an approval as before
    engine.llm = ScriptedLLM([{"tool": "creative:generate_image", "input": {"prompt": "burger"}}, "Hozir yasalmaydi."])
    assert api.ask("main", "rasm yasa", person=owner, agent="marketing.smm").text == "Hozir yasalmaydi."
    (image,) = results(engine)
    assert image["frozen"] is True
    (waiting,) = engine.store.pending_approvals()
    assert waiting["action"] == "Yangi post g'oyasi"                   # nothing else waits for anyone
    assert budget(engine)["daily_budget"] == 10 and made == []          # nothing changed, nothing made
    assert [(r["what"], r.get("tool")) for r in refused(engine)] == [
        ("write", "ads:set_daily_budget"), ("money", None), ("spend", "creative:generate_image")]
    assert refused(engine)[1]["amount_uzs"] == 2_000_000

    engine.store.set_frozen(False, "Otabek", via="test")               # unfrozen: the same call asks for approval again
    engine.llm = ScriptedLLM([{"tool": "ads:set_daily_budget", "input": {"campaign_id": "demo-c1", "daily_budget": 12}},
                              "Tasdiqqa yubordim."])
    api.ask("main", "Byudjetni 12 ga oshir", person=owner, agent="marketing.ads")
    assert results(engine)[0]["status"] == "needs_approval"
    kinds = [r["kind"] for r in engine.store.query("SELECT kind FROM audit WHERE kind LIKE 'freeze_%%' ORDER BY id")]
    assert kinds == ["freeze_on", "freeze_off"]


def test_while_frozen_nothing_is_approved_and_an_approved_call_never_runs(tmp_path):
    api, engine, told = marketing(tmp_path, [
        {"tool": "ads:set_daily_budget", "input": {"campaign_id": "demo-c1", "daily_budget": 12}}, "Yubordim.",
        {"tool": "ads:pause_campaign", "input": {"campaign_id": "demo-c3"}}, "Yubordim."])
    owner = api.person(telegram_id=OWNER)
    api.ask("main", "Byudjetni 12 ga oshir", person=owner, agent="marketing.ads")
    api.ask("main", "c3 ni to'xtat", person=owner, agent="marketing.ads")
    first, second = engine.store.pending_approvals()
    engine.store.set_frozen(True, "Otabek", via="test")
    with pytest.raises(FrontError) as out:
        api.decide("main", owner, first["id"], True)
    assert out.value.code == "frozen" and "muzlatilgan" in str(out.value)
    assert [a["id"] for a in engine.store.pending_approvals()] == [first["id"], second["id"]]   # both still wait
    assert api.decide("main", owner, second["id"], False) == f"#{second['id']} rad etildi."     # rejecting works
    engine.store.decide_approval(first["id"], True, "MCP")             # approved some other way: it still never runs
    assert "muzlatilgan" in engine.run_approved(first["id"])
    assert budget(engine)["daily_budget"] == 10
    assert engine.store.query("SELECT status FROM approvals WHERE id = %s", (first["id"],)) == [{"status": "approved"}]
    assert [r["what"] for r in refused(engine)] == ["approve", "approved_call"]
    engine.store.set_frozen(False, "Otabek", via="test")
    assert engine.run_approved(first["id"]).startswith("✅")             # unfrozen: it runs, once
    assert budget(engine)["daily_budget"] == 12


def test_the_owner_freezes_from_the_bot_and_nobody_else_can(tmp_path):
    from agentco.runtime.telegram import TelegramGateway
    api, engine, told = marketing(tmp_path, [])
    path = api.company_dir / "company.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["people"].append({"name": "Dilshod", "telegram_id": 2, "can_ask": "*", "approver_for": ["*"]})
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    gw.me, gw.call = {"username": "demo_bot"}, (lambda method, **p: {"message_id": 1})

    def dm(uid, text):
        return gw.route({"message_id": 3, "chat": {"id": uid, "type": "private"}, "from": {"id": uid}, "text": text})

    assert dm(2, "/freeze") is None and engine.store.frozen() is None   # "*" decides approvals, but is not the owner
    assert dm(OWNER, "/freeze").startswith("⏸")
    state = engine.store.frozen()
    assert state["by"] == "Otabek"
    assert "⏸" in dm(OWNER, "/freeze")                                  # already: said so, the first time kept
    assert engine.store.frozen()["since"] == state["since"]
    assert dm(OWNER, "/unfreeze").startswith("▶️") and engine.store.frozen() is None
    rows = engine.store.query("SELECT agent, kind, detail FROM audit WHERE kind LIKE 'freeze_%%' ORDER BY id")
    assert [(r["agent"], r["kind"], json.loads(r["detail"])["via"]) for r in rows] == [
        ("Otabek", "freeze_on", "front:main"), ("Otabek", "freeze_off", "front:main")]


def test_the_terminal_freezes_the_running_company_within_seconds(tmp_path, monkeypatch, capsys):
    from agentco import cli
    from agentco.bundle import client_org
    from agentco.catalog import load_catalog
    from agentco.envfile import write_env
    from agentco.onboard import finalize
    from agentco.resolver import resolve
    from agentco.runtime.store import scratch_url
    from agentco.schema import CompanyConfig
    from agentco.setup_wizard import save_company
    monkeypatch.setenv("AGENTCO_LANG", "en")
    cat = load_catalog(ROOT / "marketplace")
    cfg, notes, qs = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    folder = save_company(tmp_path / "client-demo-burger", cfg, notes, qs)
    url = scratch_url()
    write_env(folder / ".env", {"DATABASE_URL": url})
    plan = resolve(cat, CompanyConfig(**cfg))
    running = Engine(json.loads(json.dumps(client_org(plan), default=str)), ScriptedLLM([]), Store(url), packages_path=[])
    monkeypatch.setattr(Store, "FROZEN_SECONDS", 0.0)                   # the runtime reads it again at once
    args = ["--company", str(folder)]
    assert cli.main(["freeze", "status"] + args) == 0 and "Not frozen" in capsys.readouterr().out
    assert cli.main(["freeze", "on"] + args) == 0
    assert "Frozen" in capsys.readouterr().out
    assert running.store.frozen()["by"].startswith("terminal")          # the running company sees it, no restart
    assert cli.main(["freeze", "on"] + args) == 0 and "Already frozen since" in capsys.readouterr().out
    assert cli.main(["freeze", "status"] + args) == 0 and "Frozen since" in capsys.readouterr().out
    assert cli.main(["status"] + args) == 3                             # not running; the freeze is shown
    assert "frozen since" in capsys.readouterr().out
    assert cli.main(["freeze", "off"] + args) == 0 and "Unfrozen" in capsys.readouterr().out
    assert running.store.frozen() is None
    rows = running.store.query("SELECT agent, kind FROM audit WHERE kind LIKE 'freeze_%%' ORDER BY id")
    assert [r["kind"] for r in rows] == ["freeze_on", "freeze_off"] and rows[0]["agent"].startswith("terminal")
