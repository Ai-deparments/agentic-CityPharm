"""The seller's working hours and evening rule in amoCRM's chats (the owner, 2026-11-14; docs/seller-desk.md → Working
hours, The evening question): in working hours (SELLER_WORK_HOURS) the seller asks the name, the phone and the problem
and hands the customer to an operator; after hours it works the lead as before. At SELLER_EVENING a customer who wrote
that day and went silent after the seller's answer gets one short question the seller writes from the conversation (or
none); one still silent at the next evening has their lead closed as not sold."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from agentco.apps.seller import channels as ch
from agentco.apps.seller import desk as desk_mod
from agentco.apps.seller.desk import Desk
from agentco.apps.seller.models import SellerCustomer, SellerMessage, SellerOrder
from agentco.runtime import clock
from agentco.runtime.clock import company_now
from test_seller_amocrm import AMO, KEY, Amo, ai_on, hook
from test_seller_desk import NOW, company, db, wait_answered


@pytest.fixture(autouse=True)
def no_desk():
    desk_mod.DESK = None
    yield
    desk_mod.DESK = None


def test_working_hours_and_the_evening_are_read_from_the_settings():
    week = {"SELLER_WORK_HOURS": "Mon-Sat 09:00-18:00"}
    assert ch.work_hours(week) == ({0, 1, 2, 3, 4, 5}, 540, 1080)
    assert ch.work_hours({"SELLER_WORK_HOURS": "dushanba-shanba 09:00-18:00"}) == ch.work_hours(week)
    assert ch.work_hours({"SELLER_WORK_HOURS": "Sat-Mon 10:00-14:00"})[0] == {5, 6, 0}       # across the week's end
    assert ch.work_hours({}) is None and ch.work_hours({"SELLER_WORK_HOURS": "always"}) is None
    monday, sunday = datetime(2026, 11, 16, 10, 0), datetime(2026, 11, 15, 10, 0)
    assert ch.at_work(week, monday) and not ch.at_work(week, sunday)
    assert not ch.at_work(week, datetime(2026, 11, 16, 18, 0)) and ch.at_work(week, datetime(2026, 11, 16, 17, 59))
    assert not ch.at_work({}, monday)                                         # not set: always "after hours"
    assert ch.evening_at({"SELLER_EVENING": "22:00"}) == 22 * 60
    assert ch.evening_at({"SELLER_EVENING": "off"}) is None and ch.evening_at({}) is None
    assert ch.evening_at({"SELLER_EVENING": "25:00"}) is None


def test_after_hours_the_customer_is_told_when_people_are_at_work_again():
    week = {"SELLER_WORK_HOURS": "Mon-Sat 09:00-18:00"}
    assert ch.work_when(week, datetime(2026, 11, 14, 18, 30)) == "dushanba kuni soat 09:00 da"   # Saturday evening
    assert ch.work_when(week, datetime(2026, 11, 15, 12, 0)) == "ertaga soat 09:00 da"           # Sunday
    assert ch.work_when(week, datetime(2026, 11, 16, 8, 0)) == "bugun soat 09:00 da"             # Monday, early
    assert ch.work_when(week, datetime(2026, 11, 16, 19, 0)) == "ertaga soat 09:00 da"
    assert ch.work_when(week, datetime(2026, 11, 16, 10, 0)) == ""                               # at work
    assert ch.work_when({}, datetime(2026, 11, 14, 20, 0)) == ""                                 # hours not set


def test_after_hours_the_price_hand_over_names_the_real_time(tmp_path, monkeypatch):
    """The owner, 2026-11-14: the guide's «ertaga soat 09:00 da menejerimiz bog'lanadi» promised a manager to customers
    nobody was given, and on a Saturday evening; now a manager is promised only at the hand-over, with the real time."""
    tasks = []
    monkeypatch.setattr(ch, "amo_task", lambda env, lead, contact, text, responsible=0: tasks.append(text) or "leads")
    monkeypatch.setattr(ch, "amo_move_lead", lambda env, lead, stage: "moved")
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    monkeypatch.setattr(ch, "at_work", lambda env, moment=None: False)
    monkeypatch.setattr(ch, "work_when", lambda env, moment=None: "dushanba kuni soat 09:00 da")
    replies = [{"tool": "seller-desk:hand_over", "input": {"need": "aknega Collagen T"}},
               "Dushanba kuni soat 09:00 da menejerimiz narxlar haqida ma'lumot beradi — telefon raqamingizni yozib "
               "qoldiring.",
               {"tool": "seller-desk:hand_over", "input": {"need": "aknega Collagen T", "phone": "90 123 45 67"}},
               "Dushanba kuni soat 09:00 da menejerimiz narxlar haqida ma'lumot beradi."]
    api, engine, llm = company(tmp_path, replies)
    Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, {**AMO, "SELLER_WORK_HOURS": "Mon-Sat 09:00-18:00"})
    desk_mod.DESK = d
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    assert d.amocrm(hook("Narxi qancha?"), KEY) == 200
    wait_answered(d, c["id"])
    first = json.dumps([llm.calls[0]["system"], llm.calls[0]["messages"]], ensure_ascii=False)
    assert "outside the company's working hours" in first and "until dushanba kuni soat 09:00 da" in first
    assert "Dushanba kuni soat 09:00 da menejerimiz narxlar" in json.dumps(llm.calls[1]["messages"][-1],
                                                                           ensure_ascii=False)   # the phone first
    assert d.amocrm(hook("90 123 45 67", mid="m2"), KEY) == 200
    wait_answered(d, c["id"])
    said = json.dumps(llm.calls[-1]["messages"][-1], ensure_ascii=False)
    assert "Dushanba kuni soat 09:00 da menejerimiz narxlar haqida" in said and "Tez orada" not in said
    assert len(tasks) == 1


def test_a_silent_lead_is_closed_as_not_sold_in_its_own_pipeline(monkeypatch):
    lead, patched = {"status_id": 201, "pipeline_id": 11}, []

    def answer(req: httpx.Request) -> httpx.Response:
        if req.method == "PATCH":
            patched.append(json.loads(req.content))
            return httpx.Response(200, json={})
        return httpx.Response(200, json=lead)
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(answer)))
    assert ch.amo_close_lead(AMO, "77") == "closed" and patched == [{"status_id": 143, "pipeline_id": 11}]
    lead.update(status_id=142)                                                   # won already: left as it is
    assert ch.amo_close_lead(AMO, "77") == "already" and len(patched) == 1
    assert ch.amo_close_lead(AMO, "") == "no_lead"


def test_in_working_hours_the_seller_takes_name_phone_and_problem_to_an_operator(tmp_path, monkeypatch):
    tasks, moved = [], []
    monkeypatch.setattr(ch, "amo_task", lambda env, lead, contact, text, responsible=0: tasks.append(text) or "leads")
    monkeypatch.setattr(ch, "amo_move_lead", lambda env, lead, stage: moved.append(stage) or "moved")
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    monkeypatch.setattr(ch, "at_work", lambda env, moment=None: True)
    replies = [{"tool": "seller-desk:hand_over",
                "input": {"need": "quruq teri uchun krem", "phone": "+998 90 123 45 67", "customer_name": "Dilnoza"}},
               "Tez orada operatorimiz siz bilan bog'lanadi."]
    api, engine, llm = company(tmp_path, replies)
    amo = Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, AMO)
    desk_mod.DESK = d
    assert d.amocrm(hook("Quruq terim bor. Dilnoza, 90 123 45 67"), KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, c["id"])
    prompt = json.dumps([llm.calls[0]["system"], llm.calls[0]["messages"]], ensure_ascii=False)
    assert "working hours now" in prompt and "operatorimiz" in prompt
    assert "siz bilan bog'lanadi" not in prompt                                # the operator's line only after the phone
    assert "never before it" in prompt and "never asked again" in prompt       # (the owner, 2026-11-17, 2026-11-18)
    assert "One question in a message" in prompt and "never asked in two messages in a row" in prompt   # the live run
    said = json.dumps(llm.calls[-1]["messages"][-1], ensure_ascii=False)
    assert "operatorimiz" in said and "narxlar" not in said                     # the tool tells the operator's line
    assert len(tasks) == 1 and "gaplashing" in tasks[0] and "narx" not in tasks[0]   # «talk to this customer»
    assert [o["summary"] for o in db(engine.store, SellerOrder, "of_customer", c["id"])][0].startswith("Ish vaqti:")
    assert amo.sent[-1][1] == "Tez orada operatorimiz siz bilan bog'lanadi."
    assert db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)["taken_by"].startswith("amoCRM")


def test_after_hours_the_seller_works_the_lead_as_before(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    api, engine, llm = company(tmp_path, ["Ha, bor. Ismingiz va raqamingiz?"])
    Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, {**AMO, "SELLER_WORK_HOURS": ""})
    desk_mod.DESK = d
    assert d.amocrm(hook("Shampun bormi?"), KEY) == 200
    wait_answered(d, db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)["id"])
    prompt = json.dumps(llm.calls[0], ensure_ascii=False)
    assert "working hours now" not in prompt
    assert "never before it" in prompt and "never asked again" in prompt       # the same in every hour


def test_the_evening_question_then_the_next_evening_closes_a_silent_lead(tmp_path, monkeypatch):
    closed = []
    monkeypatch.setattr(ch, "amo_close_lead", lambda env, lead: closed.append(str(lead)) or "closed")
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    replies = ["Ha, to'rtta to'plam bor. Qaysi biri qiziq?",          # A's line
               "Qaysi to'plam sizni qiziqtirdi?",                      # A's evening question
               "Va alaykum assalom! Nima kerak?",                      # B's line
               "NONE"]                                                 # B: nothing worth asking
    api, engine, llm = company(tmp_path, replies)
    amo = Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, {**AMO, "SELLER_EVENING": "22:00"})
    desk_mod.DESK = d
    assert d.amocrm(hook("Naborlar bormi?"), KEY) == 200
    a = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, a["id"])
    assert db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)["lead"] == "77"   # kept for the evening
    assert d.evening(company_now()) == (0, 1)                                  # A went silent today: asked once
    assert amo.sent[-1] == ("501", "Qaysi to'plam sizni qiziqtirdi?")
    evening = json.dumps(llm.calls[-1]["messages"][-1], ensure_ascii=False)
    assert "Not the customer's words" in evening and "NONE" in evening
    assert d.evening(company_now()) == (0, 0)                                  # once an evening
    yesterday(engine, a["id"])
    assert d.evening(company_now()) == (1, 0) and closed == ["77"]             # silent until the next evening
    row = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    assert row["closed_at"] is not None and row["stage"] == "lost"
    assert d.evening(company_now()) == (0, 0)                                  # closed once
    assert d.amocrm(hook("Salom", mid="b1", contact="502", lead="78"), KEY) == 200
    b = db(engine.store, SellerCustomer, "touch", "amo", "502", NOW)
    wait_answered(d, b["id"])
    sent = len(amo.sent)
    assert d.evening(company_now()) == (0, 0) and len(amo.sent) == sent       # «NONE»: nothing sent, not asked
    assert db(engine.store, SellerCustomer, "touch", "amo", "502", NOW)["nudged_at"] is None


def test_a_customer_who_answered_the_evening_question_or_is_with_staff_is_left_alone(tmp_path, monkeypatch):
    closed = []
    monkeypatch.setattr(ch, "amo_close_lead", lambda env, lead: closed.append(str(lead)) or "closed")
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    api, engine, llm = company(tmp_path, ["Ha, bor. Qaysi biri?", "Qaysi biri qiziq?", "Gold to'plam yaxshi tanlov."])
    Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, {**AMO, "SELLER_EVENING": "22:00"})
    desk_mod.DESK = d
    assert d.amocrm(hook("Naborlar bormi?"), KEY) == 200
    a = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, a["id"])
    assert d.evening(company_now()) == (0, 1)
    assert d.amocrm(hook("Gold qanaqa?", mid="m2"), KEY) == 200               # they answered it
    wait_answered(d, a["id"])
    engine.store.execute("UPDATE seller_customers SET nudged_at = now() - interval '21 hours' WHERE id = %s",
                         (a["id"],))
    d.evening(company_now())
    assert closed == []                                                        # wrote after the question: not closed
    engine.store.execute("UPDATE seller_customers SET nudged_at = NULL WHERE id = %s", (a["id"],))
    zone = clock.company_tz()                                                  # the company's midnight, aware
    today = company_now().replace(hour=0, minute=0, second=0, microsecond=0)
    today, at = (today.replace(tzinfo=zone) if zone else today.astimezone()), datetime.now(timezone.utc)
    assert db(engine.store, SellerCustomer, "to_nudge", today, at) == [a["id"]]
    db(engine.store, SellerCustomer, "pause", a["id"], at + timedelta(days=1), "Malika", at)
    assert db(engine.store, SellerCustomer, "to_nudge", today, at) == []      # with staff: never asked
    db(engine.store, SellerCustomer, "pause", a["id"], None, None, at)
    db(engine.store, SellerCustomer, "set_amo_brand", a["id"], "Kora")         # the brand its chat came through
    assert db(engine.store, SellerCustomer, "to_nudge", today, at, quiet=["Kora"]) == []   # a quiet brand: never


def test_an_amocrm_chats_brand_is_kept_and_found_for_the_old_ones(tmp_path, monkeypatch):
    """The leads page shows one brand at a time (the owner, 2026-11-14): the brand an amoCRM chat came through is kept
    on the customer (amo_brand; `brand` stays "", it is the customer's key), and the customers from before are found
    from their lead's source."""
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    monkeypatch.setattr(ch, "amo_source", lambda env, talk="", lead="": {"77": "555", "78": "556"}.get(str(lead), ""))
    monkeypatch.setattr(ch, "amo_brand", lambda env, source: {"555": "Luma", "556": "Bento Lab"}.get(str(source), ""))
    api, engine, llm = company(tmp_path, ["Ha, bor."])
    Amo(monkeypatch)
    ai_on(engine)
    env = {**AMO, "META_BRANDS": json.dumps({"l": {"name": "Luma"}, "b": {"name": "Bento Lab"}})}
    d = Desk(engine, api, env)
    desk_mod.DESK = d
    assert d.amocrm(hook("Shampun bormi?"), KEY) == 200
    a = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, a["id"])
    row = db(engine.store, SellerCustomer, "row", a["id"])
    assert row["amo_brand"] == "Luma" and row["brand"] == ""                   # kept, and still one customer
    assert db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)["id"] == a["id"]
    old = db(engine.store, SellerCustomer, "touch", "amo", "502", NOW)             # from before seller 0006
    db(engine.store, SellerCustomer, "set_lead", old["id"], "78")
    nolead = db(engine.store, SellerCustomer, "touch", "amo", "503", NOW)          # no lead known: left
    assert d.fill_amo_brands(pause=0) == 1
    assert db(engine.store, SellerCustomer, "row", old["id"])["amo_brand"] == "Bento Lab"
    assert db(engine.store, SellerCustomer, "row", nolead["id"])["amo_brand"] == ""
    d._amo_brand.clear()                                                             # a restart forgets the memory
    assert d.brand_of(db(engine.store, SellerCustomer, "row", old["id"])) == "Bento Lab"   # the kept one is still known
    assert d.fill_amo_brands(pause=0) == 0                                           # nothing left to find


def test_a_story_that_tags_the_brand_is_kept_and_never_answered(tmp_path, monkeypatch):
    """The owner, 2026-11-14: «mention qilsa mention yozish shart emas» (21 «Bizni belgilaganingiz uchun rahmat!» that
    week). Only what else they wrote is answered."""
    assert desk_mod.MENTION.fullmatch("Mentioned you in their story")
    assert desk_mod.MENTION.fullmatch("[hikoyada belgiladi: https://www.instagram.com/stories/x/1]")   # Instagram's
    assert desk_mod.MENTION.fullmatch("Упомянула вас в своей истории")
    assert not desk_mod.MENTION.fullmatch("Mentioned you in their story. Narxi qancha?")
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    api, engine, llm = company(tmp_path, ["Ha, Gold to'plam bor."])
    amo = Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, AMO)
    desk_mod.DESK = d
    assert d.amocrm(hook("Mentioned you in their story"), KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, c["id"])
    assert llm.calls == [] and amo.sent == []                                    # not even asked
    page = db(engine.store, SellerMessage, "page", c["id"], 10)["rows"]
    assert [(m["direction"], m["text"]) for m in page] == [("in", "Mentioned you in their story")]   # kept for staff
    assert d.amocrm(hook("Gold to'plam bormi?", mid="m2"), KEY) == 200
    wait_answered(d, c["id"])
    assert amo.sent == [("501", "Ha, Gold to'plam bor.")]                        # what else they wrote: answered


def test_a_partner_told_once_gets_nothing_more(tmp_path, monkeypatch):
    """A UGC creator got a partner platform's link three times while she said she was registered
    and waiting. The seller now answers NONE to that, and NONE is never sent (nor the fallback)."""
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    api, engine, llm = company(tmp_path, ["Tushunarli, javobni Ilham jamoasi o'sha botda beradi.", "NONE"])
    amo = Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, AMO)
    desk_mod.DESK = d
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    assert d.amocrm(hook("Ro'yxatdan o'tganman, javob kelmadi", mid="m1"), KEY) == 200
    wait_answered(d, c["id"])
    assert d.amocrm(hook("To'g'ri javob berishsa davom ettiramiz", mid="m2"), KEY) == 200
    wait_answered(d, c["id"])
    assert amo.sent == [("501", "Tushunarli, javobni Ilham jamoasi o'sha botda beradi.")]   # NONE: nothing, no fallback
    rules = json.dumps(llm.calls[0]["messages"], ensure_ascii=False)
    assert "answer exactly NONE" in rules and "save a lead" in rules


def test_a_lead_saved_before_the_seller_knew_it_was_a_partner_is_cancelled(tmp_path, monkeypatch):
    """A UGC creator's phone was saved as a lead for powder before she said she had made an ad for us. In an amoCRM
    chat a phone now goes to an operator at once (2026-11-17: the partnership is then theirs); elsewhere the seller
    goes on and cancels the lead once it knows."""
    from test_seller_desk import Sent, tg_message
    replies = [{"tool": "seller-desk:save_lead", "input": {"phone": "+998 50 111 22 33", "customer_name": "Feruza"}},
               "Rahmat, Feruza! Qaysi mahsulot kerak?",
               {"tool": "seller-desk:not_a_customer", "input": {"reason": "UGC kreator"}},
               "Hamkorlik taklifingiz uchun rahmat!"]
    api, engine, llm = company(tmp_path, replies)
    Sent(monkeypatch)
    d = Desk(engine, api, {**AMO, "SELLER_REPLY_DELAY": "60"})
    desk_mod.DESK = d
    for i, text in enumerate(("Feruza +998501112233", "Stories Reels reklama qilib berdim"), 1):
        d.telegram(tg_message(text, mid=i))
        c = db(engine.store, SellerCustomer, "touch", "tg", "42", NOW)
        wait_answered(d, c["id"])
    leads = db(engine.store, SellerOrder, "of_customer", c["id"])
    assert [(o["kind"], o["status"], o["handled_by"]) for o in leads] == [("lead", "cancelled", "Sotuvchi (AI): UGC kreator")]


def yesterday(engine, cid):
    """The evening question was asked the evening before, and the customer's lines came before it."""
    engine.store.execute("UPDATE seller_customers SET nudged_at = now() - interval '21 hours' WHERE id = %s", (cid,))
    engine.store.execute("UPDATE seller_messages SET created_at = created_at - interval '22 hours' "
                         "WHERE customer_id = %s", (cid,))
