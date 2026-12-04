"""The seller in amoCRM's chats (docs/seller-desk.md → amoCRM): amoCRM's account webhook brings incoming chat messages
to the seller's front; it is read only when its address carries the company's key and the account is this one; every
line is kept once; the seller stays silent there until staff switch it on; then the answer is written into the lead's
answer field and the lead's Salesbot is run, which sends it to the chat; staff answer in amoCRM, never from the page."""

from __future__ import annotations

import json
from urllib.parse import unquote
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from django.test import RequestFactory

from agentco.apps.seller import channels as ch
from agentco.apps.seller import desk as desk_mod
from agentco.apps.seller import webhook
from agentco.apps.seller.desk import Desk, current_customer
from agentco.apps.seller.models import SellerChannel, SellerCustomer, SellerMessage, SellerOrder
from test_auth import site  # noqa: F401 (a fixture)
from test_business_page import signed_in
from test_seller_desk import ENV, NOW, company, db, wait_answered

KEY = "k" * 40
AMO = {**ENV, "AMOCRM_URL": "tiniqshop.amocrm.ru", "AMOCRM_TOKEN": "long-lived-token", "AMOCRM_HOOK_KEY": KEY,
       "AMOCRM_ANSWER_FIELD": "900100", "AMOCRM_ANSWER_BOT": "5005", "AMOCRM_BOT_GAP": "0"}


def hook(text="Shampun bormi?", mid="m1", contact="501", lead="77", sub="tiniqshop", origin="telegram"):
    """An account webhook as amoCRM posts it (a form)."""
    return {"account[subdomain]": sub, "account[id]": "3011",
            "message[add][0][id]": mid, "message[add][0][text]": text, "message[add][0][chat_id]": "c-1",
            "message[add][0][talk_id]": "9", "message[add][0][contact_id]": contact,
            "message[add][0][element_id]": lead, "message[add][0][element_type]": "2",
            "message[add][0][origin]": origin, "message[add][0][author][name]": "Dilnoza"}


class Amo:
    """amoCRM's API, faked: which answer went to which lead."""

    def __init__(self, monkeypatch, fail=None, delivered=True):
        self.sent, self.fail = [], fail
        monkeypatch.setattr(ch, "amo_send", self.send)
        monkeypatch.setattr(ch, "amo_sent_since", lambda env, contact, since, lead="": delivered)   # amoCRM shows it sent

    def send(self, env, lead, text):
        if self.fail:
            raise ch.SendError(self.fail)
        self.sent.append((str(lead), text))


def ai_on(engine):
    """Staff switch the seller on in amoCRM's chats (it starts silent there)."""
    db(engine.store, SellerChannel, "set_ai", "amo", True, "Malika", NOW)


@pytest.fixture(autouse=True)
def no_desk():
    desk_mod.DESK = None
    yield
    desk_mod.DESK = None


# ---------------------------------------------------------------------------------------------- the desk
def test_a_webhook_with_the_key_is_answered_through_the_leads_field_and_bot(tmp_path, monkeypatch):
    seen = {}
    api, engine, llm = company(tmp_path, ["Ha, bor! Keratin shampun 120 000 so'm."])
    amo = Amo(monkeypatch)
    original = api.ask

    def ask(*args, **kwargs):
        seen.update(customer=current_customer(), kwargs=kwargs)
        return original(*args, **kwargs)
    monkeypatch.setattr(api, "ask", ask)
    ai_on(engine)
    d = Desk(engine, api, AMO)
    assert d.amocrm(hook(), "") == 403 and d.amocrm(hook(), "wrong") == 403
    assert d.amocrm(hook(sub="othershop"), KEY) == 403
    assert Desk(engine, api, {**AMO, "AMOCRM_HOOK_KEY": ""}).amocrm(hook(), "") == 403
    assert Desk(engine, api, {**AMO, "AMOCRM_HOOK_KEY": "short"}).amocrm(hook(), "short") == 403
    assert db(engine.store, SellerCustomer, "conversations") == []            # nothing refused was kept
    assert d.amocrm(hook(), KEY) == 200
    assert d.amocrm(hook(), KEY) == 200                                       # delivered twice: kept once
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    assert (c["name"], c["source"], c["brand"]) == ("Dilnoza", "amo:telegram", "")
    wait_answered(d, c["id"])
    assert amo.sent == [("501", "Ha, bor! Keratin shampun 120 000 so'm.")]   # the contact, never the lead
    assert seen["kwargs"]["agent"] == "marketing.seller" and seen["kwargs"]["anonymous"] is True
    assert "amoCRM (telegram)" in seen["kwargs"]["where"]
    assert seen["customer"]["channel"] == "amo" and seen["customer"]["ref"] == "501"
    lines = db(engine.store, SellerMessage, "page", c["id"], 10)["rows"]
    assert [(r["direction"], r["author"], r["text"]) for r in lines] == [
        ("in", "customer", "Shampun bormi?"), ("out", "bot", "Ha, bor! Keratin shampun 120 000 so'm.")]


def test_the_seller_is_silent_in_amocrm_until_staff_switch_it_on(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, ["Ha, bor!"])
    amo = Amo(monkeypatch)
    d = Desk(engine, api, AMO)
    assert d.ai_off("amo") and not d.ai_off("tg")                              # nothing switched yet
    assert d.amocrm(hook("Shampun bormi?"), KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, c["id"])
    assert not llm.calls and not amo.sent
    assert db(engine.store, SellerCustomer, "row", c["id"])["missed"] == ["Customer: Shampun bormi?"]
    ai_on(engine)
    assert d.amocrm(hook("Narxi?", mid="m2"), KEY) == 200
    wait_answered(d, c["id"])
    assert amo.sent == [("501", "Ha, bor!")]
    db(engine.store, SellerChannel, "set_ai", "amo", False, "Malika", NOW)    # and off again
    assert d.ai_off("amo")


def test_staff_silence_new_conversation_and_a_failed_answer(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, ["Javob"])
    amo = Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, AMO)
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW, name="Dilnoza")
    db(engine.store, SellerCustomer, "pause", c["id"], NOW + timedelta(days=1), "Malika", NOW)   # staff took them
    assert d.amocrm(hook("Narxi qancha?"), KEY) == 200
    wait_answered(d, c["id"])
    assert not llm.calls and not amo.sent
    db(engine.store, SellerCustomer, "pause", c["id"], None, None, NOW)       # given back
    assert d.wake_waiting() == 0                                               # answered with their next line
    assert d.amocrm(hook("/new", mid="m2"), KEY) == 200
    assert amo.sent and amo.sent[-1][0] == "501" and not llm.calls              # the new-conversation note
    amo.fail = "amo_refused"
    assert d.amocrm(hook("Rahmat", mid="m3"), KEY) == 200
    wait_answered(d, c["id"])
    last = db(engine.store, SellerMessage, "page", c["id"], 10)["rows"][-1]
    assert (last["direction"], last["text"], last["error"]) == ("out", "Javob", "amo_refused")


def test_left_waiting_skips_channels_the_seller_cannot_write_to_first(tmp_path):
    _, engine, _ = company(tmp_path, ["OK"])
    store = engine.store
    for channel, ref in (("tg", "42"), ("amo", "501")):
        c = db(store, SellerCustomer, "touch", channel, ref, NOW)
        db(store, SellerMessage, "log", c["id"], "in", "customer", "Salom", NOW, mid=f"{channel}:{ref}:1")
        db(store, SellerCustomer, "add_missed", c["id"], "Customer: Salom")
    both = db(store, SellerCustomer, "left_waiting", NOW)
    only_tg = db(store, SellerCustomer, "left_waiting", NOW, skip=("amo",))
    assert len(both) == 2 and only_tg == [db(store, SellerCustomer, "touch", "tg", "42", NOW)["id"]]


# ---------------------------------------------------------------------------------------------- the channel
def test_the_webhook_form_is_read_and_the_answer_goes_only_to_the_account(monkeypatch):
    sub, msgs = ch.amo_messages(hook())
    assert sub == "tiniqshop" and msgs == [{"id": "m1", "text": "Shampun bormi?", "chat_id": "c-1", "talk_id": "9",
                                           "contact_id": "501", "lead_id": "77", "origin": "telegram",
                                           "name": "Dilnoza", "kind": "", "link": ""}]
    voice = {**hook(""), "message[add][0][message_type]": "voice", "message[add][0][attachment][type]": "voice",
             "message[add][0][attachment][link]": "https://amojo.amocrm.ru/attachments/a1/b2/voice.ogg",
             "message[add][0][attachment][file_name]": "voice.ogg"}
    assert {k: ch.amo_messages(voice)[1][0][k] for k in ("kind", "link")} == \
        {"kind": "voice", "link": "https://amojo.amocrm.ru/attachments/a1/b2/voice.ogg"}
    elsewhere = {**voice, "message[add][0][attachment][link]": "https://evil.example/voice.ogg"}
    assert ch.amo_messages(elsewhere)[1][0]["link"] == ""                       # only amoCRM's own hosts
    assert ch.amo_messages({**hook(), "message[add][0][element_type]": "1"})[1][0]["lead_id"] == ""
    assert ch.amo_host({"AMOCRM_URL": "tiniqshop"}) == "tiniqshop.amocrm.ru"
    assert ch.amo_host({"AMOCRM_URL": "https://evil.example"}) == ""
    assert ch.amo_missing({}) == ["AMOCRM_URL", "AMOCRM_TOKEN", "AMOCRM_HOOK_KEY", "AMOCRM_ANSWER_FIELD",
                                  "AMOCRM_ANSWER_BOT"] and ch.amo_missing(AMO) == []
    assert ch.amocrm_health({})["state"] == "off" and ch.amocrm_health(AMO)["state"] == "ok"
    sent = []

    def answer(req: httpx.Request) -> httpx.Response:
        sent.append(req)
        if req.url.path == "/api/v4/contacts/404":
            return httpx.Response(401, json={"title": "Unauthorized long-lived-token"})
        return httpx.Response(200 if req.method == "PATCH" else 202, json={})
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(answer)))
    ch.amo_send(AMO, "501", "Salom!")
    patch, run = sent
    assert str(patch.url) == "https://tiniqshop.amocrm.ru/api/v4/contacts/501" and patch.method == "PATCH"
    assert patch.headers["Authorization"] == "Bearer long-lived-token"
    assert json.loads(patch.content) == {"custom_fields_values": [{"field_id": 900100, "values": [{"value": "Salom!"}]}]}
    assert str(run.url) == "https://tiniqshop.amocrm.ru/api/v4/bots/run"
    assert json.loads(run.content) == [{"bot_id": 5005, "entity_id": 501, "entity_type": "contacts"}]
    with pytest.raises(ch.SendError) as refused:
        ch.amo_send(AMO, "404", "x")
    assert refused.value.code == "amo_refused" and "long-lived-token" not in refused.value.detail
    for env, lead, code in ((AMO, "", "amo_no_contact"), ({**AMO, "AMOCRM_ANSWER_BOT": ""}, "501", "amo_no_bot"),
                            ({**AMO, "AMOCRM_URL": "https://evil.example"}, "501", "amo_no_token")):
        with pytest.raises(ch.SendError) as err:
            ch.amo_send(env, lead, "x")
        assert err.value.code == code
    assert len(sent) == 3


def test_the_webhook_view_is_only_on_the_sellers_front(monkeypatch):
    rf = RequestFactory()
    got = []
    monkeypatch.setattr(desk_mod, "DESK", SimpleNamespace(amocrm=lambda form, key: got.append((dict(form.items()), key)) or 200))
    req = rf.post(f"/webhook/amocrm?key={KEY}", data=hook())
    assert webhook.amocrm(req).status_code == 404                              # not through an API front
    req.agentco_front = SimpleNamespace(fid="shop")
    assert webhook.amocrm(req).status_code == 404                              # another front
    req.agentco_front = SimpleNamespace(fid="seller")
    assert webhook.amocrm(req).status_code == 200
    assert got[-1][1] == KEY and got[-1][0]["message[add][0][text]"] == "Shampun bormi?"
    get = rf.get("/webhook/amocrm")
    get.agentco_front = SimpleNamespace(fid="seller")
    assert webhook.amocrm(get).status_code == 405


# ---------------------------------------------------------------------------------------------- the pages
def test_amocrm_customers_show_on_the_page_and_staff_answer_them_in_amocrm(site, tmp_path, monkeypatch):  # noqa: F811
    server, engine, _ = site
    folder = tmp_path / "client-demo"
    (folder / ".env").write_text("".join(f"{k}={v}\n" for k, v in AMO.items() if k.startswith("AMOCRM_")),
                                 encoding="utf-8")
    monkeypatch.setattr(ch, "telegram_health", lambda env: {"state": "off", "code": "tg_no_token"})
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW, name="Dilnoza")
    db(engine.store, SellerMessage, "log", c["id"], "in", "customer", "Salom", NOW, mid="amo:m1")
    owner = signed_in(server, engine, "boss", "owner")
    st, page, _ = owner.call("GET", "/api/seller/conversations")
    assert st == 200 and page["items"][0]["channel"] == "amo" and page["ai"]["amo"]["off"] is True
    assert page["ai"]["tg"]["off"] is False                                   # only amoCRM starts silent
    assert page["accounts"][-1] == {"key": "amo", "channel": "amo", "brand": "", "username": ""}
    st, done, _ = owner.call("POST", f"/api/seller/conversations/{c['id']}/send", {"text": "Salom"})
    assert st == 200 and done == {"ok": False, "code": "amo_in_crm", "detail": ""}
    assert db(engine.store, SellerCustomer, "row", c["id"])["paused_until"] is None
    st, ov, _ = owner.call("GET", "/api/seller/overview")
    assert st == 200 and ov["health"]["amocrm"] == {"state": "ok", "code": "amo_ready"}
    st, status, _ = owner.call("GET", "/api/seller/status")
    assert st == 200 and status["setup"]["amocrm"]["on"] and status["setup"]["amocrm"]["missing"] == []
    assert "amo" in status["today"]
    everything = json.dumps([page, ov, status])
    assert KEY not in everything and "long-lived-token" not in everything


# ---------------------------------------------------------------------------------------------- the seller's own bot in amoCRM
def test_the_sellers_bot_connected_as_amocrms_telegram_source_is_left_to_amocrm(monkeypatch):
    """The seller's bot given to amoCRM (Leads → Add source → Telegram): amoCRM puts its webhook on it, so the desk stops
    polling (taking it back would cut amoCRM off) and the pages say the bot's customers come through amoCRM."""
    hook_url = {"url": ""}

    def tg_call(token, method, http_timeout=30, **params):
        return {"username": "shop_seller_bot"} if method == "getMe" else hook_url
    monkeypatch.setattr(ch, "tg_call", tg_call)
    ch._cache.clear()
    assert ch.telegram_health(AMO)["code"] == "tg_ok"
    ch._cache.clear()
    hook_url["url"] = "https://prx.amocrm.com/telegram/hook/abc"
    assert ch.telegram_health(AMO) == {"state": "ok", "code": "tg_in_amocrm", "bot": "shop_seller_bot"}
    ch._cache.clear()
    hook_url["url"] = "https://other.example/hook"
    assert ch.telegram_health(AMO)["code"] == "tg_webhook_set"
    ch._cache.clear()
    assert ch.hook_owner("https://prx.amocrm.ru/x") == ch.hook_owner("https://a.kommo.com/x") == "amocrm"
    assert ch.hook_owner("https://amocrm.com.evil.example/x") == "amocrm.com.evil.example"
    assert ch.webhook_active(ch.SendError("tg_refused", "Conflict: can't use getUpdates method while webhook is active"))
    assert ch.webhook_active(ch.SendError("tg_refused", "Conflict: terminated by setWebhook request"))
    assert not ch.webhook_active(ch.SendError("tg_refused", "Conflict: terminated by other getUpdates request"))
    assert not ch.webhook_active(ch.SendError("tg_unreachable", "ConnectError"))


# ---------------------------------------------------------------------------------------------- where they came from
def lead_with(fields):
    return {"id": 77, "custom_fields_values": [{"field_name": n, "values": [{"value": v}]} for n, v in fields.items()]}


def test_the_ad_a_customer_came_from_is_read_from_their_lead_once(tmp_path, monkeypatch):
    """amoCRM's own Meta integration writes the ad on the lead («Meta Ads источник» = ADS, «Meta Ads ID объявления»):
    the customer's source becomes that ad, so the pages count them with the ads' customers; read once, off the webhook."""
    asked = []

    def answer(req: httpx.Request) -> httpx.Response:
        asked.append(req.url.path)
        assert req.headers["Authorization"] == "Bearer long-lived-token" and req.method == "GET"
        return httpx.Response(200, json=lead_with({"Meta Ads источник": "ADS", "Meta Ads ID объявления": "120200000000010235",
                                                   "Meta Ads ID кампании": "120200000000030235",
                                                   "Meta Ads ID группы объявлений": "120200000000040235"}))
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(answer)))
    assert ch.amo_lead_ad(AMO, "77") == "ad:120200000000010235" and asked == ["/api/v4/leads/77"]
    assert ch.amo_lead_ad({**AMO, "AMOCRM_TOKEN": ""}, "77") == "" and ch.amo_lead_ad(AMO, "x") == ""

    api, engine, llm = company(tmp_path, ["unused"])
    Amo(monkeypatch)
    d = Desk(engine, api, AMO)                                                  # the AI is off: lines kept, never answered
    assert d.amocrm(hook("Нархларини билсак боладими", origin="instagram_business"), KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    assert c["source"] == "amo:instagram_business"
    wait_answered(d, c["id"])
    assert db(engine.store, SellerCustomer, "row", c["id"])["source"] == "ad:120200000000010235"
    assert d.amocrm(hook("Yana", mid="m2"), KEY) == 200
    wait_answered(d, c["id"])
    assert len(asked) == 2                                                     # one look per customer
    db(engine.store, SellerCustomer, "set_ad_source", c["id"], "ad:999")       # an ad is never replaced by another
    assert db(engine.store, SellerCustomer, "row", c["id"])["source"] == "ad:120200000000010235"


def test_a_lead_that_did_not_come_from_an_ad_keeps_the_channels_source(monkeypatch):
    for fields in ({"Meta Ads источник": "ORGANIC", "Meta Ads ID объявления": "1"}, {"Бюджет": "100"},
                   {"Meta Ads source": "ADS", "Meta Ads ad ID": "120"}):
        monkeypatch.setattr(ch, "_client", lambda timeout=30, f=fields: httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=lead_with(f)))))
        assert ch.amo_lead_ad(AMO, "77") == ("ad:120" if "Meta Ads source" in fields else "")
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(401, json={"title": "Unauthorized"}))))
    assert ch.amo_lead_ad(AMO, "77") == ""                                     # unreadable: nothing, never an error


# ---------------------------------------------------------------------------------------------- the lead's stage
STAGED = {**AMO, "AMOCRM_STAGE_ACCEPTED": "201", "AMOCRM_STAGE_INFORMED": "202", "AMOCRM_STAGE_NEED": "203",
          "AMOCRM_STAGE_THINKING": "205"}
PIPELINE = {"_embedded": {"statuses": [{"id": 200, "sort": 10}, {"id": 201, "sort": 20}, {"id": 202, "sort": 30},
                                       {"id": 203, "sort": 40}, {"id": 204, "sort": 50}, {"id": 205, "sort": 60},
                                       {"id": 142, "sort": 10000}, {"id": 143, "sort": 11000}]}}


def test_a_lead_moves_only_forward_to_the_stages_the_company_set(monkeypatch):
    """The owner's stages (2026-11-07): a lead goes forward only, in its own pipeline, never out of won or lost, never to
    a stage the company gave no id (prices, payment, delivery are staff's)."""
    lead = {"status_id": 200, "pipeline_id": 11}
    calls = []

    def answer(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path, json.loads(req.content) if req.content else None))
        assert req.headers["Authorization"] == "Bearer long-lived-token"
        if req.url.path == "/api/v4/leads/77" and req.method == "GET":
            return httpx.Response(200, json=lead)
        if req.url.path == "/api/v4/leads/pipelines/11":
            return httpx.Response(200, json=PIPELINE)
        if req.url.path == "/api/v4/leads/pipelines/12":
            return httpx.Response(200, json={"_embedded": {"statuses": [{"id": 900, "sort": 10}]}})
        if req.url.path == "/api/v4/leads/77" and req.method == "PATCH":
            return httpx.Response(200, json={})
        return httpx.Response(404, json={})
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(answer)))
    ch._amo_pipelines.clear()
    assert ch.amo_stage_ids(STAGED) == {"accepted": 201, "informed": 202, "need": 203, "thinking": 205}
    assert ch.amo_move_lead(AMO, "77", "accepted") == "off" and not calls          # no stage ids: nothing asked
    assert ch.amo_move_lead(STAGED, "77", "offer") == "off"                       # prices: not the seller's
    assert ch.amo_move_lead(STAGED, "", "accepted") == "no_lead"
    assert ch.amo_move_lead(STAGED, "77", "accepted") == "moved"                  # out of Unsorted: accepted
    assert calls[-1] == ("PATCH", "/api/v4/leads/77", {"status_id": 201, "pipeline_id": 11})
    lead["status_id"] = 202                                                       # staff or the seller moved it on
    assert ch.amo_move_lead(STAGED, "77", "accepted") == "already"               # never back
    assert ch.amo_move_lead(STAGED, "77", "informed") == "already"
    assert ch.amo_move_lead(STAGED, "77", "thinking") == "moved"                  # forward, past a stage it skips
    lead["status_id"] = 204                                                       # prices given by staff
    assert ch.amo_move_lead(STAGED, "77", "need") == "already"
    for closed in (142, 143):
        lead["status_id"] = closed
        assert ch.amo_move_lead(STAGED, "77", "thinking") == "closed"
    lead.update(status_id=900, pipeline_id=12)                                    # another pipeline
    assert ch.amo_move_lead(STAGED, "77", "accepted") == "other_pipeline"
    assert sum(1 for c in calls if c[0] == "PATCH") == 2
    assert sum(1 for c in calls if c[1] == "/api/v4/leads/pipelines/11") == 1       # the pipeline read once
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(401, json={"title": "Unauthorized"}))))
    with pytest.raises(ch.SendError) as refused:
        ch.amo_move_lead(STAGED, "77", "accepted")
    assert refused.value.code == "amo_refused"


def test_a_phone_left_in_the_chat_and_the_sellers_own_calls_move_the_lead(tmp_path, monkeypatch):
    moves = []
    monkeypatch.setattr(ch, "amo_move_lead", lambda env, lead, stage: moves.append((str(lead), stage)) or "moved")
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    cards = []
    monkeypatch.setattr(ch, "amo_contact_fill", lambda env, contact, phone="", name="":
                        cards.append((str(contact), phone, name)) or "filled")
    replies = ["Keratin shampun quruq sochni tiklaydi.",
               {"tool": "seller-desk:crm_stage", "input": {"stage": "informed"}},
               "Ha, bor.",
               {"tool": "seller-desk:save_lead", "input": {"phone": "+998 90 123 45 67", "interest": "shampun"}},
               "Rahmat! Menejer qo'ng'iroq qiladi."]
    api, engine, llm = company(tmp_path, replies)
    Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, STAGED)
    desk_mod.DESK = d
    assert d.amocrm(hook("Shampun bormi?"), KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, c["id"])
    assert moves == []                                                           # an answer alone moves nothing
    assert d.amocrm(hook("Qanday ishlatiladi?", mid="m2"), KEY) == 200
    wait_answered(d, c["id"])
    assert moves == [("77", "informed")]                                         # the seller's call
    assert d.amocrm(hook("Olaman, 90 123 45 67", mid="m3"), KEY) == 200
    wait_answered(d, c["id"])
    assert moves == [("77", "informed"), ("77", "accepted"), ("77", "accepted")]   # the lead saved, and the phone seen
    leads = db(engine.store, SellerOrder, "of_customer", c["id"])
    assert sorted((o["kind"], o["name"], o["phone"]) for o in leads) == [("handoff", "", "+998 90 123 45 67"),
                                                                       ("lead", "", "+998 90 123 45 67")]   # handed over
    assert cards == [("501", "+998 90 123 45 67", "")]                           # the phone on their contact card
    rules = json.dumps([llm.calls[0]["system"], llm.calls[0]["messages"]], ensure_ascii=False)
    assert "seller-desk:crm_stage" in rules                                      # told only in an amoCRM chat
    assert desk_mod.crm_stage({"id": c["id"], "channel": "tg"}, "informed") == {"moved": False, "why": "not_amo"}
    desk_mod.DESK = None
    assert desk_mod.crm_stage({"id": c["id"], "channel": "amo"}, "informed") == {"moved": False, "why": "not_amo"}



def test_a_chat_opened_from_an_ad_starts_with_the_ads_post_and_the_seller_reads_it(tmp_path, monkeypatch):
    """A customer shared a reel, then wrote «Assalomalekum», and was answered «Siz yuborgan post
    yoki video bizga ochilmadi»): amoCRM shows a shared post only as «…API restrictions», but a chat opened from an ad
    starts with that ad's own post, and the lead says which ad (« qaysi reklamadan kelganini bilamizku ana o'shandan
    ham ko'rib ketsak»). That line becomes the ad's post with its caption; a share later in the chat, or in a chat not
    from an ad, stays as amoCRM wrote it; a demo answer is never taken for the ad."""
    import time as clock_time
    from agentco.apps.marketing.models import MarketingPost
    restricted = "The message could not be displayed due to API restrictions"
    made = {"77": clock_time.time(), "78": clock_time.time()}
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "ad:120200000000000127" if lead == "77" else "")
    monkeypatch.setattr(ch, "amo_lead_created", lambda env, lead: made.get(lead, 0.0))
    api, engine, llm = company(tmp_path, ["Bu Bento Lab Tonal kremi: yengil qoplaydi. Teringiz qanday?",
                                          "Qaysi mahsulot qiziqtirdi?", "Qaysi mahsulot qiziqtirdi?"])
    asked = []

    def ad_links(ad_ids, brand=""):
        asked.append(list(ad_ids))
        return {"ads": {"120200000000000127": {"link": "https://www.instagram.com/reel/ADREEL01/", "name": "Video 3",
                                               "campaign": "BENTO DM REELS || 16.11.2026", "text": "", "media": ""}},
                "as_of": "x"}
    monkeypatch.setitem(engine.connector_tools, "ads", {**engine.connector_tools.get("ads", {}), "ad_links": ad_links})
    db(engine.store, MarketingPost, "put", [{
        "brand": "Bento Lab", "media_id": "179001", "posted_at": NOW - timedelta(days=3), "kind": "reel",
        "caption": "Bento Lab Tonal krem — yengil qoplama, 12 soat turadi.", "link": "https://www.instagram.com/reel/ADREEL01/",
        "read_at": NOW}])
    amo = Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, {**AMO, "SELLER_REPLY_DELAY": "60"})                  # both lines in one answer
    assert d.amocrm(hook(restricted, mid="m1", origin="instagram_business"), KEY) == 200
    assert d.amocrm(hook("Assalomalekum", mid="m2", origin="instagram_business"), KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, c["id"])
    lines = db(engine.store, SellerMessage, "page", c["id"], 10)["rows"]
    assert lines[0]["text"] == ("[reklamadagi post ulashildi: matni: «Bento Lab Tonal krem — yengil qoplama, 12 soat "
                                "turadi.»; https://www.instagram.com/reel/ADREEL01/; reklama #120200000000000127: "
                                "Video 3 · BENTO DM REELS || 16.11.2026]")
    seen = json.dumps(llm.calls[0]["messages"], ensure_ascii=False)
    assert "Bento Lab Tonal krem — yengil qoplama" in seen and restricted not in seen
    assert "is the ad they opened the chat" in json.dumps(llm.calls[0], ensure_ascii=False)     # the rule says what it is
    assert asked == [["120200000000000127"]] and amo.sent[0][1].startswith("Bu Bento Lab Tonal kremi")
    made["77"] = clock_time.time() - 600                                        # later in the same chat: another share
    assert d.amocrm(hook(restricted, mid="m3", origin="instagram_business"), KEY) == 200
    wait_answered(d, c["id"])
    assert db(engine.store, SellerMessage, "page", c["id"], 10)["rows"][-2]["text"] == restricted
    assert d.amocrm(hook(restricted, mid="m4", contact="502", lead="78", origin="instagram_business"), KEY) == 200
    other = db(engine.store, SellerCustomer, "touch", "amo", "502", NOW)
    wait_answered(d, other["id"])                                               # a chat not from an ad
    assert db(engine.store, SellerMessage, "page", other["id"], 10)["rows"][0]["text"] == restricted
    assert len(asked) == 1
    monkeypatch.setitem(engine.connector_tools, "ads", {"ad_links": lambda ad_ids, brand="": {"ads": {   # an ad-only post
        "120200000000000128": {"link": "https://www.instagram.com/p/DfzRoBkgq3m/", "name": "BENTO DM REELS — ad",
                               "campaign": "BENTO DM REELS", "text": "Teringizga ko'proq e'tibor bering",
                               "media": "17950000000007868"}}}})
    assert d.ad_post_note(c["id"], "120200000000000128") == (
        "[reklamadagi post ulashildi: matni: «Teringizga ko'proq e'tibor bering»; https://www.instagram.com/p/"
        "DfzRoBkgq3m/; media id: 17950000000007868; reklama #120200000000000128: BENTO DM REELS — ad · BENTO DM REELS]")
    d._lead_ad.clear()
    monkeypatch.setitem(engine.connector_tools, "ads", {"ad_links": lambda ad_ids, brand="": {"demo": True, "ads": {
        "120200000000000127": {"link": "https://www.instagram.com/p/DEMO1/", "name": "Video 1", "campaign": "Demo"}}}})
    assert d.ad_post_note(c["id"], "120200000000000127") == "[reklamadagi post ulashildi: reklama #120200000000000127]"


def test_a_voice_message_in_an_amocrm_chat_is_heard_and_answered_in_writing(tmp_path, monkeypatch):
    """The owner's wish (2026-11-07): a customer's voice message gets an answer, written, never spoken. The recording is
    fetched from amoCRM, heard by the company's speech system, and the seller reads its words."""
    fetched = []

    def download(env, link, path, limit=0):
        fetched.append(link)
        with open(path, "wb") as f:
            f.write(b"OggS")
    monkeypatch.setattr(ch, "amo_download", download)
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    api, engine, llm = company(tmp_path, ["Ha, quruq soch uchun shampun bor.", "Rasmni ko'rdim."])
    amo = Amo(monkeypatch)
    heard = []
    monkeypatch.setattr(api, "voice_ready", lambda *a, **k: None)
    monkeypatch.setattr(api, "hear", lambda fid, path, agent, seconds=None: heard.append(path) or "Quruq sochga shampun bormi")
    monkeypatch.setattr(api, "speak", lambda *a, **k: pytest.fail("the seller never speaks"), raising=False)
    ai_on(engine)
    d = Desk(engine, api, AMO)
    form = {**hook(""), "message[add][0][attachment][type]": "voice",
            "message[add][0][attachment][link]": "https://amojo.amocrm.ru/attachments/a1/b2/voice.ogg"}
    assert d.amocrm(form, KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, c["id"])
    assert fetched == ["https://amojo.amocrm.ru/attachments/a1/b2/voice.ogg"] and len(heard) == 1
    lines = db(engine.store, SellerMessage, "page", c["id"], 10)["rows"]
    assert lines[0]["text"] == "[ovozli xabar: «Quruq sochga shampun bormi»]"
    assert "Quruq sochga shampun bormi" in json.dumps(llm.calls[0]["messages"], ensure_ascii=False)
    assert amo.sent == [("501", "Ha, quruq soch uchun shampun bor.")]            # written
    picture = {**hook("", mid="m2"), "message[add][0][attachment][type]": "picture",
               "message[add][0][attachment][link]": "https://amojo.amocrm.ru/attachments/a1/b2/p.jpg"}
    assert d.amocrm(picture, KEY) == 200
    wait_answered(d, c["id"])
    assert db(engine.store, SellerMessage, "page", c["id"], 10)["rows"][2]["text"] == "[rasm]"
    assert len(fetched) == 1                                                    # a picture is not fetched by itself


def test_the_seller_looks_at_a_picture_the_customer_sent(tmp_path, monkeypatch):
    """The owner, 2026-11-13: «rasm tashasa o'qimayapti» — a Bento Lab screenshot got "I could not see which product"."""
    import base64
    jpeg = b"\xff\xd8\xff\xe1" + b"bento-jar" * 50
    fetched = []

    def download(env, link, path, limit=None):
        fetched.append(link)
        with open(path, "wb") as f:
            f.write(jpeg)
    monkeypatch.setattr(ch, "amo_download", download)
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    api, engine, llm = company(tmp_path, [{"tool": "seller-desk:look_at_picture", "input": {}},
                                          "Bu Bento Lab kollageni: teri uchun.", "Rasm yo'q."])
    amo = Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, AMO)
    monkeypatch.setattr(desk_mod, "DESK", d)
    form = {**hook("Narxi qancha"), "message[add][0][attachment][type]": "picture",
            "message[add][0][attachment][link]": "https://amojo.amocrm.ru/attachments/a1/b2/p.jpg"}
    assert d.amocrm(form, KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, c["id"])
    assert fetched == ["https://amojo.amocrm.ru/attachments/a1/b2/p.jpg"]          # fetched when looked at
    shown = [b for m in llm.calls[1]["messages"] for b in (m["content"] if isinstance(m["content"], list) else [])
             for b in (b.get("content") if isinstance(b.get("content"), list) else [b])]
    images = [b for b in shown if b.get("type") == "image"]
    assert images and images[-1]["source"] == {"type": "base64", "media_type": "image/jpeg",
                                               "data": base64.b64encode(jpeg).decode()}
    assert amo.sent == [("501", "Bu Bento Lab kollageni: teri uchun.")]
    rows = db(engine.store, SellerMessage, "page", c["id"], 10)["rows"]
    assert rows[0]["text"] == "Narxi qancha\n[rasm]" and "bento-jar" not in json.dumps(rows, default=str)   # never kept
    assert desk_mod.customer_pictures({"id": 999}) == [] and desk_mod.picture_type(b"%PDF") == ""


def test_a_voice_message_is_fetched_without_the_token_first_and_only_from_amocrm(tmp_path, monkeypatch):
    asked = []

    def answer(req: httpx.Request) -> httpx.Response:
        asked.append(req.headers.get("Authorization"))
        return httpx.Response(200 if req.headers.get("Authorization") else 401, content=b"OggS")
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(answer)))
    path = tmp_path / "v.ogg"
    ch.amo_download(AMO, "https://amojo.amocrm.ru/attachments/a/b/v.ogg", str(path))
    assert path.read_bytes() == b"OggS" and asked == [None, "Bearer long-lived-token"]
    with pytest.raises(ch.SendError):
        ch.amo_download(AMO, "https://evil.example/v.ogg", str(path))
    with pytest.raises(ch.SendError):
        ch.amo_download({**AMO, "AMOCRM_TOKEN": ""}, "https://amojo.amocrm.ru/attachments/a/b/v.ogg", str(path))
    assert len(asked) == 3                                                       # never to another host
    hops = []

    def moved(req: httpx.Request) -> httpx.Response:                            # as seen live, 2026-11-07
        hops.append((req.url.host, req.headers.get("Authorization")))
        if req.url.host == "amojo.amocrm.ru":
            return httpx.Response(301, headers={"location": "https://drive-b.amocrm.ru/download/d1"}, content=b"<a href>")
        if req.url.host == "drive-b.amocrm.ru":
            if not req.headers.get("Authorization"):
                return httpx.Response(401)
            return httpx.Response(301, headers={"location": "https://hb.ru-msk.vkcloud-storage.ru/b/v.m4a?sig=x"})
        if req.url.host == "hb.ru-msk.vkcloud-storage.ru":
            return httpx.Response(200, content=b"....ftypM4A voice")
        return httpx.Response(200, content=b"never")
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(moved)))
    ch.amo_download(AMO, "https://amojo.amocrm.ru/attachments/a/b/v.mp4", str(path))
    assert path.read_bytes() == b"....ftypM4A voice"
    assert hops == [("amojo.amocrm.ru", None), ("drive-b.amocrm.ru", None),            # refused without the token,
                    ("amojo.amocrm.ru", "Bearer long-lived-token"), ("drive-b.amocrm.ru", "Bearer long-lived-token"),
                    ("hb.ru-msk.vkcloud-storage.ru", None)]                            # never to the storage

    def away(req: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://evil.example/v.m4a"})
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(away)))
    with pytest.raises(ch.SendError) as err:
        ch.amo_download(AMO, "https://amojo.amocrm.ru/attachments/a/b/v.mp4", str(path))
    assert err.value.code == "bad_host"                                          # a redirect away from amoCRM: refused



# ---------------------------------------------------------------------------------------------- a task for a person
def test_a_task_goes_to_the_leads_responsible_user_and_never_accepts_an_unsorted_lead(monkeypatch):
    """«Talk to this customer» (the owner, 2026-11-07): on the lead, to its responsible user, due in AMOCRM_TASK_MINUTES;
    on the contact while the lead is still in Unsorted (a write to such a lead accepts it)."""
    import time as clock
    lead = {"status_id": 201, "pipeline_id": 11, "responsible_user_id": 9001}
    posted, patched, refuse = [], [], []
    pipeline = {"_embedded": {"statuses": [{"id": 200, "sort": 10, "type": 1}, {"id": 201, "sort": 20, "type": 0}]}}

    def answer(req: httpx.Request) -> httpx.Response:
        if req.method == "PATCH":
            if refuse:
                return httpx.Response(403, json={"title": "Forbidden"})
            patched.append((req.url.path, json.loads(req.content)["responsible_user_id"]))
            return httpx.Response(200, json={})
        if req.url.path == "/api/v4/leads/77":
            return httpx.Response(200, json=lead)
        if req.url.path == "/api/v4/leads/pipelines/11":
            return httpx.Response(200, json=pipeline)
        if req.url.path == "/api/v4/tasks" and req.method == "POST":
            posted.append(json.loads(req.content))
            return httpx.Response(200, json={})
        return httpx.Response(404, json={})
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(answer)))
    ch._amo_pipelines.clear()
    assert ch.amo_task({**AMO, "AMOCRM_TASK_MINUTES": "30"}, "77", "501", "Gaplashing:  ulgurji   narx") == "leads"
    task = posted[-1][0]
    assert {k: task[k] for k in ("text", "entity_id", "entity_type", "task_type_id", "responsible_user_id")} == \
        {"text": "Chat: https://tiniqshop.amocrm.ru/leads/detail/77\nGaplashing: ulgurji narx",   # the chat's card first
         "entity_id": 77, "entity_type": "leads", "task_type_id": 1, "responsible_user_id": 9001}
    assert abs(task["complete_till"] - (clock.time() + 30 * 60)) < 120
    assert patched == []                                                          # nobody named: nobody moved
    # the manager whose turn it is gets the deal and the contact, so one who sees only her own deals can open them
    assert ch.amo_task(AMO, "77", "501", "x", responsible=9000002) == "leads"
    assert patched == [("/api/v4/leads/77", 9000002), ("/api/v4/contacts/501", 9000002)]
    assert posted[-1][0]["responsible_user_id"] == 9000002
    lead.update(status_id=200, responsible_user_id=0)                             # still in Unsorted: nobody's yet
    assert ch.amo_task(AMO, "77", "501", "x") == "contacts" and posted[-1][0]["entity_id"] == 501
    assert posted[-1][0]["text"].startswith("Chat: https://tiniqshop.amocrm.ru/contacts/detail/501\n")   # the card it is on
    ch.amo_task(AMO, "", "501", "x")
    assert posted[-1][0]["text"].startswith("Chat: https://tiniqshop.amocrm.ru/contacts/detail/501\n")   # no lead: the contact's
    assert "responsible_user_id" not in posted[-1][0]                            # (the contact cannot be read here)
    patched.clear()
    assert ch.amo_task(AMO, "77", "501", "x", responsible=9000001) == "contacts"
    assert posted[-1][0]["responsible_user_id"] == 9000001                       # whose turn it is (AMOCRM_TASK_USERS)
    assert patched == [("/api/v4/contacts/501", 9000001)]                         # an Unsorted deal is never written
    refuse.append(1)                                                              # amoCRM refuses the move: the task still goes
    assert ch.amo_task(AMO, "77", "501", "y", responsible=9000001) == "contacts" and posted[-1][0]["text"].endswith("\ny")
    refuse.clear()
    assert ch.amo_task(AMO, "77", "", "x") == "leads"                            # no contact: the lead after all
    assert ch.amo_task(AMO, "", "501", "x") == "contacts" and "responsible_user_id" not in posted[-1][0]
    with pytest.raises(ch.SendError):
        ch.amo_task(AMO, "", "", "x")
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(403, json={"title": "Forbidden"}))))
    with pytest.raises(ch.SendError):
        ch.amo_task(AMO, "", "501", "x")


def test_a_handoff_or_a_lead_in_an_amocrm_chat_leaves_a_task_once(tmp_path, monkeypatch):
    tasks = []
    monkeypatch.setattr(ch, "amo_task", lambda env, lead, contact, text, responsible=0:
                        tasks.append((str(lead), str(contact), text)) or "leads")
    monkeypatch.setattr(ch, "amo_move_lead", lambda env, lead, stage: "off")
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    replies = [{"tool": "seller-desk:handoff_to_manager", "input": {"reason": "ulgurji", "summary": "50 dona shampun narxi"}},
               "Menejerimiz bog'lanadi.",
               {"tool": "seller-desk:handoff_to_manager", "input": {"reason": "ulgurji", "summary": "yana narx"}},
               "Menejerga aytilgan.",
               {"tool": "seller-desk:save_lead", "input": {"phone": "+998 90 123 45 67", "interest": "shampun",
                                                         "customer_name": "Dilnoza", "region": "Samarqand"}},
               "Rahmat!"]
    api, engine, llm = company(tmp_path, replies)
    Amo(monkeypatch)
    ai_on(engine)
    off = Desk(engine, api, AMO)                                                 # tasks are the company's choice
    assert off.amo_task(1, "seller_task_lead", matter="x") == {"made": False, "why": "off"} and not tasks
    d = Desk(engine, api, {**AMO, "AMOCRM_TASKS": "on"})
    desk_mod.DESK = d
    for i, text in enumerate(("Optom narxi?", "Narxi qachon?", "Olaman"), 1):
        assert d.amocrm(hook(text, mid=f"m{i}"), KEY) == 200
        c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
        wait_answered(d, c["id"])
    assert [(t[0], t[1]) for t in tasks] == [("77", "501"), ("77", "501")]   # the second handoff: the same matter
    assert tasks[0][2] == "AI sotuvchi: bu mijoz bilan gaplashing — ulgurji: 50 dona shampun narxi"
    assert tasks[1][2] == ("AI sotuvchi: mijoz telefon qoldirdi, qo'ng'iroq qiling — shampun. tel: +998 90 123 45 67. "
                           "ism: Dilnoza. hudud: Samarqand")                     # a phone: to a person at once
    leads = [o for o in db(engine.store, SellerOrder, "of_customer", c["id"]) if o["kind"] == "lead"]
    assert [(o["phone"], o["name"]) for o in leads] == [("+998 90 123 45 67", "Dilnoza")]
    assert desk_mod.crm_task({"id": c["id"], "channel": "tg"}, "seller_task_lead", matter="x") == \
        {"made": False, "why": "not_amo"}


# ---------------------------------------------------------------------------------------------- up to "need", then staff
def test_a_lead_past_need_is_staffs_and_the_managers_get_the_tasks_in_turn(monkeypatch):
    """The owner's rule (2026-11-10): the seller works a lead only up to «Эҳтиёж аниқланди»; a lead staff took further
    (prices, payment, won, lost) is theirs. The seller's tasks go to the managers in turn: a → b → c → a."""
    lead = {"status_id": 203, "pipeline_id": 11, "responsible_user_id": 9001}
    posted = []

    def answer(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/v4/leads/77":
            return httpx.Response(200, json=lead)
        if req.url.path == "/api/v4/leads/pipelines/11":
            return httpx.Response(200, json=PIPELINE)
        if req.url.path == "/api/v4/leads/pipelines/12":
            return httpx.Response(200, json={"_embedded": {"statuses": [{"id": 900, "sort": 10}]}})
        if req.url.path == "/api/v4/users/9002":
            return httpx.Response(200, json={"id": 9002, "name": "Malika Karimova"})
        if req.url.path == "/api/v4/tasks" and req.method == "POST":
            posted.append(json.loads(req.content))
            return httpx.Response(200, json={})
        return httpx.Response(404, json={})
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(answer)))
    ch._amo_pipelines.clear()
    ch._amo_users.clear()
    assert ch.amo_lead_past(STAGED, "77", "need") is False                       # at «need»: still the seller's
    for status in (204, 205, 142, 143):                                          # prices, thinking, won, lost
        lead["status_id"] = status
        assert ch.amo_lead_past(STAGED, "77", "need") is True
    import time as clock                                                         # the owner, 2026-11-13: a returning
    lead.update(status_id=143, closed_at=int(clock.time()) - 35 * 86400)         # customer on a lead lost 35 days ago
    assert ch.amo_lead_past(STAGED, "77", "need") is False                       # is the seller's again
    lead["closed_at"] = int(clock.time()) - 3600                                 # closed an hour ago: still staff's
    assert ch.amo_lead_past(STAGED, "77", "need") is True
    lead.pop("closed_at")
    lead["status_id"] = 202
    assert ch.amo_lead_past(STAGED, "77", "need") is False                       # not there yet
    assert ch.amo_lead_past(AMO, "77", "need") is False                          # no stage id: never
    assert ch.amo_lead_past(STAGED, "", "need") is False
    lead.update(status_id=900, pipeline_id=12)
    assert ch.amo_lead_past(STAGED, "77", "need") is False                       # another pipeline: not ours to judge
    assert ch.amo_task_users({"AMOCRM_TASK_USERS": " 9001, 9002;9003 9002 x"}) == [9001, 9002, 9003]
    assert ch.amo_task_users({}) == []
    lead.update(status_id=203, pipeline_id=11)
    assert ch.amo_task(AMO, "77", "501", "narx", responsible=9003) == "leads"
    assert posted[-1][0]["responsible_user_id"] == 9003                          # whose turn it is, not the lead's
    assert ch.amo_user_name(AMO, 9002) == "Malika Karimova" and ch.amo_user_name(AMO, 0) == ""


def test_the_turn_goes_round_the_managers_and_is_kept_in_the_database(tmp_path):
    api, engine, llm = company(tmp_path, [])
    users = [9001, 9002, 9003]
    turns = []
    for n in range(4):
        c = db(engine.store, SellerCustomer, "touch", "amo", f"50{n}", NOW)
        who = db(engine.store, SellerOrder, "next_assignee", users, customer_id=c["id"])
        db(engine.store, SellerOrder, "add", c["id"], "handoff", "Narx: shampun", NOW, assigned_to=who)
        turns.append(who)
    assert turns == ["9001", "9002", "9003", "9001"]                             # a → b → c → a
    assert db(engine.store, SellerOrder, "next_assignee", [9003, 9001]) == "9003"   # after a list change: the next
    assert db(engine.store, SellerOrder, "next_assignee", []) is None


def test_a_customer_keeps_the_manager_they_were_given(tmp_path):
    """A child's handoff went to one manager and the same customer's price to the next; the deal ended with one
    and the first task with the other. One customer, one manager."""
    api, engine, llm = company(tmp_path, [])
    users = [9001, 9002, 9003]
    a, b, c = (db(engine.store, SellerCustomer, "touch", "amo", ref, NOW) for ref in ("501", "502", "503"))

    def give(customer):
        who = db(engine.store, SellerOrder, "next_assignee", users, customer_id=customer["id"])
        db(engine.store, SellerOrder, "add", customer["id"], "handoff", "matter", NOW, assigned_to=who)
        return who
    # a keeps 9001, and a's repeats never move the turn: c is the next new customer, so 9003
    assert [give(a), give(b), give(a), give(a), give(c)] == ["9001", "9002", "9001", "9001", "9003"]
    assert db(engine.store, SellerOrder, "next_assignee", users) == "9001"          # round again after c
    # 9001 left the list: a gets whose turn it is among the rest
    assert db(engine.store, SellerOrder, "next_assignee", [9002, 9003], customer_id=a["id"]) == "9002"


def test_the_last_line_is_in_the_customers_alphabet_with_the_name_they_typed(tmp_path, monkeypatch):
    """2026-11-22, two live last lines: a Latin «Rahmat» with the name in Cyrillic, and a Cyrillic «Раҳмат» with the
    customer's whole Instagram profile name, not the first name she typed. The line is made in code: the customer's own
    lines decide the alphabet (Instagram's «could not be displayed» never counts), the name is one they wrote."""
    monkeypatch.setattr(ch, "amo_move_lead", lambda env, lead, stage: "moved")
    monkeypatch.setattr(ch, "amo_task", lambda env, lead, contact, text, responsible=0: "leads")
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    monkeypatch.setattr(ch, "amo_lead_past", lambda env, lead, stage: False)
    monkeypatch.setattr(ch, "amo_user_name", lambda env, uid: "Zarina")
    monkeypatch.setattr(ch, "amo_contact_fill", lambda env, contact, phone, name: "filled")
    replies = ["Бор: Тонал крем. Исмингиз ва рақамингиз?",
               {"tool": "seller-desk:save_lead", "input": {"phone": "90 123 45 67",
                                                          "customer_name": "Malika gulchi Toshkent",
                                                          "interest": "тонал крем"}},
               "Раҳмат, Малика! Сизга чат орқали маълумот берсак қулайми ёки телефон орқали?"]
    api, engine, llm = company(tmp_path, replies)
    Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, {**STAGED, "AMOCRM_TASK_USERS": "9001"})
    desk_mod.DESK = d
    c = db(engine.store, SellerCustomer, "touch", "amo", "502", NOW)
    for i, text in enumerate(("Тонал крем керак, борми?", "Малика 90 123 45 67"), 1):
        assert d.amocrm(hook(text, mid=f"z{i}", contact="502"), KEY) == 200
        wait_answered(d, c["id"])
    said = json.dumps(llm.calls[2]["messages"][-1], ensure_ascii=False)
    assert "«Раҳмат, Малика! Сизга чат орқали маълумот берсак қулайми ёки телефон орқали?»" in said
    assert "gulchi" not in said and "Rahmat" not in said


def test_the_closing_line_never_mixes_alphabets():
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path
    spec = spec_from_file_location("seller_provider", Path(__file__).resolve().parent.parent / "marketplace" / "packages"
                                   / "seller-desk" / "provider.py")
    p = module_from_spec(spec)
    spec.loader.exec_module(p)
    lines = p.closing_lines
    assert lines("Malika gulchi Toshkent", ["Малика", "The message could not be displayed due to API restrictions",
                                            "90 123 45 67", "Сурадим йук деди", "крем керак"]) == [
        "Раҳмат, Малика! Сизга чат орқали маълумот берсак қулайми ёки телефон орқали?"]       # a profile name: hers only
    assert lines("Dilnoza", ["Дилноза 90 123 45 67", "Assalomu alaykum, qora nuqtalarga nima bor?"]) == [
        "Rahmat, Dilnoza! Sizga chat orqali ma'lumot bersak qulaymi yoki telefon orqali?"]      # her name, in Latin
    assert lines("Дилноза", ["Дилноза", "Қора нуқталар учун нима бор?"]) == [
        "Раҳмат, Дилноза! Сизга чат орқали маълумот берсак қулайми ёки телефон орқали?"]
    assert lines("Дилноза", ["Қора нуқталар учун нима бор?"]) == [                        # a name she never wrote
        "Раҳмат! Сизга чат орқали маълумот берсак қулайми ёки телефон орқали?"]
    assert lines("Анна", ["Анна", "Здравствуйте, сколько стоит шампунь?"]) == [
        "Спасибо, Анна! Вам удобнее получить информацию в чате или по телефону?"]
    assert lines("Gulnora", ["Gulnora", "Сочим тўкиляпти"]) == [
        "Раҳмат, Гулнора! Сизга чат орқали маълумот берсак қулайми ёки телефон орқали?"]       # her name, in Cyrillic
    assert lines("", ["https://www.instagram.com/reel/ABCDEFGHIJK/", "[rasm]", "Нархи"]) == [
        "Раҳмат! Сизга чат орқали маълумот берсак қулайми ёки телефон орқали?"]                # a link is not hers
    assert lines("", ["[rasm: «a cream jar on a white table, the label in Latin letters»]", "Нархи қанча?"]) == [
        "Раҳмат! Сизга чат орқали маълумот берсак қулайми ёки телефон орқали?"]                # nor a picture's words
    assert len(lines("Аня", ["Аня", "Шампун"])) == 2                                        # Uzbek or Russian: both, the model picks
    assert p.to_latin("Ўғилой") == "O'g'iloy" and p.to_cyrillic("Elmira") == "Элмира"


def test_a_phone_goes_to_the_manager_whose_turn_it_is_at_once_and_the_seller_stops(tmp_path, monkeypatch):
    """The owner, 2026-11-17: «Nomerni va ismni olgin tezda managerga bervorgin … Nomerni oldingmi to'xtaysan»; the
    managers of amoCRM are the real operators. The phone → the lead accepted, a task for the manager whose turn it is,
    one line to the customer, and the seller answers no more."""
    moves, tasks = [], []
    monkeypatch.setattr(ch, "amo_move_lead", lambda env, lead, stage: moves.append(stage) or "moved")
    monkeypatch.setattr(ch, "amo_task", lambda env, lead, contact, text, responsible=0:
                        tasks.append((str(lead), str(contact), text, responsible)) or "leads")
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    monkeypatch.setattr(ch, "amo_lead_past", lambda env, lead, stage: False)
    monkeypatch.setattr(ch, "amo_user_name", lambda env, uid: {9002: "Malika"}.get(int(uid), ""))
    replies = ["Ha, bor: Keratin shampun quruq sochni tiklaydi. Ismingiz va raqamingiz?",
               {"tool": "seller-desk:save_lead", "input": {"phone": "+998 90 123 45 67", "customer_name": "Dilnoza",
                                                          "interest": "quruq soch uchun shampun"}},
               "Rahmat, Dilnoza! Sizga chat orqali ma'lumot bersak qulaymi yoki telefon orqali?",
               "THIS MUST NEVER BE SENT"]
    api, engine, llm = company(tmp_path, replies)
    amo = Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, {**STAGED, "AMOCRM_TASK_USERS": "9001, 9002"})       # tasks themselves left off
    desk_mod.DESK = d
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    other = db(engine.store, SellerCustomer, "touch", "amo", "777", NOW)
    db(engine.store, SellerOrder, "add", other["id"], "handoff", "earlier", NOW, assigned_to="9001")   # 9001 had the last
    for i, text in enumerate(("Shampun bormi?", "Dilnoza, 90 123 45 67"), 1):
        assert d.amocrm(hook(text, mid=f"m{i}"), KEY) == 200
        wait_answered(d, c["id"])
    said = json.dumps(llm.calls[2]["messages"][-1], ensure_ascii=False)
    assert ("send exactly this one line" in said and "«Rahmat, [PERSON_1]! Sizga chat orqali ma'lumot bersak qulaymi yoki "
            "telefon orqali?»" in said and "your last message" in said)        # made here, in her alphabet (2026-11-22);
    #                                                                             the name masked, unmasked as it is sent
    assert "Вам удобнее" not in said and "Сизга" not in said                    # a Latin writer: one Latin line
    assert "bog'lanadi" not in said                                             # the question, not a promise (2026-11-18)
    assert moves == ["accepted", "accepted"]                                     # the phone: «accepted», no further
    assert [t[2:] for t in tasks] == [("AI sotuvchi: mijoz telefon qoldirdi, qo'ng'iroq qiling — quruq soch uchun "
                                       "shampun. tel: +998 90 123 45 67. ism: Dilnoza", "9002")]    # whose turn it is
    assert [t for _, t in amo.sent] == [replies[0], "Rahmat, Dilnoza! Sizga chat orqali ma'lumot bersak qulaymi yoki "
                                                    "telefon orqali?"]
    fresh = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    assert fresh["taken_by"] == "amoCRM: Malika" and fresh["paused_until"] > NOW + timedelta(days=3000)
    handoffs = [o for o in db(engine.store, SellerOrder, "of_customer", c["id"]) if o["kind"] == "handoff"]
    assert [(o["summary"], o["assigned_to"], o["phone"]) for o in handoffs] == [
        ("Telefon: quruq soch uchun shampun", "9002", "+998 90 123 45 67")]
    assert d.amocrm(hook("Telefon orqali", mid="m3"), KEY) == 200              # the answer is the manager's: kept, never answered
    wait_answered(d, c["id"])
    assert len(amo.sent) == 2
    assert "Customer: Telefon orqali" in db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)["missed"]
    rules = json.dumps([llm.calls[0]["system"], llm.calls[0]["messages"]], ensure_ascii=False)
    assert "«Ismingiz va raqamingiz?»" in rules and "asked only after the phone, never before it" in rules
    assert "never give a price yourself" in rules and "a phone always goes to a manager at once" in rules


def test_without_a_phone_the_seller_goes_on_to_need_and_a_refused_phone_hands_over_at_the_price(tmp_path, monkeypatch):
    """No phone (the owner, 2026-11-17: «Nomer olmasa 3-etapga oborib gaplashib ketaverasan va nomerni so'raysan
    baribir»): the chat goes on, «informed», «need» (the third stage) with the phone asked again; the price with no phone
    given → a price task for the manager whose turn it is, one line, and the seller answers no more."""
    moves, tasks = [], []
    monkeypatch.setattr(ch, "amo_move_lead", lambda env, lead, stage: moves.append(stage) or "moved")
    monkeypatch.setattr(ch, "amo_task", lambda env, lead, contact, text, responsible=0:
                        tasks.append((text, responsible)) or "leads")
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    monkeypatch.setattr(ch, "amo_lead_past", lambda env, lead, stage: False)
    monkeypatch.setattr(ch, "amo_user_name", lambda env, uid: {9001: "Zarina"}.get(int(uid), ""))
    replies = ["Ha, bor. Ismingiz va raqamingiz?",
               {"tool": "seller-desk:crm_stage", "input": {"stage": "informed"}},
               {"tool": "seller-desk:crm_stage", "input": {"stage": "need"}},
               "Quruq soch uchun Keratin shampun mos. Batafsil ma'lumot va narx uchun raqamingizni qoldirasizmi?",
               {"tool": "seller-desk:hand_over", "input": {"need": "quruq soch uchun keratin shampun", "no_phone": True}},
               "Tez orada menejerimiz narxlar haqida ma'lumot beradi.",
               "THIS MUST NEVER BE SENT"]
    api, engine, llm = company(tmp_path, replies)
    amo = Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, {**STAGED, "AMOCRM_TASK_USERS": "9001, 9002"})
    desk_mod.DESK = d
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    for i, text in enumerate(("Shampun bormi?", "Chatda yozing. Sochim quruq", "Raqam bermayman, narxi qancha?", "?"), 1):
        assert d.amocrm(hook(text, mid=f"m{i}"), KEY) == 200
        wait_answered(d, c["id"])
    assert moves == ["informed", "need", "need"]                                 # up to the third stage, forward only
    assert tasks == [("AI sotuvchi: mijozning ehtiyoji aniqlandi, narx bo'yicha u bilan gaplashing — quruq soch uchun "
                      "keratin shampun", "9001")]
    assert [t for _, t in amo.sent] == [replies[0], replies[3], replies[5]]
    assert db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)["taken_by"] == "amoCRM: Zarina"


def test_a_handoff_then_the_price_go_to_one_manager(tmp_path, monkeypatch):
    """«Mijoz 14 yoshda» went to one manager, the price to the next."""
    tasks = []
    monkeypatch.setattr(ch, "amo_move_lead", lambda env, lead, stage: "moved")
    monkeypatch.setattr(ch, "amo_task", lambda env, lead, contact, text, responsible=0:
                        tasks.append(str(responsible)) or "leads")
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    monkeypatch.setattr(ch, "amo_lead_past", lambda env, lead, stage: False)
    monkeypatch.setattr(ch, "amo_user_name", lambda env, uid: {9001: "Nodira", 9002: "Zarina"}.get(int(uid), ""))
    replies = [{"tool": "seller-desk:handoff_to_manager", "input": {"reason": "Mijoz 14 yoshda", "summary": "yog'li teri"}},
               "Menejerimiz siz bilan bog'lanadi.",
               {"tool": "seller-desk:hand_over", "input": {"need": "yog'li teri uchun BB krem", "phone": "90 123 45 67"}},
               "Tez orada menejerimiz narxlar haqida ma'lumot beradi."]
    api, engine, llm = company(tmp_path, replies)
    Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, {**STAGED, "AMOCRM_TASK_USERS": "9001, 9002", "AMOCRM_TASKS": "on"})   # as on the server
    desk_mod.DESK = d
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    for i, text in enumerate(("14 yoshdaman, yuzim yog'li", "Narxi qancha? 90 123 45 67"), 1):
        assert d.amocrm(hook(text, mid=f"m{i}"), KEY) == 200
        wait_answered(d, c["id"])
    assert tasks == ["9001", "9001"]                                             # one customer, one manager
    assert db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)["taken_by"] == "amoCRM: Nodira"


def test_no_hand_over_without_the_customers_phone(tmp_path, monkeypatch):
    """The owner, 2026-11-13: «yaxshi degan habarimga meni managerga jo'natvordi, nomerni olmadi»."""
    moves, tasks = [], []
    monkeypatch.setattr(ch, "amo_move_lead", lambda env, lead, stage: moves.append(stage) or "moved")
    monkeypatch.setattr(ch, "amo_task", lambda env, lead, contact, text, responsible=0:
                        tasks.append(text) or "leads")
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    monkeypatch.setattr(ch, "amo_lead_past", lambda env, lead, stage: False)
    monkeypatch.setattr(ch, "amo_user_name", lambda env, uid: "Durdona")
    replies = [{"tool": "seller-desk:hand_over", "input": {"need": "yog'li teri uchun Collagen T"}},
               "Narxni menejerimiz aytadi — telefon raqamingizni yozib qoldiring.",
               {"tool": "seller-desk:hand_over", "input": {"need": "yog'li teri uchun Collagen T", "phone": "90 123 45 67"}},
               "Menejerimiz narx bo'yicha siz bilan gaplashadi."]
    api, engine, llm = company(tmp_path, replies)
    amo = Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, {**STAGED, "AMOCRM_TASK_USERS": "9001"})
    desk_mod.DESK = d
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    assert d.amocrm(hook("Yaxshi", mid="m1"), KEY) == 200
    wait_answered(d, c["id"])
    assert "no phone yet" in json.dumps(llm.calls[1]["messages"], ensure_ascii=False) and not tasks
    assert db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)["taken_by"] is None   # still the seller's
    assert d.amocrm(hook("90 123 45 67", mid="m2"), KEY) == 200
    wait_answered(d, c["id"])
    assert [t for _, t in amo.sent] == ["Narxni menejerimiz aytadi — telefon raqamingizni yozib qoldiring.",
                                        "Menejerimiz narx bo'yicha siz bilan gaplashadi."]
    assert len(tasks) == 1 and "tel: 90 123 45 67" in tasks[0]
    assert db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)["taken_by"] == "amoCRM: Durdona"


def test_a_lead_staff_took_past_need_is_not_answered_and_hand_over_is_only_for_amocrm(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    monkeypatch.setattr(ch, "amo_lead_past", lambda env, lead, stage: stage == "need" and str(lead) == "77")
    api, engine, llm = company(tmp_path, ["NEVER SENT"])
    amo = Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, STAGED)
    desk_mod.DESK = d
    assert d.amocrm(hook("Narxi qancha?"), KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, c["id"])
    assert amo.sent == [] and llm.calls == []                                     # staff have it: kept for them
    assert "Customer: Narxi qancha?" in db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)["missed"]
    assert desk_mod.crm_hand_over({"id": c["id"], "channel": "tg"}) is False
    assert desk_mod.crm_task_users({"id": c["id"], "channel": "tg"}) == []


def test_a_phone_saved_again_or_a_hand_over_after_it_gives_the_customer_once(tmp_path, monkeypatch):
    """The seller does not see its past tool calls and may save the phone again, or call hand_over after save_lead:
    the customer is given to a manager once (one task, one handoff), and the repeat says nothing new."""
    tasks = []
    monkeypatch.setattr(ch, "amo_move_lead", lambda env, lead, stage: "moved")
    monkeypatch.setattr(ch, "amo_task", lambda env, lead, contact, text, responsible=0: tasks.append(text) or "leads")
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    monkeypatch.setattr(ch, "amo_lead_past", lambda env, lead, stage: False)
    lead = {"tool": "seller-desk:save_lead", "input": {"phone": "+998 90 123 45 67", "customer_name": "Dilnoza"}}
    again = {"tool": "seller-desk:hand_over", "input": {"need": "shampun", "phone": "+998 90 123 45 67"}}
    api, engine, llm = company(tmp_path, [lead, lead, again, "Rahmat! Sizga chat orqali ma'lumot bersak qulaymi yoki "
                                                            "telefon orqali?"])
    Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, STAGED)
    desk_mod.DESK = d
    assert d.amocrm(hook("Dilnoza, 90 123 45 67", mid="m1"), KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, c["id"])
    first, second, third = (json.dumps(llm.calls[i]["messages"][-1], ensure_ascii=False) for i in (1, 2, 3))
    assert "Sizga chat orqali ma'lumot bersak qulaymi" in first and "already with a manager" in second
    assert "already with a manager" in third
    orders = db(engine.store, SellerOrder, "of_customer", c["id"])
    assert sorted(o["kind"] for o in orders) == ["handoff", "lead"] and len(tasks) == 1


def test_amocrm_says_whether_an_answer_reached_the_chat(monkeypatch):
    """Written, the Salesbot run, nothing sent — and the page said sent."""
    asked, replies = [], [httpx.Response(204), httpx.Response(200, json={"_embedded": {"events": [{"id": "e1"}]}}),
                          httpx.Response(500, json={})]

    def answer(req: httpx.Request) -> httpx.Response:
        asked.append(str(req.url))
        return replies.pop(0)
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(answer)))
    assert ch.amo_sent_since(AMO, "501", 1794500000) is False                    # none: amoCRM answers 204
    assert "filter[type]=outgoing_chat_message" in unquote(asked[0]) and "filter[entity_id]=501" in unquote(asked[0])
    assert ch.amo_sent_since(AMO, "501", 1794500000) is True
    assert ch.amo_sent_since(AMO, "501", 1794500000) is None                     # unreadable: nothing said
    assert ch.amo_sent_since(AMO, "", 1794500000) is None and len(asked) == 3
    replies += [httpx.Response(204), httpx.Response(200, json={"_embedded": {"events": [{"id": "e2"}]}})]
    assert ch.amo_sent_since(AMO, "501", 1794500000, lead_id="77") is True      # filed under the lead (2026-11-13)
    assert "filter[entity]=lead" in unquote(asked[-1]) and "filter[entity_id]=77" in unquote(asked[-1])
    replies += [httpx.Response(204), httpx.Response(204)]
    assert ch.amo_sent_since(AMO, "501", 1794500000, lead_id="77") is False     # on neither


def test_an_answer_amocrm_did_not_send_is_kept_as_not_delivered(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "amo_lead_ad", lambda env, lead: "")
    monkeypatch.setattr(ch, "amo_lead_past", lambda env, lead, stage: False)
    api, engine, llm = company(tmp_path, ["Ha, bor."])
    amo = Amo(monkeypatch, delivered=False)
    ai_on(engine)
    d = Desk(engine, api, {**AMO, "AMOCRM_SENT_WAIT": "0"})
    assert d.amocrm(hook("Shampun bormi?"), KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, c["id"])
    last = db(engine.store, SellerMessage, "page", c["id"], 5)["rows"][-1]
    assert amo.sent == [("501", "Ha, bor.")] and last["error"].startswith("amo_refused: Salesbot")   # not "sent"
    assert db(engine.store, SellerCustomer, "conversations")[0]["waiting_since"] is not None        # still waiting


def test_the_phone_and_name_a_customer_gave_go_on_their_contact_card_beside_its_numbers(monkeypatch):
    """The owner, 2026-11-16: «nomerni olganidan keyin amocrmdagi contact kartochkasiga yozib qo'ya oladimi» — «Telefon
    va ism»: the phone added to the card's Phone field beside the numbers it has (never twice), the card's name made the
    name they gave; only the contact is written, never the lead."""
    card = {"id": 501, "name": "__gulchehra__17", "custom_fields_values": [
        {"field_code": "PHONE", "values": [{"value": "+998 90 111 11 11", "enum_id": 7, "enum_code": "WORK"}]}]}
    calls = []

    def answer(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path, json.loads(req.content) if req.content else None))
        if req.url.path == "/api/v4/contacts/501" and req.method == "GET":
            return httpx.Response(200, json=card)
        if req.url.path == "/api/v4/contacts/501" and req.method == "PATCH":
            return httpx.Response(200, json={})
        return httpx.Response(404, json={})
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(answer)))
    assert ch.amo_contact_fill(AMO, "501", "90 123 45 67", " Gulchehra ") == "filled"
    assert calls[-1] == ("PATCH", "/api/v4/contacts/501", {"name": "Gulchehra", "custom_fields_values": [
        {"field_code": "PHONE", "values": [{"value": "+998 90 111 11 11", "enum_code": "WORK"},
                                           {"value": "+998901234567", "enum_code": "MOB"}]}]})
    card.update(name="Gulchehra", custom_fields_values=[{"field_code": "PHONE", "values": [
        {"value": "+998 90 111 11 11", "enum_code": "WORK"}, {"value": "+998901234567", "enum_code": "MOB"}]}])
    calls.clear()
    assert ch.amo_contact_fill(AMO, "501", "+998 (90) 123-45-67", "Gulchehra") == "same"      # already there: no write
    assert [c[0] for c in calls] == ["GET"]
    card.update(custom_fields_values=[])                                        # a card with no phone yet
    assert ch.amo_contact_fill(AMO, "501", "998935554433") == "filled"
    assert calls[-1][2] == {"custom_fields_values": [{"field_code": "PHONE", "values": [
        {"value": "+998935554433", "enum_code": "MOB"}]}]}                       # no name given: the name stays
    assert ch.amo_contact_fill(AMO, "501", "12-34") == "same"                    # not a phone: nothing written
    assert not any("/leads" in c[1] for c in calls)
    with pytest.raises(ch.SendError):
        ch.amo_contact_fill(AMO, "", "901234567")
