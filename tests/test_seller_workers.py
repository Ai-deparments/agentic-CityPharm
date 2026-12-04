"""The seller desk under load (docs/seller-desk.md → Load): every customer line is journaled in PostgreSQL before it is
confirmed to Telegram or Meta (a restart or a crash loses none, a repeated delivery is answered once, a line cut off
while being answered is not answered twice), many customers are answered at once by SELLER_WORKERS workers, one
customer's lines go in order to one worker at a time and never hold up a worker, and the customer sees "typing…" while
the seller writes. PostgreSQL only: no Redis, no Celery."""

from __future__ import annotations

import json
import threading
import time

import pytest
from django.db import OperationalError

from agentco.apps.conversations.models import InboxItem
from agentco.apps.seller import channels as ch
from agentco.apps.seller import desk as desk_mod
from agentco.apps.seller.desk import Desk, current_customer
from agentco.apps.seller.models import SellerChannel, SellerCustomer, SellerMessage
from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.resolver import resolve
from agentco.runtime.api import CompanyAPI
from agentco.runtime.engine import Engine
from agentco.runtime.llm import LLMReply, ScriptedLLM
from agentco.runtime.packages import search_path
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig
from agentco.setup_text import MESSAGES
from test_seller_desk import CONFIG, ENV, MARKET, NOW, Sent, db, signed, tg_message

FALLBACK = {MESSAGES["seller_fallback"][lang] for lang in ("uz", "ru", "en")}


class SlowLLM(ScriptedLLM):
    """A model that takes `delay` seconds an answer; counts how many answer at once, in all and per customer."""

    def __init__(self, delay: float, text: str = "Javob"):
        super().__init__([])
        self.delay, self.text = delay, text
        self.lock = threading.Lock()
        self.active, self.peak, self.per_customer, self.overlap = 0, 0, {}, False

    def complete(self, model, tier, system, messages, tools, web: bool = False) -> LLMReply:
        who = (current_customer() or {}).get("id")
        with self.lock:
            self.calls.append({"messages": messages, "customer": who})
            self.active += 1
            self.peak = max(self.peak, self.active)
            self.per_customer[who] = self.per_customer.get(who, 0) + 1
            self.overlap = self.overlap or self.per_customer[who] > 1
        time.sleep(self.delay)
        with self.lock:
            self.active -= 1
            self.per_customer[who] -= 1
        return LLMReply([{"type": "text", "text": self.text}], "end_turn", {"input_tokens": 100, "output_tokens": 20}, model)


def build(tmp_path, llm):
    folder = tmp_path / "client-t"
    folder.mkdir(exist_ok=True)
    cat = load_catalog(MARKET, company_dir=folder)
    plan = resolve(cat, CompanyConfig(**CONFIG))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, llm, Store(), packages_path=search_path(), company_dir=folder)
    return CompanyAPI(engine, folder, owner_chat="1"), engine


def journal(store, front):
    with store.using():
        return list(store.manager(InboxItem).filter(front=front).order_by("id").values("key", "status", "payload"))


def wait_for(check, seconds=15.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


SLOW = {**ENV, "SELLER_REPLY_DELAY": "60"}             # the quick-messages wait never ends by itself: flush() decides


def test_a_line_is_journaled_before_it_is_answered_never_with_a_position_and_a_repeat_is_answered_once(tmp_path, monkeypatch):
    api, engine = build(tmp_path, ScriptedLLM(["Assalomu alaykum!"]))
    sent = Sent(monkeypatch)
    d = Desk(engine, api, SLOW)
    message = tg_message("Do'koningiz qayerda?", location={"latitude": 41.311081, "longitude": 69.240562})
    d.telegram(message)
    rows = journal(engine.store, d.front)
    assert [(r["key"], r["status"]) for r in rows] == [("tg:42:1", "pending")]   # kept before anything is answered
    assert rows[0]["payload"]["message"]["location"] == {"shared": True} and "41.31" not in json.dumps(rows[0]["payload"])
    d.telegram(message)                                                        # Telegram delivers it again
    cid = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)["id"]
    assert len(d._queued[cid]) == 1 and len(journal(engine.store, d.front)) == 1
    d.flush(cid)
    assert [t for _, _, t, _ in sent.out] == ["Assalomu alaykum!"]
    assert [r["status"] for r in journal(engine.store, d.front)] == ["done"]
    assert d._answering == set() and d._waiting == {}


def test_a_restart_answers_what_was_never_started_and_does_not_answer_twice_what_was_cut_off(tmp_path, monkeypatch):
    llm = ScriptedLLM(["Ha, bor!"])
    api, engine = build(tmp_path, llm)
    sent = Sent(monkeypatch)
    before = Desk(engine, api, SLOW)
    before.telegram(tg_message("Shampun bormi?", chat=42))                       # never started
    before.telegram(tg_message("Buyurtma beraman", chat=43, mid=7))              # being answered when it stopped
    before.inbox.start(before.front, "tg:43:7")
    before.stop()                                                                # the runtime stopped

    after = Desk(engine, api, SLOW)
    assert after.recover() == 1
    after._pool.shutdown(wait=True)
    assert len(llm.calls) == 1 and "Shampun bormi?" in json.dumps(llm.calls[0]["messages"], ensure_ascii=False)
    to = {chat: text for _, chat, text, _ in sent.out}
    assert to["42"] == "Ha, bor!"                                                # answered after the restart
    assert to["43"] in FALLBACK                                                  # told a manager will answer, not re-run
    assert {r["key"]: r["status"] for r in journal(engine.store, after.front)} == {"tg:42:1": "done", "tg:43:7": "interrupted"}
    c43 = db(engine.store, SellerCustomer, "touch", "tg", "43", NOW)["id"]
    lines = db(engine.store, SellerMessage, "page", c43, 10)["rows"]
    assert [(r["direction"], r["text"]) for r in lines][0] == ("in", "Buyurtma beraman")   # kept for staff to see
    assert Desk(engine, api, SLOW).recover() == 0                               # nothing left for the next restart


def test_many_customers_are_answered_at_once_and_one_customers_lines_go_to_one_worker_in_order(tmp_path, monkeypatch):
    llm = SlowLLM(0.4)
    api, engine = build(tmp_path, llm)
    sent = Sent(monkeypatch)
    d = Desk(engine, api, {**ENV, "SELLER_WORKERS": "10", "SELLER_REPLY_DELAY": "0.05"})
    assert d.workers == 10
    started = time.monotonic()
    for chat in range(100, 110):                                                 # ten customers write at once
        d.telegram(tg_message(f"Narxi qancha? {chat}", chat=chat))
    assert wait_for(lambda: len(sent.out) >= 10)
    took = time.monotonic() - started
    assert took < 2.0, took                                                      # one after another would take 4 s
    assert llm.peak >= 5 and not llm.overlap

    llm.calls.clear()
    d.telegram(tg_message("Birinchi savol", chat=200, mid=1))                    # a customer writes while being answered
    assert wait_for(lambda: llm.active == 1)
    d.telegram(tg_message("Ikkinchi savol", chat=200, mid=2))
    d.telegram(tg_message("Salom", chat=201, mid=1))                             # someone else is not held up meanwhile
    assert wait_for(lambda: sum(1 for _, chat, _, _ in sent.out if chat == "201") == 1)
    assert wait_for(lambda: sum(1 for _, chat, _, _ in sent.out if chat == "200") == 1)
    assert not llm.overlap                                                       # never two answers for one customer at once
    order = [json.dumps(c["messages"], ensure_ascii=False) for c in llm.calls if c["customer"] == d.db(SellerCustomer, "touch", "tg", "200", NOW)["id"]]
    assert "Birinchi savol" in order[0] and "Ikkinchi savol" in order[1] and "Ikkinchi savol" not in order[0]
    assert "Your unsent answer" in order[1]                                      # written meanwhile: one answer for both
    time.sleep(0.5)
    assert sum(1 for _, chat, _, _ in sent.out if chat == "200") == 1           # the first answer never went alone
    assert all(r["status"] == "done" for r in journal(engine.store, d.front))


def test_while_the_database_cannot_keep_a_line_nothing_is_confirmed_and_it_comes_again(tmp_path, monkeypatch):
    api, engine = build(tmp_path, ScriptedLLM(["Ha, bor!"]))
    sent = Sent(monkeypatch)
    d = Desk(engine, api, SLOW)
    real = d.inbox.journal
    down = {"on": True}

    def journal_or_fail(front, items):
        if down["on"]:
            raise OperationalError("the database is restarting")
        return real(front, items)
    monkeypatch.setattr(d.inbox, "journal", journal_or_fail)

    event = {"object": "instagram", "entry": [{"id": "17841", "messaging": [
        {"sender": {"id": "9001"}, "recipient": {"id": "17841"}, "timestamp": int(NOW.timestamp() * 1000),
         "message": {"mid": "mid.9", "text": "Shampun bormi?"}}]}]}
    body = json.dumps(event).encode()
    assert d.instagram(body, signed(body)) == 500                                # Meta tries again later
    down["on"] = False
    assert d.instagram(body, signed(body)) == 200
    assert d.instagram(body, signed(body)) == 200                                # and once more: answered once
    d.flush(db(engine.store, SellerCustomer, "touch", "ig", "9001", NOW)["id"])
    assert sent.out == [("ig", "9001", "Ha, bor!", None)]

    # Telegram: the offset does not move past a line the database did not keep
    down["on"], polls = True, []
    update = {"update_id": 500, "message": tg_message("Salom", chat=77, mid=3)}

    def tg_call(token, method, **kw):
        if method != "getUpdates":
            return {"username": "seller_bot"} if method == "getMe" else {}
        polls.append(kw["offset"])
        if len(polls) == 2:
            down["on"] = False                                                   # back after the first failure
        if len(polls) > 2:
            d._stop.set()
            return []
        return [update]
    monkeypatch.setattr(ch, "tg_call", tg_call)
    d._poll_forever()
    assert polls[:2] == [0, 0] and polls[2] == 501                               # asked again from the same place
    assert db(engine.store, SellerChannel, "offset", "tg") == 501
    assert [r["key"] for r in journal(engine.store, d.front) if r["key"].startswith("tg:")] == ["tg:77:3"]
    d.stop()


def test_the_customer_sees_typing_while_the_seller_writes(tmp_path, monkeypatch):
    api, engine = build(tmp_path, SlowLLM(0.6))
    sent = Sent(monkeypatch)
    typing = []
    monkeypatch.setattr(ch, "tg_call", lambda token, method, **kw: typing.append(kw.get("chat_id")) or {}
                        if method == "sendChatAction" else {})
    monkeypatch.setattr(desk_mod, "TYPING_EVERY", 0.1)
    d = Desk(engine, api, SLOW)
    d.telegram(tg_message("Salom", chat=55))
    d.flush(db(engine.store, SellerCustomer, "touch", "tg", "55", NOW)["id"])
    assert sent.out[-1][2] == "Javob" and len(typing) >= 3 and set(typing) == {"55"}
    count = len(typing)
    time.sleep(0.3)
    assert len(typing) == count                                                  # it stops with the answer


@pytest.mark.parametrize("given, workers", [("", None), ("3", 3), ("abc", None), ("1000", 64), ("0", None)])
def test_the_number_of_workers_is_seller_workers_else_the_fronts_concurrency(tmp_path, given, workers):
    api, engine = build(tmp_path, ScriptedLLM([]))
    d = Desk(engine, api, {**ENV, "SELLER_WORKERS": given})
    assert d.workers == (workers or api.concurrency("seller"))
