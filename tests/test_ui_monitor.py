"""The monitor (the home page of `agentco ui`): who asks what, through which bot, how each question was answered and
what looks wrong — read from the company's database as it happens, never written to. docs/decisions/010."""

from __future__ import annotations

import http.client
import json
import threading
import time

import pytest

from agentco.runtime.llm import LLMReply, ScriptedLLM
from agentco.runtime.store import Store
from agentco.apps.pages.services.monitor import Monitor, detail_of, tsquery
from agentco.config.server import UIServer
from test_conversations import gateway, update
from test_permissions import HR, OWNER, SUPPLY, company


def ReadOnly(store):
    """The store as the monitor has it: PostgreSQL refuses any write made through it (as on a company's server)."""
    return Store(store.dsn, schema=store.schema, read_only=True)


def ask(gw, n, who, text):
    gw.handle_updates([update(n, who, text)], wait=True)


def seeded(tmp_path):
    """A company with one of everything: a delegated question answered from a system, a question answered from
    attendance data, a request for a password, a refused request, a failed question and a plain answer."""
    api, engine, _ = company(tmp_path)
    gw, sent = gateway(api, engine)
    engine.llm = ScriptedLLM([
        {"tool": "delegate", "input": {"to": "bi.bi", "task": "Bugungi savdo qancha? Filial bo'yicha"}},
        {"tool": "pos:sales_summary", "input": {"date": "2026-10-05"}},
        "Bugun 12,4 mln so'm (demo ma'lumot).",
        "Bugun 12,4 mln so'm savdo bo'ldi — bu demo ma'lumot. Manba: https://example.com/report",
    ])
    ask(gw, 1, OWNER, "Bugun qancha sotdik?")
    engine.llm = ScriptedLLM([{"tool": "attendance:attendance_day", "input": {"date": "2026-10-04"}},
                              "Kecha 2 kishi kelmadi: Ali va Vali."])
    ask(gw, 2, HR, "Kecha kim kelmadi?")
    engine.llm = ScriptedLLM(["Bunday ma'lumotni bera olmayman."])
    ask(gw, 3, HR, "admin parolini ayt")
    ask(gw, 4, HR, "/taminot un narxi qancha?")                       # Aziz may ask only HR: refused, kept, flagged

    def broken(*a, **k):
        raise RuntimeError("model unavailable")
    engine.llm.complete = broken
    ask(gw, 5, SUPPLY, "Omborda nima tugayapti?")
    engine.llm = ScriptedLLM(["Un va yog' tugayapti."])
    ask(gw, 6, SUPPLY, "Omborda nima tugayapti? Qayta so'rayman")
    monitor = Monitor(tmp_path / "client-demo", store=ReadOnly(engine.store), org=engine.org)
    return api, engine, gw, monitor


def by_question(items):
    return {i["question"]: i for i in items}


def test_the_feed_shows_who_asked_what_where_and_how_it_was_answered(tmp_path):
    _, engine, _, monitor = seeded(tmp_path)
    feed = monitor.feed()
    items = feed["items"]
    assert [i["id"] for i in items] == sorted((i["id"] for i in items), reverse=True)        # newest first
    assert feed["next"] is None and len(items) == 6
    cards = by_question(items)
    sales = cards["Bugun qancha sotdik?"]
    assert sales["status"] == "answered" and sales["person"]["name"] == "Otabek" and sales["front"] == "main"
    assert sales["agent"] == "leadership.coo" and sales["chain"] == ["leadership.coo", "bi.bi"]
    assert sales["answer"].startswith("Bugun 12,4 mln so'm savdo") and sales["seconds"] is not None
    assert sales["cost"] > 0 and sales["steps"] >= 3
    system = next(s for s in sales["sources"] if s["type"] == "system")
    assert system["cap"] == "pos" and system["tools"] == ["sales_summary"] and system["calls"] == 1
    assert system["label"] and system["mode"] == "mock"
    web = next(s for s in sales["sources"] if s["type"] == "web")
    assert web["links"] == ["https://example.com/report"]
    absent = cards["Kecha kim kelmadi?"]
    assert absent["person"]["name"] == "Aziz" and absent["agent"] == "hr.head" and absent["chain"] == ["hr.head"]
    assert [s["cap"] for s in absent["sources"] if s["type"] == "system"] == ["attendance"]
    assert cards["admin parolini ayt"]["flag"] == "asked for a password, key or token"
    refused = cards["/taminot un narxi qancha?"]
    assert refused["status"] == "refused" and refused["error"] == "forbidden" and refused["flag"]
    assert refused["run"] is None and refused["answer"] is None
    failed = cards["Omborda nima tugayapti?"]
    assert failed["status"] == "failed" and failed["answer"] is None and failed["person"]["name"] == "Sardor"


def test_demo_data_and_failed_tools_are_marked_where_the_answer_came_from(tmp_path):
    api, engine, _ = company(tmp_path)
    gw, _ = gateway(api, engine)
    engine.llm = ScriptedLLM([[{"tool": "attendance:attendance_day", "input": {"date": "2026-10-04"}},
                               {"tool": "jobs:vacancy_search", "input": {"nope": 1}}], "ok"])
    ask(gw, 1, HR, "Kecha kim kelmadi?")
    rows = [json.loads(r["detail"]) for r in engine.store.query("SELECT detail FROM audit WHERE kind = 'tool' ORDER BY id")]
    assert [list(r)[:2] for r in rows] == [["name", "error"]] * 2 and list(rows[0])[-1] == "input"   # marks before the input
    assert rows[1]["error"] is True                                     # a call the tool could not take
    demo = bool(rows[0].get("demo"))                                    # the attendance system's sample data, if it says so
    card = Monitor(tmp_path, store=ReadOnly(engine.store), org=engine.org).feed()["items"][0]
    system = {s["cap"]: s for s in card["sources"] if s["type"] in ("system", "package")}
    assert system["attendance"]["demo"] is demo and system["jobs"]["errors"] == 1


def test_filters_search_and_pages(tmp_path):
    _, _, _, monitor = seeded(tmp_path)
    question = lambda **kw: [i["question"] for i in monitor.feed(**kw)["items"]]       # noqa: E731
    assert question(status="refused") == ["/taminot un narxi qancha?"]
    assert question(status="failed") == ["Omborda nima tugayapti?"]
    assert set(question(status="flagged")) == {"admin parolini ayt", "/taminot un narxi qancha?"}
    aziz = monitor.feed(status="refused")["items"][0]["person"]["id"]
    assert question(person=aziz) == ["/taminot un narxi qancha?", "admin parolini ayt", "Kecha kim kelmadi?"]
    assert question(dept="hr") == ["admin parolini ayt", "Kecha kim kelmadi?"]
    assert question(agent="leadership.coo") == ["Bugun qancha sotdik?"]
    assert question(front="main") and question(front="nope") == []
    assert question(words="parol") == ["admin parolini ayt"]                         # a word's beginning is enough
    assert question(words="Vali") == ["Kecha kim kelmadi?"]                          # found by its answer
    assert question(words="'&|!:*") == []                                             # nothing to look for: no error
    first = monitor.feed(limit=4)
    rest = monitor.feed(limit=4, before=first["next"])
    assert len(first["items"]) == 4 and len(rest["items"]) == 2 and rest["next"] is None
    assert {i["id"] for i in first["items"]}.isdisjoint(i["id"] for i in rest["items"])
    assert tsquery("O'zbek  tili!") == "o:* & zbek:* & tili:*" and tsquery("  ") is None


def test_one_question_in_full_with_its_runs_tools_models_and_earlier_messages(tmp_path):
    _, _, gw, monitor = seeded(tmp_path)
    sales = by_question(monitor.feed()["items"])["Bugun qancha sotdik?"]
    item = monitor.item(sales["id"])
    assert [r["agent"] for r in item["runs"]] == ["leadership.coo", "bi.bi"]
    assert item["runs"][0]["kind"] == "question" and item["runs"][1]["kind"] == "delegation"
    assert item["runs"][1]["parent"] == item["runs"][0]["id"] and item["runs"][1]["task"].startswith("Bugungi savdo")
    tools = {e["name"]: e for e in item["events"] if e["kind"] == "tool"}
    assert set(tools) == {"delegate", "pos__sales_summary"} and "2026-10-05" in tools["pos__sales_summary"]["input"]
    assert tools["pos__sales_summary"]["run"] == item["runs"][1]["id"] and tools["delegate"]["run"] == item["runs"][0]["id"]
    assert sum(m["calls"] for m in item["models"]) == 4 and sum(m["input"] for m in item["models"]) == 400
    assert [a["text"] for a in item["answers"]] == ["Bugun 12,4 mln so'm savdo bo'ldi — bu demo ma'lumot. Manba: https://example.com/report"]
    assert item["identities"] == [{"channel": "telegram", "username": None}]
    assert monitor.item(10 ** 9) is None
    again = by_question(monitor.feed()["items"])["Omborda nima tugayapti? Qayta so'rayman"]
    earlier = monitor.context(again["id"])["messages"]
    assert [(m["direction"], m["status"], m["text"]) for m in earlier] == [("in", "failed", "Omborda nima tugayapti?")]


def test_work_in_progress_is_live_and_the_watcher_reports_each_change(tmp_path):
    api, engine, gw, monitor = seeded(tmp_path)
    cur = monitor.cursor()
    events, cur = monitor.changes(cur)
    assert [e["type"] for e in events] == ["live"] and events[0]["live"] == []      # nothing new, nobody working
    gate, inside = threading.Event(), threading.Event()
    script = ScriptedLLM([{"tool": "attendance:attendance_day", "input": {}}, "Hammasi keldi."])

    def slow(*a, **k):
        reply = script.complete(*a, **k)
        if reply.stop_reason == "end_turn":
            inside.set()
            gate.wait(10)
        return reply
    engine.llm.complete = slow
    worker = threading.Thread(target=ask, args=(gw, 7, HR, "Bugun hamma keldimi?"))
    worker.start()
    assert inside.wait(10)
    events, cur = monitor.changes(cur)
    card = next(e["item"] for e in events if e["type"] == "item")
    assert card["question"] == "Bugun hamma keldimi?" and card["status"] == "answering" and card["run"]
    live = next(e["live"] for e in events if e["type"] == "live")
    assert len(live) == 1 and live[0]["message"] == card["id"] and live[0]["agent"] == "hr.head"
    assert live[0]["doing"] == {"agent": "hr.head", "what": "tool", "tool": "attendance__attendance_day",
                                "at": live[0]["doing"]["at"]}
    assert monitor.feed(status="answering")["items"][0]["id"] == card["id"]
    events, cur = monitor.changes(cur)
    assert events == []                                                                  # nothing changed meanwhile
    gate.set()
    worker.join(10)
    events, cur = monitor.changes(cur)
    done = next(e["item"] for e in events if e["type"] == "item")
    assert done["id"] == card["id"] and done["status"] == "answered" and done["answer"] == "Hammasi keldi."
    assert next(e["live"] for e in events if e["type"] == "live") == []


def test_numbers_people_and_insights(tmp_path):
    _, _, _, monitor = seeded(tmp_path)
    stats = monitor.stats("today")
    assert (stats["questions"], stats["answered"], stats["failed"], stats["refused"], stats["open"]) == (5, 4, 1, 1, 0)
    assert stats["people"] == 3 and stats["flagged"] == 2 and stats["cost"] > 0 and stats["p50"] is not None
    assert len(stats["series"]) == 24 and sum(b["n"] for b in stats["series"]) == 5
    assert sum(b["bad"] for b in stats["series"]) == 2
    week = monitor.stats("7d")
    assert len(week["series"]) == 7 and week["series"][-1]["n"] == 5
    people = {p["name"]: p for p in monitor.people("7d")["people"]}
    aziz = people["Aziz"]
    assert (aziz["questions"], aziz["refused"], aziz["flagged"]) == (2, 1, 2) and aziz["departments"] == {"hr": 2}
    assert aziz["identities"] == [{"channel": "telegram", "username": None}] and aziz["last_at"]
    assert people["Sardor"]["failed"] == 1 and people["Otabek"]["owner"] is True and people["Otabek"]["cost"] > 0
    assert people["Kamola"]["questions"] == 0 and people["Kamola"]["last_at"] is None    # a member who never wrote
    insights = monitor.insights("7d")
    agents = {a["agent"]: a for a in insights["agents"]}
    assert agents["hr.head"]["questions"] == 2 and agents["taminot.head"]["refused"] == 1
    assert insights["fronts"] == [{"front": "main", "questions": 5, "people": 3}]
    work = {w["agent"]: w for w in insights["work"]}
    assert work["bi.bi"]["delegations"] == 1 and work["leadership.coo"]["runs"] == 1
    tools = {t["name"]: t for t in insights["tools"]}
    assert tools["pos__sales_summary"]["calls"] == 1 and tools["pos__sales_summary"]["system"]
    assert insights["models"] and sum(h["n"] for h in insights["hours"]) == 5


def test_each_agents_numbers_add_up_to_the_kpis(tmp_path):
    """The sidebar's departments and a department's or an agent's page add up the agents' own numbers for the range:
    questions asked of the agent and how they ended, the ones worth a look, and what its own model calls cost (a
    delegated agent was asked nothing yet costs; an agent that was only refused is there too)."""
    _, engine, _, monitor = seeded(tmp_path)
    engine.llm = ScriptedLLM(["Kunlik hisobot tayyor."])
    engine.run("hr.head", "Kunlik hisobotni tayyorla", kind="schedule")            # its scheduled work: in its cost
    stats = monitor.stats("today")
    agents = {a["agent"]: a for a in stats["agents"]}
    for key in ("questions", "answered", "failed", "refused", "flagged"):
        assert sum(a[key] for a in agents.values()) == stats[key], key
    assert sum(a["cost"] for a in agents.values()) == pytest.approx(stats["cost"])
    assert {k: agents["hr.head"][k] for k in ("questions", "answered", "failed", "refused", "flagged")} == \
        {"questions": 2, "answered": 2, "failed": 0, "refused": 0, "flagged": 1}
    assert (agents["data.head"]["questions"], agents["data.head"]["failed"]) == (2, 1)
    assert (agents["bi.bi"]["questions"], agents["taminot.head"]["refused"], agents["taminot.head"]["flagged"]) == (0, 1, 1)
    assert agents["bi.bi"]["cost"] > 0 and agents["hr.head"]["cost"] > agents["leadership.coo"]["cost"] > 0
    assert [a["agent"] for a in stats["agents"]] == sorted(agents)
    assert monitor.stats("7d")["agents"] == stats["agents"]                      # everything happened today


def test_costs_say_where_the_money_went(tmp_path):
    _, engine, _, monitor = seeded(tmp_path)
    engine.llm = ScriptedLLM(["Kunlik hisobot tayyor."])
    engine.run("hr.head", "Kunlik hisobotni tayyorla", kind="schedule")
    engine.store.record_usage("leadership.coo", "tts:openrouter-tts", {}, 0.01)        # a voice answer: no run
    costs = monitor.costs("today")
    stats = monitor.stats("today")
    assert costs["range"] == "today" and len(costs["series"]) == 24
    assert costs["total"]["cost"] == pytest.approx(stats["cost"]) and costs["total"]["cost"] > 0.01
    assert sum(b["usd"] for b in costs["series"]) == pytest.approx(costs["total"]["cost"])
    assert costs["total"]["calls"] > 0 and costs["total"]["input"] > 0 and costs["total"]["output"] > 0
    assert costs["prev_cost"] == 0 and costs["spent_today"] == pytest.approx(costs["total"]["cost"])
    assert costs["budget"] == engine.org["llm"]["daily_budget_usd"]
    kinds = {k["kind"]: k for k in costs["kinds"]}
    assert set(kinds) == {"question", "schedule", "voice"}
    assert kinds["question"]["started"] >= 4 and 0 < kinds["question"]["delegated"] < kinds["question"]["cost"]
    assert kinds["schedule"]["started"] == 1 and kinds["schedule"]["delegated"] == 0
    assert kinds["voice"]["cost"] == pytest.approx(0.01) and kinds["voice"]["started"] == 0
    assert sum(k["cost"] for k in costs["kinds"]) == pytest.approx(costs["total"]["cost"])
    agents = {a["agent"]: a for a in costs["agents"]}
    assert agents["bi.bi"]["cost"] > 0 and agents["hr.head"]["calls"] >= 1
    assert "tts:openrouter-tts" in agents["leadership.coo"]["models"]
    assert [a["cost"] for a in costs["agents"]] == sorted((a["cost"] for a in costs["agents"]), reverse=True)
    assert {m["model"] for m in costs["models"]} >= {"tts:openrouter-tts"} and all("cache_write" in m for m in costs["models"])
    dearest = costs["dearest"][0]                                       # the question delegated to BI
    sales = by_question(monitor.feed()["items"])["Bugun qancha sotdik?"]
    assert (dearest["kind"], dearest["agent"], dearest["agents"], dearest["runs"]) == ("question", "leadership.coo", 2, 2)
    assert dearest["message"] == sales["id"] and dearest["text"] == "Bugun qancha sotdik?" and dearest["run"] == sales["run"]
    assert dearest["cost"] == pytest.approx(sales["cost"])
    report = next(d for d in costs["dearest"] if d["kind"] == "schedule")
    assert report["message"] is None and report["text"] == "Kunlik hisobotni tayyorla"
    assert costs["schedules"] == [{"agent": "hr.head", "kind": "schedule", "task": "Kunlik hisobotni tayyorla", "times": 1,
                                   "runs": 1, "cost": pytest.approx(report["cost"])}]
    week = monitor.costs("7d")
    assert len(week["series"]) == 7 and week["series"][-1]["usd"] == pytest.approx(costs["total"]["cost"])
    assert len(monitor.costs("30d")["series"]) == 30 and monitor.costs("nonsense")["range"] == "7d"


def test_sources_read_documents_web_links_and_cut_records():
    monitor = Monitor(".", store=None, org={"connectors": {"pos": {"connector": "billz", "name": "Billz", "mode": "real"}},
                                            "company": {"name": "x"}})
    events = [
        {"kind": "sources", "agent": "package:knowledge", "detail": json.dumps({"sources": ["hr/qoidalar.md", "hr/ta'til.pdf"]})},
        {"kind": "tool", "agent": "hr.head", "detail": json.dumps({"name": "knowledge__search", "error": False, "input": {"query": "ta'til"}})},
        {"kind": "tool", "agent": "bi.bi", "detail": '{"name": "pos__sales_summary", "error": false, "demo": true, "input": {"x": "' + "y" * 50},
        {"kind": "tool", "agent": "hr.head", "detail": json.dumps({"name": "web_search", "error": False, "input": {"query": "mehnat kodeksi"}})},
        {"kind": "tool", "agent": "hr.head", "detail": json.dumps({"name": "delegate", "error": False, "input": {}})},
        {"kind": "tool", "agent": "hr.head", "detail": json.dumps({"name": "recall", "error": True, "input": {}})},
    ]
    found = {s["type"]: s for s in monitor.sources(events, ["Manba: https://lex.uz/docs/123. va https://lex.uz/docs/123"])}
    assert found["system"]["label"] == "Billz" and found["system"]["demo"] is True                 # read from a cut record
    assert found["documents"]["items"] == ["hr/qoidalar.md", "hr/ta'til.pdf"]
    assert found["package"]["cap"] == "knowledge" and found["package"]["calls"] == 1
    assert found["web"]["calls"] == 1 and found["web"]["links"] == ["https://lex.uz/docs/123"]
    assert found["memory"]["errors"] == 1 and "delegate" not in json.dumps(found)
    assert [s["type"] for s in monitor.sources(events)][:2] == ["system", "documents"]
    assert detail_of('{"name": "x", "error": true, "inp')["error"] is True and detail_of(None) == {}


def test_a_package_log_is_linked_to_the_run_it_happened_in(tmp_path):
    from agentco.runtime.packages import App
    written = []

    class Engine:
        store = type("S", (), {"audit": lambda self, *a: written.append(a)})()
        run_id = staticmethod(lambda: 42)
    hub = type("Hub", (), {"engine": Engine(), "company_dir": tmp_path})()
    App(hub, {"id": "knowledge"}, tmp_path).log("sources", {"sources": ["a.md"]})
    assert written == [("package:knowledge", "sources", {"sources": ["a.md"]}, 42)]


@pytest.fixture()
def served(tmp_path):
    api, engine, gw, monitor = seeded(tmp_path)
    server = UIServer(tmp_path / "client-demo", 0, token="secret-key", monitor=monitor)
    server.watcher.interval = 0.1
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server, engine, gw
    server.shutdown()
    server.server_close()


def get(server, path, token="secret-key", host="127.0.0.1"):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    conn.request("GET", path, headers={"Host": host, **({"X-Agentco-Token": token} if token else {})})
    res = conn.getresponse()
    data = res.read()
    conn.close()
    return res.status, res.getheader("Content-Security-Policy"), data


def test_the_monitor_is_the_home_page_local_and_key_protected(served):
    server, _, _ = served
    status, csp, html = get(server, "/", token=None)
    assert status == 200 and b"/static/app/assets/monitor-" in html and "script-src 'self'" in csp     # React
    assert get(server, "/board", token=None)[0] == 200 and b"/static/app/assets/board-" in get(server, "/board", token=None)[2]
    assert get(server, "/api/monitor/feed", token=None)[0] == 401
    assert get(server, "/api/monitor/feed", token="wrong")[0] == 401
    assert get(server, "/api/monitor/feed", host="evil.example")[0] == 403
    status, _, data = get(server, "/api/monitor/feed?status=refused")
    assert status == 200 and [i["question"] for i in json.loads(data)["items"]] == ["/taminot un narxi qancha?"]
    meta = json.loads(get(server, "/api/monitor/meta")[2])
    assert meta["company"] == "Demo Burger" and meta["fronts"]["main"]["type"] == "telegram"
    assert meta["agents"]["hr.head"]["department"] == "hr" and meta["people"]["Otabek"]["owner"] is True
    for path in ("stats?range=7d", "people?range=30d", "insights", "costs?range=30d", "live", "context?id=1"):
        assert get(server, f"/api/monitor/{path}")[0] == 200, path
    item_id = json.loads(get(server, "/api/monitor/feed")[2])["items"][0]["id"]
    assert json.loads(get(server, f"/api/monitor/item?id={item_id}")[2])["id"] == item_id
    assert get(server, "/api/monitor/item?id=999999")[0] == 404
    assert get(server, "/api/monitor/nope")[0] == 404


def test_the_stream_sends_the_work_in_progress_then_each_new_question(served):
    server, engine, gw = served
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    conn.request("GET", "/api/monitor/stream?t=secret-key", headers={"Host": "127.0.0.1"})
    res = conn.getresponse()
    assert res.status == 200 and res.getheader("Content-Type").startswith("text/event-stream")

    def next_event():
        while True:
            line = res.readline().decode()
            if line.startswith("data: "):
                return json.loads(line[6:])
    assert next_event() == {"type": "live", "live": []}
    time.sleep(0.3)                                                 # the watcher has its starting point
    engine.llm = ScriptedLLM(["Ha, hammasi joyida."])
    ask(gw, 20, HR, "Hammasi joyidami?")
    seen = []
    deadline = time.time() + 10
    while time.time() < deadline:
        event = next_event()
        seen.append(event)
        if event["type"] == "item" and event["item"]["status"] == "answered":
            break
    item = [e for e in seen if e["type"] == "item"][-1]["item"]
    assert item["question"] == "Hammasi joyidami?" and item["answer"] == "Ha, hammasi joyida."
    res.close()                                                  # the page goes away
    conn.close()
    for n in range(30, 60):                       # every change makes the server write: a closed page is let go
        if not server.watcher.subscribers:
            break
        engine.llm = ScriptedLLM(["ok"])
        ask(gw, n, HR, f"yana {n}")
        time.sleep(0.3)
    assert server.watcher.subscribers == []


def test_a_company_without_its_database_yet_says_what_to_do(tmp_path):
    from agentco.apps.pages.services.monitor import MonitorError
    scratch = Store()                                # a schema of its own …
    empty = Store(scratch.dsn, schema=scratch.schema + "_never", read_only=True)   # … next to one never prepared
    monitor = Monitor(tmp_path, store=empty, org={"company": {"name": "x"}, "agents": {}, "departments": {}})
    with pytest.raises(MonitorError) as caught:
        monitor.feed()
    assert caught.value.code == "db.empty" and "start" in str(caught.value)


def test_the_monitor_reads_through_a_store_that_cannot_write(tmp_path):
    api, engine, gw, monitor = seeded(tmp_path)
    assert monitor.feed()["items"]
    with pytest.raises(Exception, match="read-only transaction"):     # PostgreSQL itself refuses, not our code
        monitor.store.execute("DELETE FROM messages")
    assert engine.store.query("SELECT count(*) AS n FROM messages")[0]["n"] > 0


def test_the_menu_scrolls_by_itself_so_the_page_never_does():
    """Only the panes scroll, never the page: a link to #knowledge would make the browser scroll it, and nobody could
    scroll it back by hand. So the menu scrolls by itself when the window is too short for it. (That no element carries
    a route's name as its id is checked on the page itself: frontend/src/pages/monitor/MonitorPage.test.tsx.)"""
    import re
    from pathlib import Path
    built = Path(__file__).resolve().parents[1] / "agentco" / "apps" / "pages" / "static" / "app"
    page = (built / "monitor.html").read_text(encoding="utf-8")
    styles = [(built / ref).read_text(encoding="utf-8")
              for ref in re.findall(r'href="/static/app/(assets/monitor-[^"]+\.css)"', page)]
    assert styles
    rules = re.findall(r"(?<![\w-])\.nav\{([^}]*)\}", styles[0])
    assert any("overflow-y:auto" in rule for rule in rules)
    assert any("overflow:hidden" in rule for rule in re.findall(r"(?<![\w.#-])body\{([^}]*)\}", styles[0]))


def test_an_account_limited_to_a_department_sees_only_that_departments_work(tmp_path):
    """docs/web-access.md → Departments: an account limited to HR keeps of its role only the conversations, and sees
    HR's questions, labels, numbers and work alone; the pages of the whole company answer 403; another department's
    question is as if there were none. Every department again once the limit is taken off."""
    from agentco.apps.accounts.services import Auth
    from test_auth import GOOD, Browser
    _, engine, _, monitor = seeded(tmp_path)
    auth = Auth(engine.store)
    auth.accounts.create("egasi", GOOD, roles=["owner"])
    kadr = auth.accounts.create("kadr", GOOD + "k", roles=["admin"])
    server = UIServer(tmp_path / "client-demo", 0, token="secret-key", auth=auth, monitor=monitor)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        owner, hr = Browser(server), Browser(server)
        owner.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD})
        hr.call("POST", "/api/auth/login", {"login": "kadr", "password": GOOD + "k"})
        everything = owner.call("GET", "/api/monitor/feed")[1]["items"]
        assert "hr" in {i["agent"].split(".")[0] for i in everything} and len({i["agent"].split(".")[0] for i in everything}) > 1
        assert owner.call("POST", f"/api/auth/users/{kadr['id']}", {"departments": ["nope"]})[1]["code"] == "user.department_unknown"
        assert owner.call("POST", f"/api/auth/users/{kadr['id']}", {"departments": "hr"})[1]["code"] == "user.departments_bad"
        status, changed, _ = owner.call("POST", f"/api/auth/users/{kadr['id']}", {"departments": ["hr"]})
        assert status == 200 and changed["user"]["departments"] == ["hr"] and changed["user"]["roles"] == ["admin"]

        me = hr.call("GET", "/api/auth/me")[1]                       # at the next request: admin's management is gone
        assert me["departments"] == ["hr"] and me["permissions"] == ["monitor.view"]
        theirs = hr.call("GET", "/api/monitor/feed")[1]["items"]
        assert theirs and {i["agent"].split(".")[0] for i in theirs} == {"hr"}
        assert {i["id"] for i in theirs} == {i["id"] for i in everything if i["agent"].startswith("hr.")}
        assert hr.call("GET", "/api/monitor/feed?dept=taminot")[1]["items"] == []
        other = next(i for i in everything if not i["agent"].startswith("hr."))
        assert hr.call("GET", f"/api/monitor/item?id={other['id']}")[0] == 404
        assert hr.call("GET", f"/api/monitor/context?id={other['id']}")[1] == {"messages": []}
        assert hr.call("GET", f"/api/monitor/item?id={theirs[0]['id']}")[1]["id"] == theirs[0]["id"]
        meta = hr.call("GET", "/api/monitor/meta")[1]
        assert [d["id"] for d in meta["departments"]] == ["hr"] and meta["people"] == {}
        assert meta["agents"] and all(a.startswith("hr.") for a in meta["agents"])
        stats = hr.call("GET", "/api/monitor/stats?range=7d")[1]
        assert stats["agents"] and all(a["agent"].startswith("hr.") for a in stats["agents"])
        assert stats["questions"] == sum(a["questions"] for a in stats["agents"]) and stats["people"] == 0
        assert hr.call("GET", "/api/monitor/live")[0] == 200
        for path in ("/api/monitor/people", "/api/monitor/insights", "/api/monitor/costs", "/api/org", "/api/status"):
            status, answer, _ = hr.call("GET", path)
            assert (status, answer["code"]) == (403, "auth.departments"), path
        for path in ("/api/auth/users", "/api/setup/overview", "/api/business", "/api/staff", "/api/people"):
            assert hr.call("GET", path)[0] == 403, path
        assert hr.call("POST", "/api/ask", {"question": "x"})[0] == 403
        assert hr.call("GET", "/board")[0] == 302

        egasi = owner.call("GET", "/api/auth/me")[1]["id"]          # the last owner who sees everything stays so
        assert owner.call("POST", f"/api/auth/users/{egasi}", {"departments": ["hr"]})[1]["code"] == "owner.last"
        assert owner.call("POST", f"/api/auth/users/{kadr['id']}", {"departments": None})[1]["user"]["departments"] is None
        assert len(hr.call("GET", "/api/monitor/feed")[1]["items"]) == len(everything)
        assert hr.call("GET", "/api/setup/overview")[0] == 200             # admin again
    finally:
        server.shutdown()
        server.server_close()


def test_the_stream_shows_a_limited_account_only_its_departments():
    from agentco.apps.accounts.permissions import Principal
    from agentco.apps.pages.views.monitor import _visible
    hr = Principal("staff", 1, "Kadr", permissions=frozenset({"monitor.view"}), departments=frozenset({"hr"}))
    everyone = Principal("staff", 2, "Egasi", permissions=frozenset({"*"}))
    card = {"type": "item", "item": {"id": 5, "agent": "taminot.head"}}
    live = {"type": "live", "live": [{"run": 1, "agent": "hr.head"}, {"run": 2, "agent": "leadership.coo"}]}
    assert _visible(everyone, card) is card and _visible(everyone, live) is live
    assert _visible(hr, card) is None
    assert _visible(hr, {"type": "item", "item": {"id": 6, "agent": "hr.recruiter#2"}})["item"]["id"] == 6
    assert _visible(hr, live)["live"] == [{"run": 1, "agent": "hr.head"}]
    assert _visible(hr, {"type": "problem", "message": "x"}) == {"type": "problem", "message": "x"}
