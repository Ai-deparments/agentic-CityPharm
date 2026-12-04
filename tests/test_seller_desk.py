"""The seller desk (docs/seller-desk.md): customers write to the company's seller on Telegram and Instagram; every line
is kept; the AI seller answers through CompanyAPI on its own API front (a customer reaches the seller alone); staff
take a customer and the seller stays silent, an answer it was writing is held; the seller's tools save orders, leads,
handoffs and demand only in a customer's conversation; Meta's webhook is read only when signed; the Marketing →
Messages pages show it all for seller.view and change it for seller.answer / seller.manage, never sending a key."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from agentco.apps.seller import channels as ch
from agentco.apps.seller import desk as desk_mod
from agentco.apps.seller.desk import Desk, current_customer, plain
from agentco.apps.seller.models import (SellerChannel, SellerCustomer, SellerDemand, SellerMessage, SellerOrder,
                                        SellerSeen)
from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.envfile import read_env
from agentco.resolver import resolve
from agentco.runtime.api import CompanyAPI
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.packages import search_path
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig
from agentco.setup_text import MESSAGES
from test_auth import site  # noqa: F401 (a fixture)
from test_business_page import signed_in

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
NOW = datetime.now(timezone.utc)
CONFIG = {"company": {"id": "t", "name": "Test Co", "industry_pack": "general"},
          "people": [{"name": "Owner", "telegram_id": 1, "owner": True}],
          "departments": {"marketing": {"enabled": True, "agents": {"seller": True}}, "savdo": False, "taminot": False,
                          "moliya": False, "hr": False, "bi": False},
          "packages": {"seller-guide": True, "seller-desk": True, "knowledge": False},
          "fronts": {"seller": {"type": "api", "label": "Seller", "entry": "marketing.seller",
                                "reach": ["marketing.seller"]}}}
ENV = {"SELLER_BOT_TOKEN": "123:abc", "SELLER_REPLY_DELAY": "0.01", "META_APP_SECRET": "s3cret",
       "META_IG_USER_ID": "17841", "META_SYSTEM_USER_TOKEN": "EAAB-token", "META_PAGE_ID": "555"}


def m(store, model):
    return store.manager(model)


def db(store, model, method, *args, **kwargs):
    with store.using():
        return getattr(m(store, model), method)(*args, **kwargs)


def company(tmp_path, replies):
    folder = tmp_path / "client-t"
    folder.mkdir(exist_ok=True)
    cat = load_catalog(MARKET, company_dir=folder)
    plan = resolve(cat, CompanyConfig(**CONFIG))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    llm = ScriptedLLM(list(replies))
    engine = Engine(org, llm, Store(), packages_path=search_path(), company_dir=folder)
    return CompanyAPI(engine, folder, owner_chat="1"), engine, llm


class Sent:
    """The channels, faked: what was sent where."""

    def __init__(self, monkeypatch, fail=None):
        self.out, self.fail = [], fail
        monkeypatch.setattr(ch, "tg_send", self.tg)
        monkeypatch.setattr(ch, "ig_send", self.ig)
        monkeypatch.setattr(ch, "tg_call", lambda *a, **k: {})
        monkeypatch.setattr(ch, "ig_profile", lambda env, brand, igsid: {"name": "Dilnoza", "username": "dilnoza_x"})

    def tg(self, env, chat_id, text, markup=None):
        if self.fail:
            raise ch.SendError(self.fail)
        self.out.append(("tg", chat_id, text, markup))
        return [f"tg:{chat_id}:{1000 + len(self.out)}"]

    def ig(self, env, brand, igsid, text):
        self.out.append(("ig", igsid, text, None))
        return [f"m_{len(self.out)}"]


def tg_message(text, chat=42, mid=1, **extra):
    return {"message_id": mid, "date": int(NOW.timestamp()), "chat": {"id": chat, "type": "private"},
            "from": {"id": chat, "first_name": "Aziz", "username": "aziz_t", "language_code": "uz"},
            "text": text, **extra}


def wait_answered(d, cid):
    """The batch timer has fired; answer now (the test's own thread)."""
    with d._qlock:
        timer = d._timers.pop(cid, None)
    if timer:
        timer.cancel()
    d.flush(cid)


# ---------------------------------------------------------------------------------------------- the tables
def test_lines_are_kept_once_and_the_list_shows_who_waits(tmp_path):
    _, engine, _ = company(tmp_path, ["OK"])
    store = engine.store
    c = db(store, SellerCustomer, "touch", "tg", "42", NOW, name="Aziz", username="aziz_t")
    again = db(store, SellerCustomer, "touch", "tg", "42", NOW, name="", username="")
    assert again["id"] == c["id"] and again["name"] == "Aziz"                 # an empty name never replaces one
    assert db(store, SellerMessage, "log", c["id"], "in", "customer", "Salom", NOW, mid="tg:42:1")
    assert db(store, SellerMessage, "log", c["id"], "in", "customer", "Salom", NOW, mid="tg:42:1") is None
    rows = db(store, SellerCustomer, "conversations")
    assert len(rows) == 1 and rows[0]["waiting_since"] is not None and rows[0]["last_text"] == "Salom"
    db(store, SellerMessage, "log", c["id"], "out", "bot", "Assalomu alaykum", NOW + timedelta(seconds=1))
    assert db(store, SellerCustomer, "conversations")[0]["waiting_since"] is None
    assert db(store, SellerCustomer, "conversations", "aziz")[0]["id"] == c["id"]
    assert db(store, SellerCustomer, "conversations", "yo'q-narsa") == []
    for i in range(25):
        db(store, SellerCustomer, "add_missed", c["id"], f"Customer: {i}")
    missed = db(store, SellerCustomer, "take_missed", c["id"])
    assert missed[0] == "Customer: 5" and missed[-1] == "Customer: 24" and len(missed) == 20
    assert db(store, SellerCustomer, "take_missed", c["id"]) == []
    assert db(store, SellerDemand, "add", c["id"], "Keratin  MASKA", "out_of_stock", NOW)
    assert not db(store, SellerDemand, "add", c["id"], "keratin maska", "out_of_stock", NOW)   # once a day
    assert db(store, SellerSeen, "first_time", "tg:1", NOW) and not db(store, SellerSeen, "first_time", "tg:1", NOW)


# ---------------------------------------------------------------------------------------------- the desk
def test_the_desks_own_words_are_in_the_companys_language_whatever_the_customers_app_says(tmp_path, monkeypatch):
    api, engine, _ = company(tmp_path, ["OK"])
    sent = Sent(monkeypatch)
    d = Desk(engine, api, ENV)
    english = tg_message("/start")
    english["from"]["language_code"] = "en"                    # an Uzbek customer whose Telegram app is in English
    d.telegram(english)
    assert sent.out[0][2].startswith("Assalomu alaykum! Test Co ga xush kelibsiz")


def test_a_telegram_customer_is_answered_by_the_seller_alone_and_every_line_is_kept(tmp_path, monkeypatch):
    seen = {}
    api, engine, llm = company(tmp_path, ["Assalomu alaykum! Keratin shampun bor. Telefon raqamingizni yozing."])
    sent = Sent(monkeypatch)
    original = api.ask

    def ask(*args, **kwargs):
        seen.update(customer=current_customer(), kwargs=kwargs)
        return original(*args, **kwargs)
    monkeypatch.setattr(api, "ask", ask)
    d = Desk(engine, api, ENV)
    d.telegram(tg_message("/start reklama1"))
    d.telegram(tg_message("Keratin shampun bormi?", mid=2))
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
    assert c["source"] == "tg:reklama1"
    assert sent.out[0][2].startswith("Assalomu alaykum! Test Co ga xush kelibsiz")   # /start: no model asked
    wait_answered(d, c["id"])
    assert seen["kwargs"]["agent"] == "marketing.seller" and seen["kwargs"]["anonymous"] is True
    assert seen["customer"]["id"] == c["id"] and current_customer() is None
    assert llm.calls and "Keratin shampun bormi?" in json.dumps(llm.calls[0]["messages"], ensure_ascii=False)
    text, markup = sent.out[-1][2], sent.out[-1][3]
    assert text.startswith("Assalomu alaykum! Keratin shampun bor")
    assert markup["keyboard"][0][0]["request_contact"] is True                  # the answer asks for the phone
    lines = db(engine.store, SellerMessage, "page", c["id"], 50)["rows"]
    assert [(r["direction"], r["author"], r["kind"]) for r in lines] == [
        ("in", "customer", "command"), ("out", "bot", "dm"), ("in", "customer", "dm"), ("out", "bot", "dm")]



def test_the_seller_remembers_the_conversation_and_new_starts_a_fresh_one(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, ["Ha, bor: 120 000 so'm.", "Yetkazib berish bepul.", "Assalomu alaykum!",
                                          "Albatta.", "Salom!"])
    sent = Sent(monkeypatch)
    asked = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda *a, **k: asked.append(k.get("memory")) or original(*a, **k))
    d = Desk(engine, api, ENV)
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)

    def say(text, mid):
        d.telegram(tg_message(text, mid=mid))
        wait_answered(d, c["id"])
        return json.dumps(llm.calls[-1]["messages"], ensure_ascii=False)
    say("Keratin shampun bormi?", 1)
    assert "Keratin shampun bormi?" in say("Yetkazib berish bormi?", 2)        # it remembers what was said
    assert asked[0] == {"tokens": 15000.0, "days": 30.0, "messages": 60.0}     # the seller's own window, not the company's
    d.telegram(tg_message("/new", mid=3))
    assert sent.out[-1][2] == MESSAGES["seller_new"]["uz"]                     # a new conversation, said so
    fresh = say("Salom", 4)
    assert "Keratin" not in fresh and "Yetkazib" not in fresh                  # the old one is not in its memory
    lines = db(engine.store, SellerMessage, "page", c["id"], 20)["rows"]
    assert "Keratin shampun bormi?" in [r["text"] for r in lines]               # but still on the page

    event = {"object": "instagram", "entry": [{"id": "17841", "messaging": [
        {"sender": {"id": "9001"}, "recipient": {"id": "17841"}, "timestamp": int(NOW.timestamp() * 1000),
         "message": {"mid": "mid.new", "text": "/new"}}]}]}
    body = json.dumps(event).encode()
    assert d.instagram(body, signed(body)) == 200                               # Direct too
    assert sent.out[-1][:2] == ("ig", "9001") and sent.out[-1][2] in {MESSAGES["seller_new"][x] for x in ("uz", "ru", "en")}
    monkeypatch.setenv("SELLER_MEMORY_TOKENS", "2000")
    assert Desk(engine, api, {**ENV, "SELLER_MEMORY_TOKENS": "2000"}).memory()["tokens"] == 2000.0


def test_a_fronts_own_memory_window_replaces_the_companys(tmp_path):
    _, engine, _ = company(tmp_path, [])
    conv = engine.conversations
    assert conv.limits() == (20, 7.0, 24000)                                    # the company's (conversations: defaults)
    assert conv.limits({"tokens": 15000, "days": 30, "messages": 60}) == (60, 30.0, 45000)
    assert conv.limits({"chars": 10}) == (20, 7.0, 1000)                        # never under 1000 characters
    assert conv.limits({"messages": 10_000, "days": 0}) == (500, 0.01, 24000)

def test_staff_takes_the_customer_the_seller_is_silent_and_sees_what_was_written_later(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, ["Javob 1", "Javob 2"])
    sent = Sent(monkeypatch)
    d = Desk(engine, api, ENV)
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW, name="Aziz")
    db(engine.store, SellerCustomer, "pause", c["id"], NOW + timedelta(days=1), "Malika", NOW)
    d.telegram(tg_message("Narxi qancha?"))
    wait_answered(d, c["id"])
    assert not llm.calls and not sent.out                                   # silent: staff answers
    db(engine.store, SellerCustomer, "add_missed", c["id"], "Shop staff: 120 000 so'm")
    db(engine.store, SellerCustomer, "pause", c["id"], None, None, NOW)       # given back
    d.telegram(tg_message("Rahmat, olaman", mid=2))
    wait_answered(d, c["id"])
    told = json.dumps(llm.calls[0]["messages"], ensure_ascii=False)
    assert "Customer: Narxi qancha?" in told and "Shop staff: 120 000 so'm" in told and "Rahmat, olaman" in told
    assert sent.out[-1][2] == "Javob 1"



def test_a_customer_left_waiting_after_a_silence_is_answered_once_given_back(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, ["Assalomu alaykum!", "Kutganingiz uchun rahmat: ha, bor!", "Yana savol?"])
    sent = Sent(monkeypatch)
    d = Desk(engine, api, ENV)
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
    d.telegram(tg_message("Salom", mid=1))
    wait_answered(d, c["id"])
    db(engine.store, SellerCustomer, "pause", c["id"], NOW + timedelta(minutes=30), "Malika", NOW)   # staff took them
    d.telegram(tg_message("Shampun bormi?", mid=2))
    wait_answered(d, c["id"])
    assert len(sent.out) == 1 and d.wake_waiting() == 0                         # with staff: nobody answers it
    db(engine.store, SellerCustomer, "pause", c["id"], None, None, NOW)        # "Back to the seller"
    assert d.wake_waiting() == 1
    d.flush(c["id"])                                                            # until its worker is done
    assert sent.out[-1][2] == "Kutganingiz uchun rahmat: ha, bor!"             # answered without a new message
    prompt = json.dumps(llm.calls[-1]["messages"], ensure_ascii=False)
    assert "Shampun bormi?" in prompt and "given this customer back" in prompt
    assert d.wake_waiting() == 0                                                # answered: not again
    db(engine.store, SellerCustomer, "pause", c["id"], NOW - timedelta(minutes=1), "Malika", NOW)   # a pause that ran out
    db(engine.store, SellerCustomer, "add_missed", c["id"], "Customer: Yana bormi?")
    db(engine.store, SellerMessage, "log", c["id"], "in", "customer", "Yana bormi?", NOW + timedelta(seconds=5), mid="tg:42:9")
    assert d.wake_waiting() == 1                                                # the end of a pause wakes it too
    d.flush(c["id"])
    assert sent.out[-1][2] == "Yana savol?"

def test_an_answer_written_while_staff_took_the_customer_is_held(tmp_path, monkeypatch):
    api, engine, _ = company(tmp_path, ["Kech qolgan javob"])
    sent = Sent(monkeypatch)
    d = Desk(engine, api, ENV)
    original = api.ask

    def ask(*args, **kwargs):
        turn = original(*args, **kwargs)
        db(engine.store, SellerCustomer, "pause", current_customer()["id"], NOW + timedelta(hours=1), "Malika", NOW)
        return turn
    monkeypatch.setattr(api, "ask", ask)
    d.telegram(tg_message("Salom"))
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
    wait_answered(d, c["id"])
    assert not sent.out
    last = db(engine.store, SellerMessage, "page", c["id"], 5)["rows"][-1]
    assert (last["author"], last["error"], last["text"]) == ("bot", "held", "Kech qolgan javob")


def writes_again(d, api, texts):
    """The customer writes each of `texts` while the seller is writing an answer (one per answer, in turn)."""
    original, todo = api.ask, list(texts)

    def ask(*args, **kwargs):
        turn = original(*args, **kwargs)
        if todo:
            cid = current_customer()["id"]
            d.telegram(tg_message(todo.pop(0), mid=100 + len(todo)))
            with d._qlock:
                timer = d._timers.pop(cid)
            timer.cancel()
            d._fire(cid)                                    # the quick-messages wait is over: ready, in order
        return turn
    return ask


def test_a_message_written_while_the_seller_writes_is_answered_with_it(tmp_path, monkeypatch):
    """The owner, 2026-11-12: the first answer waits; one answer for the same matter, its own message for another."""
    api, engine, llm = company(tmp_path, ["Ha, keratin shampun bor.",
                                          "Ha, keratin shampun bor.\n---\nToshkent bo'ylab yetkazib beramiz."])
    sent = Sent(monkeypatch)
    d = Desk(engine, api, ENV)
    monkeypatch.setattr(api, "ask", writes_again(d, api, ["Yetkazib berish bormi?"]))
    d.telegram(tg_message("Keratin shampun bormi?"))
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
    wait_answered(d, c["id"])
    assert [o[2] for o in sent.out] == ["Ha, keratin shampun bor.", "Toshkent bo'ylab yetkazib beramiz."]
    second = json.dumps(llm.calls[1]["messages"], ensure_ascii=False)
    assert "Your unsent answer:\\nHa, keratin shampun bor." in second and "Yetkazib berish bormi?" in second
    rows = db(engine.store, SellerMessage, "page", c["id"], 10)["rows"]
    assert [(r["direction"], r["text"]) for r in rows] == [
        ("in", "Keratin shampun bormi?"), ("in", "Yetkazib berish bormi?"),
        ("out", "Ha, keratin shampun bor."), ("out", "Toshkent bo'ylab yetkazib beramiz.")]   # the draft never went
    assert not d._drafts and not d._held


def test_a_customer_who_keeps_writing_still_gets_an_answer(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, ["Birinchi", "Ikkinchi", "Uchinchi", "To'rtinchi"])
    sent = Sent(monkeypatch)
    d = Desk(engine, api, ENV)
    monkeypatch.setattr(api, "ask", writes_again(d, api, ["2", "3", "4"]))
    d.telegram(tg_message("1"))
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
    wait_answered(d, c["id"])
    assert len(llm.calls) == 4 and [o[2] for o in sent.out] == ["Uchinchi", "To'rtinchi"]   # HOLD_MAX (2) held


def test_an_answer_goes_as_separate_messages_only_where_the_seller_split_it():
    assert desk_mod.parts("Bir.\n---\nIkki.\n\n ----  \nUch.\n---\nTo'rt.") == ["Bir.", "Ikki.", "Uch.\n\nTo'rt."]
    assert desk_mod.parts("Narxi — menejerda. A---B\n- ro'yxat") == ["Narxi — menejerda. A---B\n- ro'yxat"]
    assert desk_mod.parts("---\nSalom\n---\n") == ["Salom"] and desk_mod.parts("") == []


def test_ai_off_on_a_channel_keeps_messages_for_staff_and_test_mode_answers_only_testers(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, ["OK"])
    sent = Sent(monkeypatch)
    db(engine.store, SellerChannel, "set_ai", "tg", False, "Malika", NOW)
    d = Desk(engine, api, ENV)
    d.telegram(tg_message("Salom"))
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
    wait_answered(d, c["id"])
    assert not llm.calls and db(engine.store, SellerCustomer, "row", c["id"])["missed"] == ["Customer: Salom"]
    db(engine.store, SellerChannel, "set_ai", "tg", True, "Malika", NOW)
    test = Desk(engine, api, {**ENV, "SELLER_LIVE": "false", "SELLER_TESTERS": "7"})
    test.telegram(tg_message("/start"))
    assert not sent.out and not llm.calls                                   # not a tester: nothing goes out


def test_in_test_mode_a_tester_is_answered_where_the_channels_ai_is_off(tmp_path, monkeypatch):
    from agentco.apps.seller.models import SellerSetting, SellerTester
    api, engine, llm = company(tmp_path, ["Salom, tester!"])
    sent = Sent(monkeypatch)
    db(engine.store, SellerChannel, "set_ai", "tg", False, "Begzod", NOW)              # test mode switched it off
    db(engine.store, SellerSetting, "flip", "test_mode", True, "Begzod", NOW)
    db(engine.store, SellerTester, "add", "telegram", "42", "Begzod", NOW)
    d = Desk(engine, api, ENV)
    d.telegram(tg_message("Salom"))                                                     # the tester (chat 42)
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
    wait_answered(d, c["id"])
    assert sent.out and sent.out[-1][2] == "Salom, tester!"
    d.telegram(tg_message("Salom", chat=43))                                            # anyone else: nothing
    other = db(engine.store, SellerCustomer, "touch", "tg", "43", NOW)
    wait_answered(d, other["id"])
    assert len(sent.out) == 1 and len(llm.calls) == 1
    assert db(engine.store, SellerCustomer, "row", other["id"])["missed"] == ["Customer: Salom"]   # kept for staff


def test_the_pages_reply_delay_wins_over_env_and_an_instagram_name_is_read_with_the_ai_off(tmp_path, monkeypatch):
    from agentco.apps.seller.models import SellerSetting
    api, engine, llm = company(tmp_path, ["OK"])
    Sent(monkeypatch)
    d = Desk(engine, api, {**ENV, "SELLER_REPLY_DELAY": "3"})
    assert d.reply_delay() == 3
    db(engine.store, SellerSetting, "put", "reply_delay", "15", "Begzod", NOW)
    d._delay = None                                                                     # TEST_EVERY later
    assert d.reply_delay() == 15
    db(engine.store, SellerChannel, "set_ai", "ig", False, "Begzod", NOW)                # nobody answers on Instagram
    looked = []
    monkeypatch.setattr(ch, "ig_profile", lambda env, brand, igsid: looked.append(igsid) or {
        "name": "Dilnoza", "username": "dilnoza_x"})
    event = {"object": "instagram", "entry": [{"id": "17841", "messaging": [
        {"sender": {"id": "9101"}, "recipient": {"id": "17841"}, "timestamp": int(NOW.timestamp() * 1000),
         "message": {"mid": "mid.p1", "text": "110 ga 40 sm bo'lish kerak"}}]}]}
    body = json.dumps(event).encode()
    assert d.instagram(body, signed(body)) == 200
    c = db(engine.store, SellerCustomer, "touch", "ig", "9101", NOW)
    wait_answered(d, c["id"])
    c = db(engine.store, SellerCustomer, "row", c["id"])
    assert looked == ["9101"] and (c["name"], c["username"]) == ("Dilnoza", "dilnoza_x") and not llm.calls


def test_a_failed_send_is_kept_with_why_and_the_customer_still_waits(tmp_path, monkeypatch):
    api, engine, _ = company(tmp_path, ["Javob"])
    Sent(monkeypatch, fail="tg_blocked")
    d = Desk(engine, api, ENV)
    d.telegram(tg_message("Salom"))
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
    wait_answered(d, c["id"])
    last = db(engine.store, SellerMessage, "page", c["id"], 5)["rows"][-1]
    assert last["error"] == "tg_blocked" and last["author"] == "bot"
    assert db(engine.store, SellerCustomer, "conversations")[0]["waiting_since"] is not None


def test_the_sellers_tools_save_only_in_a_customers_conversation(tmp_path, monkeypatch):
    replies = [{"tool": "seller-desk:save_lead", "input": {"customer_name": "Aziz", "phone": "+998 90 123 45 67",
                                                          "interest": "Keratin shampun 2 dona"}},
               {"tool": "seller-desk:note_demand", "input": {"product": "Qora niqob", "status": "not_sold"}},
               "Ma'lumotlaringiz saqlandi, menejer qo'ng'iroq qiladi."]
    api, engine, llm = company(tmp_path, replies)
    sent = Sent(monkeypatch)
    d = Desk(engine, api, ENV)
    d.telegram(tg_message("Olaman. Aziz, +998 90 123 45 67"))
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
    wait_answered(d, c["id"])
    assert "seller-desk__save_lead" in llm.calls[0]["tools"]
    leads = db(engine.store, SellerOrder, "of_customer", c["id"])
    assert [(o["kind"], o["name"], o["phone"]) for o in leads] == [("lead", "Aziz", "+998 90 123 45 67")]
    assert db(engine.store, SellerDemand, "of_customer", c["id"])[0]["status"] == "not_sold"
    assert sent.out[-1][2].startswith("Ma'lumotlaringiz saqlandi")
    assert sent.out[-1][3] is None                                          # a phone given: no phone button
    # anywhere else (a staff member asking the seller on the board) the tools save nothing
    llm2 = ScriptedLLM([{"tool": "seller-desk:save_order", "input": {"items": [{"name": "X", "quantity": 1}],
                                                                      "customer_name": "A", "phone": "+998901112233",
                                                                      "delivery": "pickup", "address": "do'kon"}},
                        "OK"])
    engine.llm = llm2
    engine.run("marketing.seller", "buyurtma qil")
    assert "only in a customer's conversation" in json.dumps(llm2.calls[-1]["messages"], ensure_ascii=False)
    assert len(db(engine.store, SellerOrder, "of_customer", c["id"])) == 1


def test_a_matter_goes_to_a_manager_once_and_a_greeting_never_passes_it_again(tmp_path, monkeypatch):
    replies = [{"tool": "seller-desk:handoff_to_manager",
                "input": {"reason": "ish so'rovi", "summary": "Marketing bo'limida ishlamoqchi"}},
               "Savolingizni menejerga yetkazdim.",
               {"tool": "seller-desk:handoff_to_manager",                   # a "salom" later: the model passes it again
                "input": {"reason": "ish so'rovi", "summary": "Marketingda ishlash", "phone": "+998 90 123 45 67"}},
               "Assalomu alaykum! Qanday yordam bera olaman?",
               {"tool": "seller-desk:handoff_to_manager",
                "input": {"reason": "shikoyat", "summary": "Buyurtma kelmadi", "new_matter": True}},
               "Shikoyatingizni menejerga yetkazdim."]
    api, engine, llm = company(tmp_path, replies)
    Sent(monkeypatch)
    d = Desk(engine, api, ENV)
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
    for i, text in enumerate(("Marketingda ishlamoqchiman", "Salom", "Buyurtmam kelmadi"), 1):
        d.telegram(tg_message(text, mid=i))
        wait_answered(d, c["id"])
    handoffs = [o for o in db(engine.store, SellerOrder, "of_customer", c["id"]) if o["kind"] == "handoff"]
    assert [o["summary"] for o in handoffs] == ["shikoyat: Buyurtma kelmadi", "ish so'rovi: Marketing bo'limida ishlamoqchi"]
    assert handoffs[1]["phone"] == "+998 90 123 45 67"                   # the phone given later joins the first
    seen = json.dumps(llm.calls[3]["messages"], ensure_ascii=False)
    assert "already with a manager" in seen and "do not pass it again" in seen
    assert "greet back first" in json.dumps(llm.calls[0], ensure_ascii=False)
    for o in handoffs:                                                      # staff closed them: a matter may come again
        db(engine.store, SellerOrder, "set_status", o["id"], "done", "Malika", NOW)
    assert db(engine.store, SellerOrder, "open_handoff", c["id"], NOW - timedelta(days=1)) is None


def test_a_post_the_customer_sent_is_read_by_its_caption_first(tmp_path, monkeypatch):
    """A customer sends one of our reels: the seller reads its caption (seller-desk:look_at_post) and answers from it;
    a link that is not one of our posts says so; a reel shared in Direct keeps its caption and media id."""
    from agentco.apps.marketing.models import MarketingPost
    replies = [{"tool": "seller-desk:look_at_post", "input": {"link": "https://www.instagram.com/reel/ABC123xyz/?igsh=q1"}},
               {"tool": "seller-desk:look_at_post", "input": {"link": "https://www.instagram.com/p/NOTOURS99/"}},
               "Ha, bu Keratin shampun, 115 000 so'm."]
    api, engine, llm = company(tmp_path, replies)
    sent = Sent(monkeypatch)
    db(engine.store, MarketingPost, "put", [{
        "brand": "Alfa", "media_id": "178001", "posted_at": NOW - timedelta(days=2), "kind": "reel",
        "caption": "Keratin shampun: sochni 3 haftada tiklaydi. Narxi 115 000 so'm.",
        "link": "https://www.instagram.com/reel/ABC123xyz/", "read_at": NOW}])
    d = Desk(engine, api, ENV)
    d.telegram(tg_message("https://www.instagram.com/reel/ABC123xyz/ shu bormi?"))
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
    wait_answered(d, c["id"])
    assert {"seller-desk__look_at_post", "video__watch_video"} <= set(llm.calls[0]["tools"])
    seen = json.dumps(llm.calls[1]["messages"], ensure_ascii=False)
    assert "Keratin shampun: sochni 3 haftada tiklaydi" in seen and '\\"found\\": true' in seen
    assert '\\"video\\": true' in seen
    seen = json.dumps(llm.calls[2]["messages"], ensure_ascii=False)
    assert '\\"found\\": false' in seen and "video:watch_video" in seen
    assert sent.out[-1][2] == "Ha, bu Keratin shampun, 115 000 so'm."
    assert "A link to one of our posts or reels" in json.dumps(llm.calls[0], ensure_ascii=False)
    line = desk_mod.shared_note("ig_reel", {"title": "Yangi  krem\nnamlik uchun", "reel_video_id": "178002",
                                            "url": "https://lookaside.fbsbx.com/x.mp4"})
    assert line == "[reels ulashildi: matni: «Yangi krem namlik uchun»; id: 178002]"
    assert desk_mod.shared_note("share", {"url": "https://www.instagram.com/p/XYZ12345/"}) == \
        "[post ulashildi: https://www.instagram.com/p/XYZ12345/]"
    assert desk_mod.shared_note("image", {"url": "https://x"}) == "[rasm]"


def signed(body: bytes) -> str:
    return "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()


def test_instagram_webhook_is_read_only_when_signed_and_staff_typing_in_the_app_pauses_the_seller(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, ["Ha, bor!"])
    sent = Sent(monkeypatch)
    d = Desk(engine, api, ENV)
    event = {"object": "instagram", "entry": [{"id": "17841", "messaging": [
        {"sender": {"id": "9001"}, "recipient": {"id": "17841"}, "timestamp": int(NOW.timestamp() * 1000),
         "message": {"mid": "mid.1", "text": "Shampun bormi?",
                     "attachments": [{"type": "image", "payload": {"url": "https://scontent.cdninstagram.com/x.jpg"}}]}}]}]}
    body = json.dumps(event).encode()
    assert d.instagram(body, "sha256=00") == 403 and d.instagram(body, "") == 403
    assert d.instagram(body, signed(body)) == 200
    assert d.instagram(body, signed(body)) == 200                           # delivered twice: kept once
    c = db(engine.store, SellerCustomer, "touch", "ig", "9001", NOW)
    wait_answered(d, c["id"])
    assert sent.out == [("ig", "9001", "Ha, bor!", None)]
    c = db(engine.store, SellerCustomer, "row", c["id"])
    assert (c["name"], c["username"], c["source"]) == ("Dilnoza", "dilnoza_x", "organic")
    lines = db(engine.store, SellerMessage, "page", c["id"], 10)["rows"]
    assert lines[0]["text"] == "[rasm] Shampun bormi?" and lines[0]["media"][0]["kind"] == "image"
    d.ig_echo({"brand": "", "ig_user_id": "17841"}, "9001", "m_1", "Ha, bor!")    # our own message's echo
    assert not d.paused(db(engine.store, SellerCustomer, "row", c["id"]))
    d.ig_echo({"brand": "", "ig_user_id": "17841"}, "9001", "bmV3X2lnX2RtOjE", "Ha, bor!")   # Meta's other id, our words
    from datetime import datetime as _dt, timezone as _tz
    db(engine.store, SellerMessage, "log", c["id"], "out", "bot", "[rasm]", _dt.now(_tz.utc))
    d.ig_echo({"brand": "", "ig_user_id": "17841"}, "9001", "bmV3X2lnX2RtOjI", "")          # our picture's echo
    assert not d.paused(db(engine.store, SellerCustomer, "row", c["id"]))         # neither is staff typing
    assert "staff_app" not in [r["author"] for r in db(engine.store, SellerMessage, "page", c["id"], 10)["rows"]]
    d.ig_echo({"brand": "", "ig_user_id": "17841"}, "9001", "mid.staff", "Ertaga keling")
    c = db(engine.store, SellerCustomer, "row", c["id"])
    assert d.paused(c) and c["missed"] == ["Shop staff: Ertaga keling"]
    assert db(engine.store, SellerMessage, "page", c["id"], 10)["rows"][-1]["author"] == "staff_app"


def test_channels_split_long_answers_and_never_put_a_token_in_an_error(monkeypatch):
    parts = ch.split_text("so'z " * 400, ch.IG_MAX_BYTES, ch.utf8_len)
    assert all(len(p.encode()) <= ch.IG_MAX_BYTES for p in parts) and len(parts) > 1
    assert plain("**Narxi:** 115 000 so'm\n## Yetkazish\n[sayt](https://x.uz)") == "Narxi: 115 000 so'm\nYetkazish\nsayt (https://x.uz)"
    assert ch.verify_signature({"META_APP_SECRET": "k"}, b"{}", "sha256=" + hmac.new(b"k", b"{}", hashlib.sha256).hexdigest())
    assert not ch.verify_signature({}, b"{}", "sha256=x")
    accounts = ch.ig_accounts({"META_BRANDS": json.dumps({"a": {"name": "Alfa", "ig_user_id": "1", "ig_token": "IG_A",
                                                                "page_id": "p1"}, "b": {"name": "Beta"}}),
                               "IG_A": "IGAA-x"})
    assert accounts == [{"brand": "Alfa", "ig_user_id": "1", "page_id": "p1", "token": "IGAA-x", "username": ""}]
    err = ch.tg_reason("Forbidden: bot was blocked by the user")
    assert err.code == "tg_blocked" and "123:abc" not in str(err)


# ---------------------------------------------------------------------------------------------- the pages
def test_the_messages_pages_show_conversations_and_staff_answers_from_there(site, tmp_path, monkeypatch):  # noqa: F811
    server, engine, _ = site
    folder = tmp_path / "client-demo"
    (folder / ".env").write_text("SELLER_BOT_TOKEN=123:abc\n", encoding="utf-8")
    sent = Sent(monkeypatch)
    monkeypatch.setattr(ch, "telegram_health", lambda env: {"state": "ok", "code": "tg_ok", "bot": "test_bot"})
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW, name="Aziz", username="aziz_t")
    db(engine.store, SellerMessage, "log", c["id"], "in", "customer", "Narxi qancha?", NOW, mid="tg:42:1",
       media=[{"kind": "photo", "file_id": "F1"}])
    oid = db(engine.store, SellerOrder, "add", c["id"], "lead", "Shampun", NOW, name="Aziz", phone="+998901234567")
    owner = signed_in(server, engine, "boss", "owner")
    st, page, _ = owner.call("GET", "/api/seller/conversations")
    assert st == 200 and page["items"][0]["name"] == "Aziz" and page["items"][0]["leads"] == 1
    assert page["accounts"] == [{"key": "tg", "channel": "tg", "brand": "", "username": ""}]   # the bot: one account
    (folder / ".env").write_text("SELLER_BOT_TOKEN=123:abc\nMETA_BRANDS={\"a\": {\"name\": \"Alfa\", \"ig_user_id\": \"1\", "
                                 "\"ig_token\": \"IG_A\", \"instagram\": \"@alfa_official\"}}\nIG_A=IGAA-x\n", encoding="utf-8")
    db(engine.store, SellerCustomer, "touch", "ig", "77", NOW, brand="Gone")        # an account since taken away
    db(engine.store, SellerMessage, "log", db(engine.store, SellerCustomer, "touch", "ig", "77", NOW, brand="Gone")["id"],
       "in", "customer", "Salom", NOW, mid="mid.gone")
    accounts = owner.call("GET", "/api/seller/conversations")[1]["accounts"]
    assert [a["key"] for a in accounts] == ["tg", "ig:Alfa", "ig:Gone"] and accounts[1]["username"] == "alfa_official"
    assert "IGAA-x" not in json.dumps(accounts)
    st, conv, _ = owner.call("GET", f"/api/seller/conversations/{c['id']}")
    assert st == 200 and conv["customer"]["phone"] == "+998901234567" and conv["messages"][0]["media"][0]["kind"] == "photo"
    assert "file_id" not in json.dumps(conv) and "123:abc" not in json.dumps(conv)
    st, done, _ = owner.call("POST", f"/api/seller/conversations/{c['id']}/send", {"text": "120 000 so'm"})
    assert st == 200 and done["ok"] and sent.out[-1][:3] == ("tg", "42", "120 000 so'm")
    row = db(engine.store, SellerCustomer, "row", c["id"])
    assert row["taken_by"] and row["paused_until"] > NOW and row["missed"] == ["Shop staff: 120 000 so'm"]
    assert owner.call("POST", f"/api/seller/conversations/{c['id']}/release", {})[0] == 200
    assert db(engine.store, SellerCustomer, "row", c["id"])["paused_until"] is None
    assert owner.call("POST", f"/api/seller/conversations/{c['id']}/stage", {"heat": "hot"})[0] == 200
    assert owner.call("POST", f"/api/seller/conversations/{c['id']}/stage", {"heat": "boiling"})[0] == 400
    assert owner.call("POST", f"/api/seller/orders/{oid}/status", {"status": "done"})[0] == 200
    st, orders, _ = owner.call("GET", "/api/seller/orders?kind=lead&status=done")
    assert st == 200 and orders["items"][0]["handled_by"] and orders["by_status"] == {"done": 1}
    assert owner.call("GET", "/api/seller/orders?kind=lead&status=in_progress")[1]["items"] == []      # a tab per status
    assert len(owner.call("GET", "/api/seller/orders?kind=lead&status=closed")[1]["items"]) == 1
    st, ai, _ = owner.call("POST", "/api/seller/ai", {"channel": "ig", "on": False})
    assert st == 200 and ai["ai"]["ig"]["off"] and not ai["ai"]["tg"]["off"]
    st, ov, _ = owner.call("GET", "/api/seller/overview")
    assert st == 200 and ov["health"]["telegram"]["bot"] == "test_bot" and "123:abc" not in json.dumps(ov)
    audits = [r["kind"] for r in engine.store.audit_rows(50)]
    assert {"seller.sent", "seller.released", "seller.stage", "seller.order_status", "seller.ai_off"} <= set(audits)
    assert "120 000" not in json.dumps(engine.store.audit_rows(50), ensure_ascii=False, default=str)


def test_the_leads_are_shown_one_brand_at_a_time(site, tmp_path):  # noqa: F811
    """The owner, 2026-11-14: «lidlarni ko'rishda ham brandlarga mos chiqarsin, huddi habarlarga o'xshab». An amoCRM
    customer's brand is the one its chat came through (amo_brand), a lead form's its brand; one not known yet is
    shown apart."""
    server, engine, _ = site
    (tmp_path / "client-demo" / ".env").write_text(
        "META_BRANDS={\"l\": {\"name\": \"Luma\"}, \"b\": {\"name\": \"Bento Lab\"}, \"m\": {\"name\": \"Mira\"}}\n",
        encoding="utf-8")
    luma = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW, name="Dilnoza")
    db(engine.store, SellerCustomer, "set_amo_brand", luma["id"], "Luma")
    form = db(engine.store, SellerCustomer, "touch", "form", "f1", NOW, brand="Bento Lab", name="Malika")
    unknown = db(engine.store, SellerCustomer, "touch", "amo", "502", NOW, name="Aziza")
    for c, what in ((luma, "Cushion"), (luma, "Snail"), (form, "Kollagen"), (unknown, "Shampun")):
        db(engine.store, SellerOrder, "add", c["id"], "lead", what, NOW, phone="+998901234567")
    owner = signed_in(server, engine, "boss", "owner")
    st, every, _ = owner.call("GET", "/api/seller/orders?kind=lead&status=all")
    assert st == 200 and len(every["items"]) == 4 and every["brand"] == ""
    assert every["brands"] == [{"brand": "Luma", "n": 2}, {"brand": "Bento Lab", "n": 1}, {"brand": "Mira", "n": 0},
                               {"brand": "-", "n": 1}]                          # META_BRANDS' order, then none known
    assert {i["summary"]: i["brand"] for i in every["items"]}["Snail"] == "Luma"   # amoCRM rows show theirs
    st, one, _ = owner.call("GET", "/api/seller/orders?kind=lead&status=all&brand=Luma")
    assert [i["summary"] for i in one["items"]] == ["Snail", "Cushion"] and one["by_status"] == {"new": 2}
    assert one["counts"] == {"lead": 2} and one["brand"] == "Luma"
    assert [i["summary"] for i in owner.call("GET", "/api/seller/orders?kind=lead&status=all&brand=-")[1]["items"]] == \
        ["Shampun"]
    assert owner.call("GET", "/api/seller/orders?kind=lead&status=all&brand=Mira")[1]["items"] == []
    assert db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)["id"] == luma["id"]   # still one customer


def test_a_brand_removed_or_renamed_leaves_the_picker_and_its_leads_go_under_no_brand(site, tmp_path):  # noqa: F811
    """A client, 2026-11-25: four brands removed and one renamed on Marketing → Connections → Brands, one left — the
    Leads still offered all five gone ones. The picker lists the brands there are now; a gone brand's rows are counted
    and shown under «No brand»."""
    server, engine, _ = site
    (tmp_path / "client-demo" / ".env").write_text("META_BRANDS={\"r\": {\"name\": \"Aurora\"}}\n",
                                                   encoding="utf-8")
    for brand, ref, what in (("Aurora", "f9", "New"), ("Vega Lab", "f1", "Renamed"),
                             ("Nord Line", "f2", "Removed"), ("", "f3", "None")):
        c = db(engine.store, SellerCustomer, "touch", "form", ref, NOW, brand=brand, name="Mijoz")
        db(engine.store, SellerOrder, "add", c["id"], "lead", what, NOW, phone="+998901234567")
    owner = signed_in(server, engine, "boss", "owner")
    every = owner.call("GET", "/api/seller/orders?kind=lead&status=all")[1]
    assert every["brands"] == [{"brand": "Aurora", "n": 1}, {"brand": "-", "n": 3}]
    assert len(every["items"]) == 4                                                 # every row under «all brands»
    none = owner.call("GET", "/api/seller/orders?kind=lead&status=all&brand=-")[1]
    assert sorted(i["summary"] for i in none["items"]) == ["None", "Removed", "Renamed"]
    assert none["by_status"] == {"new": 3} and none["counts"] == {"lead": 3}
    one = owner.call("GET", "/api/seller/orders?kind=lead&status=all&brand=Aurora")[1]
    assert [i["summary"] for i in one["items"]] == ["New"]
    old = owner.call("GET", "/api/seller/orders?kind=lead&status=all&brand=Nord%20Line")[1]   # an old link still opens
    assert [i["summary"] for i in old["items"]] == ["Removed"]


def test_a_customer_who_came_from_an_ad_is_a_lead_from_the_first_line(site, tmp_path):  # noqa: F811
    """The owner, 2026-11-16: «o'sha kelganlarni ham lidlar qatorida ko'rsatilsin»: Bento Lab's Direct ad brought two people
    that day, kept only as hand-overs. A customer from an ad is one lead from their first line (no phone yet, dated
    when they came, the ad its source), listed with the leads; filling it in never makes a second; a lead counts as one
    the seller saved only with a phone, so the marketing numbers stay what they were."""
    server, engine, _ = site
    store = engine.store
    ig = db(store, SellerCustomer, "touch", "ig", "901", NOW, brand="Bento Lab", name="Dilnoza")
    for _ in range(2):
        db(store, SellerCustomer, "set_source_once", ig["id"], "ad:120200000000000127 · BENTO DM REELS")
    amo = db(store, SellerCustomer, "touch", "amo", "902", NOW, name="Malika")
    db(store, SellerCustomer, "set_amo_brand", amo["id"], "Bento Lab")
    db(store, SellerCustomer, "set_source_once", amo["id"], "amo:instagram_business")
    assert db(store, SellerOrder, "of_customer", amo["id"]) == []               # not known to be from an ad yet
    db(store, SellerCustomer, "set_ad_source", amo["id"], "ad:120200000000000127")   # amoCRM's lead says it is
    own = db(store, SellerCustomer, "touch", "amo", "903", NOW, name="Aziza")
    db(store, SellerCustomer, "set_source_once", own["id"], "amo:instagram_business")
    leads = {c["id"]: db(store, SellerOrder, "of_customer", c["id"]) for c in (ig, amo, own)}
    assert [(o["kind"], o["phone"], o["source"], o["status"]) for o in leads[ig["id"]]] == \
        [("lead", "", "ad:120200000000000127 · BENTO DM REELS", "new")]
    assert [o["kind"] for o in leads[amo["id"]]] == ["lead"] and leads[own["id"]] == []
    lead = leads[amo["id"]][0]["id"]
    assert db(store, SellerOrder, "fill_ad_lead", amo["id"], "Gold set", name="Malika", phone="+998901234567") == lead
    assert db(store, SellerOrder, "fill_ad_lead", amo["id"], "again", phone="+998900000000") is None   # filled once
    assert [(o["id"], o["phone"], o["summary"]) for o in db(store, SellerOrder, "of_customer", amo["id"])] == \
        [(lead, "+998901234567", "Gold set")]
    before = db(store, SellerCustomer, "touch", "ig", "904", NOW - timedelta(hours=5), brand="Bento Lab", name="Kamola")
    with store.using():                              # came from an ad before the desk made such leads itself
        m(store, SellerCustomer).filter(id=before["id"]).update(source="ad:777")
    assert db(store, SellerCustomer, "leads_for_ads", NOW - timedelta(days=1)) == 1
    assert db(store, SellerCustomer, "leads_for_ads", NOW - timedelta(days=1)) == 0
    owner = signed_in(server, engine, "boss", "owner")
    st, page, _ = owner.call("GET", "/api/seller/orders?kind=lead&status=all")
    assert st == 200 and sorted(i["source"] for i in page["items"]) == [
        "ad:120200000000000127", "ad:120200000000000127 · BENTO DM REELS", "ad:777"]
    came = db(store, SellerCustomer, "arrivals", NOW - timedelta(days=1), "UTC")
    assert came["from_ads"]["customers"] == 3 and came["leads"] == 1 and came["from_ads"]["leads"] == 1
    assert sorted((a["ad_id"], a["title"] or "", a["leads"]) for a in came["ads"]) == [
        ("120200000000000127", "", 1), ("120200000000000127", "BENTO DM REELS", 0), ("777", "", 0)]


def test_the_sellers_saved_lead_fills_the_one_an_ad_customer_has(tmp_path, monkeypatch):
    replies = [{"tool": "seller-desk:save_lead", "input": {"customer_name": "Aziz", "phone": "+998 90 123 45 67",
                                                          "interest": "Keratin shampun"}},
               "Ma'lumotlaringiz saqlandi, menejer qo'ng'iroq qiladi."]
    api, engine, _ = company(tmp_path, replies)
    Sent(monkeypatch)
    d = Desk(engine, api, ENV)
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW, name="Aziz")
    db(engine.store, SellerCustomer, "set_source_once", c["id"], "ad:555")
    d.telegram(tg_message("Olaman. Aziz, +998 90 123 45 67"))
    wait_answered(d, c["id"])
    rows = db(engine.store, SellerOrder, "of_customer", c["id"])
    assert [(o["kind"], o["phone"], o["summary"], o["source"]) for o in rows] == \
        [("lead", "+998 90 123 45 67", "Keratin shampun", "ad:555")]


def test_a_failed_staff_answer_says_why_and_gives_the_customer_back_to_the_seller(site, tmp_path, monkeypatch):  # noqa: F811
    server, engine, _ = site
    Sent(monkeypatch, fail="tg_blocked")
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW, name="Aziz")
    owner = signed_in(server, engine, "boss", "owner")
    st, done, _ = owner.call("POST", f"/api/seller/conversations/{c['id']}/send", {"text": "Salom"})
    assert st == 200 and done == {"ok": False, "code": "tg_blocked", "detail": ""}
    assert db(engine.store, SellerCustomer, "row", c["id"])["paused_until"] is None
    assert db(engine.store, SellerMessage, "page", c["id"], 5)["rows"][-1]["error"] == "tg_blocked"


def test_who_may_read_answer_and_switch(site):  # noqa: F811
    server, engine, _ = site
    c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW, name="Aziz")
    viewer = signed_in(server, engine, "watcher", "viewer")                  # no seller.* at all
    assert viewer.call("GET", "/api/seller/conversations")[0] == 403
    engine.store.execute("INSERT INTO web_role_permissions (role_id, permission) SELECT id, 'seller.view' "
                         "FROM web_roles WHERE key = 'viewer'")
    assert viewer.call("GET", "/api/seller/conversations")[0] == 200
    assert viewer.call("POST", f"/api/seller/conversations/{c['id']}/take", {})[0] == 403
    assert viewer.call("POST", "/api/seller/ai", {"channel": "all", "on": False})[0] == 403
    admin = signed_in(server, engine, "admin1", "admin")
    assert admin.call("POST", f"/api/seller/conversations/{c['id']}/take", {})[0] == 200
    assert admin.call("POST", "/api/seller/ai", {"channel": "nope", "on": False})[0] == 400



def test_marketing_connections_connect_the_sellers_own_bot_and_never_send_its_token_back(site, tmp_path, monkeypatch):  # noqa: F811
    server, engine, _ = site
    folder = tmp_path / "client-demo"
    good, wrong, hooked, ours = ("7012345678:AAH" + c * 32 for c in "gwhm")
    (folder / ".env").write_text(f"TELEGRAM_BOT_TOKEN={ours}\n", encoding="utf-8")

    def tg_call(token, method, http_timeout=30, **params):
        if token == wrong:
            raise ch.SendError("tg_refused", "Unauthorized")
        if method == "getMe":
            return {"is_bot": True, "username": "kora_seller_bot"}
        return {"url": "https://other.example/hook" if token == hooked else ""}
    monkeypatch.setattr(ch, "tg_call", tg_call)
    monkeypatch.setattr(ch, "telegram_health", lambda env: {"state": "ok", "code": "tg_ok", "bot": "kora_seller_bot"})
    owner = signed_in(server, engine, "boss", "owner")
    st, page, _ = owner.call("GET", "/api/marketing/connections")
    assert st == 200 and page["bot"] == {"set": False, "state": "off", "code": "tg_no_token"} and "systems" in page

    def connect(token):
        st, out, _ = owner.call("POST", "/api/marketing/seller-bot", {"token": token})
        return st, out.get("code") or out
    assert connect("salom") == (400, "tg_token_format")
    assert connect(wrong) == (400, "tg_token_bad")                                # Telegram does not know it
    assert connect(hooked) == (409, "tg_webhook_set")                             # another program reads that bot
    assert connect(ours) == (400, "tg_token_front")                               # the company's own bot: never
    assert "SELLER_BOT_TOKEN" not in read_env(folder / ".env")
    assert connect(good) == (200, {"ok": True, "bot": "kora_seller_bot", "same": False, "restarted": False})
    assert read_env(folder / ".env")["SELLER_BOT_TOKEN"] == good and read_env(folder / ".env")["TELEGRAM_BOT_TOKEN"] == ours
    st, page, _ = owner.call("GET", "/api/marketing/connections")
    assert page["bot"] == {"set": True, "state": "ok", "code": "tg_ok", "bot": "kora_seller_bot"}
    assert good not in json.dumps(page) and ours not in json.dumps(page)
    st, out, _ = owner.call("POST", "/api/marketing/seller-bot", {"remove": True})
    assert st == 200 and out == {"ok": True, "removed": True, "restarted": False}
    assert "SELLER_BOT_TOKEN" not in read_env(folder / ".env")
    rows = engine.store.audit_rows(50)
    kinds = [r["kind"] for r in rows]
    assert "seller.bot_token" in kinds and "seller.bot_removed" in kinds
    assert good not in json.dumps(rows, default=str) and "kora_seller_bot" in json.dumps(rows, default=str)

    viewer = signed_in(server, engine, "watcher", "viewer")                       # no marketing.* or seller.*
    assert viewer.call("GET", "/api/marketing/connections")[0] == 403
    engine.store.execute("INSERT INTO web_role_permissions (role_id, permission) SELECT id, 'marketing.view' "
                         "FROM web_roles WHERE key = 'viewer'")
    assert viewer.call("GET", "/api/marketing/connections")[0] == 200
    assert viewer.call("POST", "/api/marketing/seller-bot", {"token": good})[0] == 403   # seeing is not connecting

@pytest.fixture(autouse=True)
def no_desk():
    desk_mod.DESK = None
    yield
    desk_mod.DESK = None


def test_test_mode_answers_instagram_testers_by_username_and_keeps_the_others_answers(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, ["Ha, bor!", "Ha, bor!"])
    sent = Sent(monkeypatch)
    monkeypatch.setattr(ch, "ig_profile", lambda env, brand, igsid: {
        "name": "D", "username": "begzodasidev" if igsid == "9001" else "boshqa_odam"})
    d = Desk(engine, api, {**ENV, "SELLER_LIVE": "false", "SELLER_TESTERS": "7, @BegzodAsiDev"})

    def write(igsid, mid):
        event = {"object": "instagram", "entry": [{"id": "17841", "messaging": [
            {"sender": {"id": igsid}, "recipient": {"id": "17841"}, "timestamp": int(NOW.timestamp() * 1000),
             "message": {"mid": mid, "text": "Shampun bormi?"}}]}]}
        body = json.dumps(event).encode()
        assert d.instagram(body, signed(body)) == 200
        c = db(engine.store, SellerCustomer, "touch", "ig", igsid, NOW)
        wait_answered(d, c["id"])
        return db(engine.store, SellerMessage, "page", c["id"], 5)["rows"][-1]

    assert not write("9001", "mid.1")["error"] and sent.out == [("ig", "9001", "Ha, bor!", None)]   # the tester
    last = write("9002", "mid.2")
    assert last["error"] == "test_mode" and last["text"] == "Ha, bor!" and len(sent.out) == 1      # kept, not sent


def test_a_customers_picture_is_described_for_the_seller_and_the_page_when_the_company_has_the_key(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, ["Ha, bunday vyveska qilamiz!", "Ha!"])
    sent = Sent(monkeypatch)
    jpeg = b"\xff\xd8\xff\xe0" + b"0" * 64
    looked = []
    monkeypatch.setattr(ch, "ig_file", lambda url: (jpeg, "image/jpeg"))
    monkeypatch.setattr(ch, "tg_file", lambda env, file_id: (jpeg, "image/jpeg"))
    monkeypatch.setattr(ch, "see_picture", lambda env, data, mime: looked.append((data, mime)) or
                        "Do'kon fasadi, ustida \"NON\" degan yorug' harflar.")
    d = Desk(engine, api, {**ENV, "OPENROUTER_API_KEY": "sk-or-v1-test"})
    event = {"object": "instagram", "entry": [{"id": "17841", "messaging": [
        {"sender": {"id": "9001"}, "recipient": {"id": "17841"}, "timestamp": int(NOW.timestamp() * 1000),
         "message": {"mid": "mid.p1", "text": "Shunaqasi qancha?",
                     "attachments": [{"type": "image", "payload": {"url": "https://scontent.cdninstagram.com/x.jpg"}}]}}]}]}
    body = json.dumps(event).encode()
    assert d.instagram(body, signed(body)) == 200
    c = db(engine.store, SellerCustomer, "touch", "ig", "9001", NOW)
    wait_answered(d, c["id"])
    line = db(engine.store, SellerMessage, "page", c["id"], 5)["rows"][0]["text"]
    assert line == "[rasm: «Do'kon fasadi, ustida \"NON\" degan yorug' harflar.»] Shunaqasi qancha?"
    assert looked == [(jpeg, "image/jpeg")] and "NON" in json.dumps(llm.calls[-1]["messages"], ensure_ascii=False)
    d.telegram(tg_message("", chat=42, photo=[{"file_id": "small"}, {"file_id": "big"}]))   # the bot's photo too
    t = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
    wait_answered(d, t["id"])
    assert db(engine.store, SellerMessage, "page", t["id"], 5)["rows"][0]["text"].startswith("[rasm: «Do'kon fasadi")


def test_the_pages_test_mode_and_testers_win_over_env_within_seconds(tmp_path, monkeypatch):
    from agentco.apps.seller.models import SellerSetting, SellerTester
    api, engine, llm = company(tmp_path, ["Ha!", "Ha!", "Ha!"])
    sent = Sent(monkeypatch)
    monkeypatch.setattr(ch, "ig_profile", lambda env, brand, igsid: {
        "name": "D", "username": "dilnoza_x" if igsid == "9001" else "boshqa_odam"})
    db(engine.store, SellerSetting, "flip", "test_mode", True, "Begzod", NOW)          # .env says live: the page wins
    assert db(engine.store, SellerTester, "add", "instagram", "dilnoza_x", "Begzod", NOW)
    assert db(engine.store, SellerTester, "add", "instagram", "dilnoza_x", "Begzod", NOW) is None   # once
    d = Desk(engine, api, ENV)

    def write(igsid, mid):
        event = {"object": "instagram", "entry": [{"id": "17841", "messaging": [
            {"sender": {"id": igsid}, "recipient": {"id": "17841"}, "timestamp": int(NOW.timestamp() * 1000),
             "message": {"mid": mid, "text": "Salom"}}]}]}
        body = json.dumps(event).encode()
        assert d.instagram(body, signed(body)) == 200
        c = db(engine.store, SellerCustomer, "touch", "ig", igsid, NOW)
        wait_answered(d, c["id"])
        return db(engine.store, SellerMessage, "page", c["id"], 5)["rows"][-1]

    assert not write("9001", "mid.t1")["error"] and len(sent.out) == 1                  # the page's tester
    assert write("9002", "mid.t2")["error"] == "test_mode" and len(sent.out) == 1         # anyone else: kept
    db(engine.store, SellerSetting, "flip", "test_mode", False, "Begzod", NOW)
    d._testing = None                                                                    # TEST_EVERY later
    assert not write("9002", "mid.t3")["error"] and len(sent.out) == 2                  # off: everyone
