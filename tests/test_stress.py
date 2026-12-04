"""Load: many people at once, the same approval pressed twice, two runtimes on one database, a burst of requests on the
HTTP API, the daily budget under a burst, and a burst of Telegram messages. The model is a fake that takes a little
time, so requests really overlap. AGENTCO_STRESS=5 runs everything five times bigger."""

from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import httpx

from agentco.runtime.api import FrontError
from agentco.runtime.engine import BudgetExceeded, Engine
from agentco.runtime.llm import LLMReply, ScriptedLLM
from agentco.runtime.scheduler import due_jobs, run_due
from agentco.runtime.store import Store
from test_permissions import BUYER, HR, OWNER, SUPPLY, company

SCALE = max(1, int(os.environ.get("AGENTCO_STRESS", "1")))
NOTES = {"moliya": "MOLIYA-SIR", "taminot": "TAMINOT-QAYD", "hr": "HR-QAYD", "data": "DATA-QAYD"}


class RecallThenAnswer:
    """A model that takes `delay` seconds, asks `recall` first and then repeats what it saw: any note a person may not
    see would show up in their answer. Safe to call from many threads."""

    def __init__(self, delay: float = 0.01):
        self.delay, self.lock, self.calls = delay, threading.Lock(), 0

    def complete(self, model, tier, system, messages, tools, web=False):
        with self.lock:
            self.calls += 1
        time.sleep(self.delay)
        seen = [b["content"] for m in messages if m["role"] == "user" and isinstance(m["content"], list)
                for b in m["content"] if b.get("type") == "tool_result"]
        usage = {"input_tokens": 100, "output_tokens": 20}
        if not seen:
            return LLMReply([{"type": "tool_use", "id": "c1", "name": "recall", "input": {"query": ""}}], "tool_use", usage, model)
        return LLMReply([{"type": "text", "text": "SEEN " + seen[0]}], "end_turn", usage, model)


def visible(answer: str):
    return {d for d, note in NOTES.items() if note in answer}


def with_notes(engine):
    for dept, note in NOTES.items():
        engine.store.remember(f"{dept}.head", dept, note)


def test_many_people_at_once_each_see_only_their_own(tmp_path):
    api, engine, _ = company(tmp_path)
    with_notes(engine)
    engine.llm = RecallThenAnswer()
    who = {OWNER: set(NOTES), HR: {"hr"}, SUPPLY: {"taminot", "data"}, BUYER: set()}    # one agent: not its head's notes
    jobs = [tid for tid in who for _ in range(40 * SCALE // len(who))]

    def ask(tid):
        return tid, api.ask("main", "nimalarni bilasan?", person=api.person(telegram_id=tid)).text

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=32) as pool:
        answers = list(pool.map(ask, jobs))
    took = time.time() - t0
    leaks = [(tid, visible(text)) for tid, text in answers if visible(text) != who[tid]]
    assert leaks == [], leaks[:5]
    calls = engine.store._all("SELECT COUNT(*) AS n FROM usage")[0]["n"]
    assert calls == engine.llm.calls == 2 * len(jobs)                    # every model call was counted, none lost
    assert took < len(jobs) * 2 * engine.llm.delay                      # they overlapped instead of queueing
    print(f"\n{len(jobs)} questions from 4 people in parallel: {took:.2f}s, no leaks")


def test_an_approval_pressed_twice_at_the_same_moment_runs_once(tmp_path):
    api, engine, _ = company(tmp_path)
    inspector = next(a for a in engine.agents if a.startswith("sifat.inspector"))
    engine.llm = ScriptedLLM([{"tool": "inspection:record_defect", "input": {"inspection_id": "x", "text": "sovun yo'q"}}, "ok"])
    engine.run(inspector, "kamchilik yoz")
    aid = engine.store.pending_approvals()[0]["id"]
    impl = engine.connector_tools["inspection"]
    real, ran = impl["record_defect"], []
    impl["record_defect"] = lambda **kw: ran.append(kw) or real(**kw)
    owner = api.person(telegram_id=OWNER)

    def press(_):
        try:
            return api.decide("main", owner, aid, True)
        except FrontError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=20) as pool:
        outcomes = list(pool.map(press, range(20)))
    assert len([k for k in ran if not k.get("dry_run")]) == 1, outcomes      # the change itself happened once
    assert engine.store._all("SELECT status FROM approvals WHERE id=%s", (aid,))[0]["status"] == "done"


def test_two_runtimes_on_one_database_run_each_schedule_once(tmp_path):
    api, first, _ = company(tmp_path)
    when = datetime(2026, 10, 5, 3, 17)                                          # nothing else is due at this minute
    for aid in ("hr.head", "taminot.head", "data.head"):
        first.agents[aid]["schedules"] = [{"cron": "daily@03:17", "task": f"{aid} hisoboti"}]
    assert len(due_jobs(first.org, when)) == 3
    twin = Store(first.store.dsn, schema=first.store.schema)                      # a second runtime, same database
    second = Engine(first.org, ScriptedLLM(["ikkinchi"] * 10), twin, packages_path=[])
    first.llm = ScriptedLLM(["birinchi"] * 10)
    with ThreadPoolExecutor(max_workers=2) as pool:
        lines = sum(pool.map(lambda e: list(run_due(e, when)), (first, second)), [])
    assert len(lines) == 3 and len(first.llm.calls) + len(second.llm.calls) == 3
    twin.close()


def test_the_http_api_holds_up_under_a_burst(tmp_path):
    from agentco.runtime.http_api import HttpFront
    key = "s" * 32
    api, engine, _ = company(tmp_path, fronts={"app": {"type": "api", "entry": "coo", "reach": ["coo", "taminot"], "port": 8300,
                                                    "acts_for": "*"}})
    with_notes(engine)
    engine.llm = RecallThenAnswer()
    api.fronts["app"]["port"] = 0
    front = HttpFront(api, "app", key).start()
    try:
        good = httpx.Client(base_url=front.url, headers={"Authorization": f"Bearer {key}"}, timeout=30)
        bad = httpx.Client(base_url=front.url, headers={"Authorization": "Bearer " + "x" * 32}, timeout=30)
        n = 60 * SCALE

        def ask_until_answered(_):
            tries, t0 = 0, time.time()
            while True:
                tries += 1
                r = good.post("/v1/ask", json={"text": "?", "user": "Sardor"})
                if r.status_code != 429:                       # busy: the front answers 4 at a time and says so at once
                    return r, tries, time.time() - t0
                time.sleep(0.02)

        t0 = time.time()
        with ThreadPoolExecutor(max_workers=24) as pool:
            ok = list(pool.map(ask_until_answered, range(n)))
            refused = list(pool.map(lambda _: bad.post("/v1/ask", json={"text": "?", "user": "Otabek"}), range(n // 3)))
        took = time.time() - t0
        assert [r.status_code for r, _, _ in ok] == [200] * n
        assert {frozenset(visible(r.json()["answer"])) for r, _, _ in ok} == {frozenset({"taminot"})}   # his, within the app's reach
        assert {r.status_code for r in refused} == {401}
        busy = sum(t - 1 for _, t, _ in ok)
        print(f"\n{n} API questions ({busy} 'busy, retry' answers on the way) + {n // 3} with a wrong key: {took:.2f}s")
    finally:
        front.stop()


def test_the_daily_budget_under_a_burst_overshoots_by_at_most_the_questions_in_flight(tmp_path):
    api, engine, _ = company(tmp_path)
    engine.llm = RecallThenAnswer(delay=0.05)
    per_question = None
    engine.run("hr.head", "o'lchov")
    per_question = engine.store.spent_today()
    engine.budget = per_question * 5                                              # room for 5 more
    person = api.person(telegram_id=OWNER)

    def ask(_):
        try:
            api.ask("main", "?", person=person)
            return "ran"
        except BudgetExceeded:
            return "stopped"

    with ThreadPoolExecutor(max_workers=10) as pool:
        outcomes = list(pool.map(ask, range(30)))
    spent = engine.store.spent_today()
    assert outcomes.count("stopped") >= 10                                        # the budget does stop a burst
    assert spent <= engine.budget + 10 * per_question * 1.01                      # at most one question per worker over
    print(f"\nbudget {engine.budget:.4f}: {outcomes.count('ran')} ran, spent {spent:.4f} "
          f"({(spent / engine.budget - 1) * 100:+.0f}%)")


def test_a_burst_of_telegram_messages_is_answered_in_parallel(tmp_path):
    from agentco.runtime.telegram import TelegramGateway
    api, engine, _ = company(tmp_path)
    engine.llm = RecallThenAnswer(delay=0.2)
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    sent = []
    gw.me = {"username": "demo_bot"}
    gw.call = lambda method, **p: sent.append((method, p)) or {"message_id": 1}
    people = [OWNER, HR, SUPPLY, BUYER] * 2
    updates = [{"update_id": i + 1, "message": {"message_id": i + 1, "chat": {"id": tid, "type": "private"},
                                                 "from": {"id": tid}, "text": "salom"}} for i, tid in enumerate(people)]
    t0 = time.time()
    gw.handle_updates(updates, wait=True)
    took = time.time() - t0
    replies = [p for m, p in sent if m == "sendMessage" and p.get("text") != "⏳"]     # not the "working…" sign
    assert len(replies) == len(people)
    assert took < len(people) * 2 * 0.2 / 2, f"{took:.1f}s: one message at a time"   # 8 people do not wait in one line
    print(f"\n{len(people)} Telegram messages at once: {took:.2f}s")
