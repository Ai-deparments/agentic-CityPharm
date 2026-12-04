"""The AI seller silent for one brand (the owner, 2026-11-11: «aster dan kelganiga javob yozmasin ai hozircha umuman
kerakmas»): META_BRANDS `seller_ai: false` keeps it from answering that brand's customers — on its Instagram Direct, and
in amoCRM's chats, whose brand is the one whose `amo_sources` name the chat's source — their lines kept for staff and
never woken; the other brands answered as before, each told which brand it is. The Brands page saves both, a lead's
link read once for its source."""

from __future__ import annotations

import json

import httpx
import pytest

from agentco.apps.pages.services.brands import Brands
from agentco.apps.pages.services.data import DataError
from agentco.apps.seller import channels as ch
from agentco.apps.seller import desk as desk_mod
from agentco.apps.seller.desk import Desk
from agentco.apps.seller.models import SellerCustomer, SellerMessage
from agentco.envfile import read_env, write_env
from test_seller_amocrm import AMO, KEY, Amo, ai_on, hook
from test_seller_desk import ENV, NOW, Sent, company, db, signed, wait_answered

BRANDS = {"mira": {"name": "Mira", "ig_user_id": "1", "page_id": "11", "ig_token": "IG_TOKEN_MIRA",
                     "amo_sources": ["23400041"]},
          "aster": {"name": "aster", "ig_user_id": "2", "page_id": "22", "ig_token": "IG_TOKEN_ASTER",
                     "seller_ai": False, "amo_sources": ["23400083"]}}
TOKENS = {"IG_TOKEN_MIRA": "IGAA-mira", "IG_TOKEN_ASTER": "IGAA-aster"}


@pytest.fixture(autouse=True)
def no_desk(monkeypatch):
    desk_mod.DESK = None
    monkeypatch.setattr(ch, "own_names", lambda env: set())     # the brands' own accounts: none, unless a test says
    yield
    desk_mod.DESK = None


def direct(account, sender, text, mid):
    event = {"object": "instagram", "entry": [{"id": account, "messaging": [
        {"sender": {"id": sender}, "recipient": {"id": account}, "timestamp": int(NOW.timestamp() * 1000),
         "message": {"mid": mid, "text": text}}]}]}
    return json.dumps(event).encode()


def test_rules_read_from_the_brands():
    env = {"META_BRANDS": json.dumps(BRANDS)}
    assert ch.quiet_brands(env) == ["aster"]
    assert (ch.amo_brand(env, "23400083"), ch.amo_brand(env, 23400041), ch.amo_brand(env, "1")) == ("aster", "Mira", "")
    assert ch.quiet_brands({"META_BRANDS": "not json"}) == [] and ch.quiet_brands({}) == []
    assert ch.quiet_brands({"META_BRANDS": json.dumps({"a": {"name": "A", "seller_ai": "off"}})}) == ["A"]


def test_a_quiet_brands_direct_is_kept_for_staff_and_never_answered_the_others_are(tmp_path, monkeypatch):
    api, engine, llm = company(tmp_path, ["Assalomu alaykum! Mira kremi bor."])
    Sent(monkeypatch)
    seen = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda *a, **kw: seen.append(kw["where"]) or original(*a, **kw))
    d = Desk(engine, api, {**ENV, **TOKENS, "META_BRANDS": json.dumps(BRANDS)})
    body = direct("2", "9001", "Narxi qancha?", "mid.a1")
    assert d.instagram(body, signed(body)) == 200
    quiet = db(engine.store, SellerCustomer, "touch", "ig", "9001", NOW, brand="aster")
    wait_answered(d, quiet["id"])
    assert not llm.calls                                                       # aster: nothing written to them
    assert db(engine.store, SellerCustomer, "row", quiet["id"])["missed"] == ["Customer: Narxi qancha?"]
    assert d.wake_waiting() == 0                                               # and never woken later
    body = direct("1", "9002", "Krem bormi?", "mid.m1")
    assert d.instagram(body, signed(body)) == 200
    other = db(engine.store, SellerCustomer, "touch", "ig", "9002", NOW, brand="Mira")
    wait_answered(d, other["id"])
    assert len(llm.calls) == 1 and "(brand: Mira)" in seen[-1]              # Mira answered, told its brand


def test_an_amocrm_chat_is_known_by_its_source_and_a_quiet_brands_is_not_answered(tmp_path, monkeypatch):
    asked = []
    sources = {"9": 23400083, "10": 23400041}

    def answer(req: httpx.Request) -> httpx.Response:
        asked.append(req.url.path)
        assert req.method == "GET"
        if "/leads/" in req.url.path:                                          # the ad the lead came from: none
            return httpx.Response(200, json={"id": 77, "custom_fields_values": []})
        talk = req.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json={"talk_id": int(talk), "source_id": sources[talk]})
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(answer)))
    api, engine, llm = company(tmp_path, ["Assalomu alaykum! Mira bor."])
    amo = Amo(monkeypatch)
    seen = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda *a, **kw: seen.append(kw["where"]) or original(*a, **kw))
    ai_on(engine)
    d = Desk(engine, api, {**AMO, "META_BRANDS": json.dumps(BRANDS)})
    assert d.amocrm(hook("Narxi?", origin="instagram_business"), KEY) == 200          # talk 9: aster' Instagram
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, c["id"])
    assert not llm.calls and not amo.sent and d.brand_of(c) == "aster"
    assert db(engine.store, SellerCustomer, "row", c["id"])["missed"] == ["Customer: Narxi?"]
    assert d.amocrm(hook("Javob bering", mid="m2", origin="instagram_business"), KEY) == 200
    wait_answered(d, c["id"])
    assert not llm.calls and [p for p in asked if "/talks/" in p] == ["/api/v4/talks/9"]   # its source read once
    other = {**hook("Krem bormi?", mid="m3", contact="502", origin="instagram_business"), "message[add][0][talk_id]": "10"}
    assert d.amocrm(other, KEY) == 200
    c2 = db(engine.store, SellerCustomer, "touch", "amo", "502", NOW)
    wait_answered(d, c2["id"])
    assert amo.sent == [("502", "Assalomu alaykum! Mira bor.")] and "(brand: Mira)" in seen[-1]


def test_without_amocrm_sources_nothing_is_read_and_a_chats_source_falls_back_to_its_lead(monkeypatch):
    asked = []

    def answer(req: httpx.Request) -> httpx.Response:
        asked.append(str(req.url))
        if "/talks/" in req.url.path:
            return httpx.Response(404, json={})
        return httpx.Response(200, json={"id": 77, "source_id": 5})
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(answer)))
    assert ch.amo_source(AMO, talk_id="9", lead_id="77") == "5"
    assert asked[-1].endswith("/api/v4/leads/77?with=source_id")
    assert ch.amo_source({**AMO, "AMOCRM_TOKEN": ""}, talk_id="9") == "" and ch.amo_source(AMO) == ""


def test_the_brands_page_saves_the_switch_and_the_amocrm_source_from_a_leads_link(tmp_path, monkeypatch):
    folder = tmp_path / "client-b"
    folder.mkdir()
    write_env(folder / ".env", {"META_SYSTEM_USER_TOKEN": "EAA-" + "m" * 20, "AMOCRM_URL": "shop.amocrm.ru",
                                "AMOCRM_TOKEN": "t" * 20,
                                "META_BRANDS": json.dumps({"aster": {"name": "aster", "ig_user_id": "17841400000000002"}})})
    read = []
    monkeypatch.setattr(ch, "amo_source", lambda env, talk_id="", lead_id="": read.append(lead_id) or
                        ("23400083" if lead_id == "123" else ""))
    page = Brands(folder, restart=lambda d: False)
    base = {"was": "aster", "name": "aster", "ig_user_id": "17841400000000002", "ig_token": {"use": "main"},
            "ads_token": {"use": "main"}}
    page.save({**base, "seller_ai": False, "amo_sources": "https://shop.amocrm.ru/leads/detail/123"}, "en")
    saved = json.loads(read_env(folder / ".env")["META_BRANDS"])["aster"]
    assert (saved["seller_ai"], saved["amo_sources"], read) == (False, ["23400083"], ["123"])
    row = page.page()["brands"][0]
    assert (row["seller_ai"], row["amo_sources"]) == (False, ["23400083"])
    page.save({**base, "seller_ai": True, "amo_sources": "23400083, 23400085"}, "en")
    saved = json.loads(read_env(folder / ".env")["META_BRANDS"])["aster"]
    assert "seller_ai" not in saved and saved["amo_sources"] == ["23400083", "23400085"]   # on = left out
    page.save(base, "en")                                                       # an older page: both kept as they were
    assert json.loads(read_env(folder / ".env")["META_BRANDS"])["aster"]["amo_sources"] == ["23400083", "23400085"]
    for typed, code in (("https://shop.amocrm.ru/leads/detail/999", "brands.amo_lead"), ("luma", "brands.amo_bad")):
        with pytest.raises(DataError) as refused:
            page.save({**base, "amo_sources": typed}, "uz")
        assert refused.value.code == code


def test_an_amocrm_chats_brand_is_found_from_the_instagram_account_amocrm_named_its_source(tmp_path, monkeypatch):
    """The owner, 2026-11-12: a customer who wrote to one brand's Instagram through amoCRM got three brands listed.
    amoCRM names an Instagram chat in Unsorted "instagram_business:<account id>": that id is a brand's ig_user_id, so
    the chat's brand is found with no amoCRM source typed anywhere."""
    asked = []

    def answer(req: httpx.Request) -> httpx.Response:
        asked.append(req.url.path + ("?" + req.url.query.decode() if req.url.query else ""))
        path = req.url.path
        if path == "/api/v4/talks/9":
            return httpx.Response(200, json={"talk_id": 9, "source_id": 555})
        if path == "/api/v4/leads/unsorted":
            return httpx.Response(200, json={"_embedded": {"unsorted": [
                {"source_name": "instagram_business:17841400000000001", "category": "chats",
                 "_embedded": {"leads": [{"id": 70}]}},
                {"source_name": "Мои Звонки", "category": "sip", "_embedded": {"leads": [{"id": 71}]}}]}})
        if path == "/api/v4/leads" and "filter" in req.url.query.decode():
            return httpx.Response(200, json={"_embedded": {"leads": [{"id": 70, "source_id": 555}, {"id": 71, "source_id": 999}]}})
        return httpx.Response(200, json={"id": 77, "custom_fields_values": []})      # the lead's ad: none
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(answer)))
    monkeypatch.setattr(ch, "_amo_accounts", {})
    monkeypatch.setattr(ch, "_amo_learned", [0.0])
    brands = {"mira": {"name": "Mira", "ig_user_id": "17841400000000001", "ig_token": "IG_TOKEN_MIRA"},
              "bentolab": {"name": "Bento Lab", "ig_user_id": "17841400000000002", "ig_token": "IG_TOKEN_ASTER"}}
    api, engine, llm = company(tmp_path, ["Assalomu alaykum! Mira bo'yog'i bor."])
    amo = Amo(monkeypatch)
    seen = []
    original = api.ask
    monkeypatch.setattr(api, "ask", lambda *a, **kw: seen.append(kw["where"]) or original(*a, **kw))
    ai_on(engine)
    d = Desk(engine, api, {**AMO, "META_BRANDS": json.dumps(brands)})
    assert d.amocrm(hook("Kraska bormi?", origin="instagram_business"), KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, c["id"])
    assert d.brand_of(c) == "Mira" and "(brand: Mira)" in seen[-1] and amo.sent
    assert ch.amo_brand({"META_BRANDS": json.dumps(brands)}, "999") == ""          # a phone source: no brand
    learned = [a for a in asked if a.startswith("/api/v4/leads/unsorted")]
    assert d.amocrm(hook("Ranglari?", mid="m2", origin="instagram_business"), KEY) == 200
    wait_answered(d, c["id"])
    assert [a for a in asked if a.startswith("/api/v4/leads/unsorted")] == learned == ["/api/v4/leads/unsorted?limit=250"]


def test_only_direct_is_answered_a_comment_is_kept_for_staff(tmp_path, monkeypatch):
    """The owner, 2026-11-13: «Faqat direct habarlarga javob bersin» — a comment under a post or ad (its chat's amoCRM
    source is the account's comments) is kept on the page, never answered; a Direct line is."""
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(200, json={"id": 77, "custom_fields_values": []}))))   # the lead: no ad, no stage
    monkeypatch.setattr(ch, "amo_source", lambda env, talk_id="", lead_id="": "556")
    monkeypatch.setattr(ch, "_amo_accounts", {"556": "17841400000000002"})
    monkeypatch.setattr(ch, "_amo_comments", {"556"})
    brands = {"bentolab": {"name": "Bento Lab", "ig_user_id": "17841400000000002", "ig_token": "IG_TOKEN_ASTER"}}
    api, engine, llm = company(tmp_path, ["Ha, bor."])
    amo = Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, {**AMO, "META_BRANDS": json.dumps(brands)})
    assert d.amocrm(hook("Нархи канчекан", origin="instagram_business"), KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "501", NOW)
    wait_answered(d, c["id"])
    assert not llm.calls and not amo.sent                                      # a comment: never answered
    rows = db(engine.store, SellerMessage, "page", c["id"], 10)["rows"]
    assert [(r["direction"], r["kind"], r["text"]) for r in rows] == [("in", "comment", "Нархи канчекан")]
    monkeypatch.setattr(ch, "_amo_comments", set())                            # the same chat as Direct: answered
    assert d.amocrm(hook("Yetkazib berasizmi?", mid="m2", origin="instagram_business"), KEY) == 200
    wait_answered(d, c["id"])
    assert len(llm.calls) == 1 and amo.sent == [("501", "Ha, bor.")]


def test_one_odd_lead_never_makes_a_direct_source_comments(monkeypatch):
    """2026-11-13: Direct lines were taken for comments after one Unsorted entry said so."""
    def answer(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/v4/leads/unsorted":
            return httpx.Response(200, json={"_embedded": {"unsorted": [
                {"source_name": "instagram_business:17841400000000003", "_embedded": {"leads": [{"id": 1}]}},
                {"source_name": "instagram_business:17841400000000003", "_embedded": {"leads": [{"id": 2}]}},
                {"source_name": "instagram_business_comments:17841400000000003", "_embedded": {"leads": [{"id": 3}]}},
                {"source_name": "instagram_business_comments:17841400000000003", "_embedded": {"leads": [{"id": 4}]}}]}})
        return httpx.Response(200, json={"_embedded": {"leads": [{"id": 1, "source_id": 83}, {"id": 2, "source_id": 83},
                                                                 {"id": 3, "source_id": 83}, {"id": 4, "source_id": 85}]}})
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(answer)))
    for name, value in (("_amo_accounts", {}), ("_amo_comments", set()), ("_amo_votes", {}), ("_amo_counted", set()),
                        ("_amo_learned", [0.0])):
        monkeypatch.setattr(ch, name, value)
    assert ch.amo_comments(AMO, "85") is True and ch.amo_comments(AMO, "83") is False   # Direct stays Direct


def test_the_companys_own_accounts_are_never_answered_and_its_own_words_never_twice(tmp_path, monkeypatch):
    """2026-11-13 14:00: Luma's and Bento Lab's accounts wrote to each other and the seller answered both sides in a
    loop (the owner: «o'zimizni brandlarga javob bermasin agent»)."""
    monkeypatch.setattr(ch, "_client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(200, json={"id": 77, "custom_fields_values": []}))))
    monkeypatch.setattr(ch, "amo_source", lambda env, talk_id="", lead_id="": "")
    monkeypatch.setattr(ch, "own_names", lambda env: {"bento lab | uzbekistan", "bentolab.uz"})
    long_answer = "Noqulaylik uchun uzr. Bu savol bo'yicha menejerimiz siz bilan bog'lanadi, raqamingizni qoldiring."
    api, engine, llm = company(tmp_path, [long_answer, "NEVER SENT"])
    amo = Amo(monkeypatch)
    ai_on(engine)
    d = Desk(engine, api, {**AMO, "META_BRANDS": json.dumps(BRANDS), **TOKENS})
    own = {**hook("Video sifati buzildi", contact="601"), "message[add][0][author][name]": "Bento Lab | Uzbekistan"}
    assert d.amocrm(own, KEY) == 200
    c = db(engine.store, SellerCustomer, "touch", "amo", "601", NOW)
    wait_answered(d, c["id"])
    assert not llm.calls and not amo.sent                                     # the company itself: never answered
    assert d.amocrm(hook("Salom", mid="m2", contact="602"), KEY) == 200
    c2 = db(engine.store, SellerCustomer, "touch", "amo", "602", NOW)
    wait_answered(d, c2["id"])
    assert amo.sent == [("602", long_answer)]
    assert d.amocrm(hook(long_answer, mid="m3", contact="603"), KEY) == 200   # its own words, back from elsewhere
    c3 = db(engine.store, SellerCustomer, "touch", "amo", "603", NOW)
    wait_answered(d, c3["id"])
    assert len(llm.calls) == 1 and len(amo.sent) == 1                         # the loop stops at once


def test_the_brands_own_names_are_read_from_instagram_once_an_hour(monkeypatch):
    read = []

    def meta(env, method, url, token, params=None, body=None):
        read.append(url)
        return {"name": "Bento Lab | Uzbekistan", "username": "bentolab.uz"} if url.endswith("/2") else {"name": "MIRA"}
    monkeypatch.undo()                                                         # the real own_names this time
    monkeypatch.setattr(ch, "_meta", meta)
    monkeypatch.setattr(ch, "_own", [0.0, set()])
    env = {"META_BRANDS": json.dumps({"bb": {"name": "Bento Lab", "ig_user_id": "2", "ig_token": "T", "instagram": "@BentoLab.uz"},
                                      "me": {"name": "Mira", "ig_user_id": "1", "ig_token": "T"}}), "T": "IGAA-x"}
    assert ch.own_names(env) == {"bento lab | uzbekistan", "bentolab.uz", "mira"}
    assert ch.own_names(env) and len(read) == 2                                # kept for an hour
    assert ch.plain_name("  @BentoLab.UZ ") == "bentolab.uz"
