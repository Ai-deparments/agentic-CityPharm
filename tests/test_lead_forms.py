"""Leads from Meta's instant forms on the seller desk's Leads (docs/seller-desk.md → Lead forms): meta-ads `form_leads`
reads each brand's page's forms (reading only), and the runtime's marketing thread keeps each entry once as a "form"
customer with a lead, never from a demo connector."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from agentco.apps.seller import forms
from agentco.runtime.connectors import load_python_tools
from agentco.runtime.store import Store

UZ_FORM = [{"name": "yuzingiz_turi_qanaqa_?", "values": ["Yog'li"]}, {"name": "ismingiz_", "values": ["Dilnoza"]},
           {"name": "telefon_raqamingiz", "values": ["+998901234567"]}]
RU_FORM = [{"name": "полное_имя", "values": ["Анна К."]}, {"name": "номер_телефона", "values": ["+998935554433"]},
           {"name": "qayerdansiz_?", "values": ["Samarqand"]}]


@pytest.fixture()
def meta(monkeypatch):
    for k, v in {"META_SYSTEM_USER_TOKEN": "EAA-secret", "META_AD_ACCOUNT_ID": "act_1", "META_PAGE_ID": "777"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("META_BRANDS", raising=False)
    tools = load_python_tools("meta-ads", "tools.py", "real")
    return tools, tools["ad_account"].__globals__


def test_names_and_phones_are_found_however_the_form_names_them(meta):
    _, m = meta
    uz = m["_form_lead"]({"id": "11", "created_time": "2026-11-09T18:06:55+0000", "form_id": "f1", "campaign_name": "Kuz",
                          "ad_name": "Video", "field_data": UZ_FORM}, "Luma forma")
    assert (uz["name"], uz["phone"]) == ("Dilnoza", "+998901234567")
    assert uz["answers"] == [{"question": "yuzingiz turi qanaqa", "answer": "Yog'li"}] and uz["form"] == "Luma forma"
    ru = m["_form_lead"]({"id": "12", "field_data": RU_FORM, "is_organic": True}, "f")
    assert (ru["name"], ru["phone"], ru["organic"]) == ("Анна К.", "+998935554433", True)
    en = m["_form_lead"]({"id": "13", "field_data": [{"name": "first_name", "values": ["Ali"]}, {"name": "last_name", "values": ["Valiyev"]},
                                                      {"name": "email", "values": ["a@b.uz"]}, {"name": "phone_number", "values": ["+99890"]}]}, "f")
    assert (en["name"], en["email"], en["answers"]) == ("Ali Valiyev", "a@b.uz", [])
    both = m["_form_lead"]({"id": "14", "field_data": [                                # a typed name and phone, then Meta's own
        {"name": "sizni_qanday_muammo_mavjud_?", "values": ["soch_to'kilishi_va_tirnoq_mo'rtligi___________"]},
        {"name": "ismingiz_?", "values": ["Guli"]}, {"name": "telefon_raqamingiz_?", "values": ["931234455"]},
        {"name": "полное_имя", "values": ["feruza_k"]}, {"name": "номер_телефона", "values": ["561112233"]}]}, "f")
    assert (both["name"], both["phone"], both["other_names"], both["other_phones"]) == ("Guli", "931234455", ["feruza_k"], ["561112233"])
    assert both["answers"] == [{"question": "sizni qanday muammo mavjud", "answer": "soch to'kilishi va tirnoq mo'rtligi"}]


def test_form_leads_reads_every_form_after_a_time_page_by_page(meta, monkeypatch):
    tools, m = meta
    calls = []

    def call(method, path, _token=None, **params):
        calls.append((method, path, _token, params))
        if path == "777":
            return {"access_token": "PAGE-TOKEN"}
        if path == "777/leadgen_forms":
            return {"data": [{"id": "f1", "name": "Forma 1"}, {"id": "f2", "name": "Forma 2"}]}
        if path == "f1/leads" and "after" not in params:
            return {"data": [{"id": "2", "created_time": "2026-11-09T10:00:00+0000", "ad_id": "a2", "field_data": UZ_FORM}],
                    "paging": {"cursors": {"after": "A1"}, "next": "https://graph…"}}
        if path == "f1/leads":
            return {"data": [{"id": "1", "created_time": "2026-11-09T09:00:00+0000", "ad_id": "a1", "field_data": RU_FORM}],
                    "paging": {}}
        if path == "":                                                                  # the ads' links, together
            return {"a1": {"id": "a1", "account_id": "act_11", "preview_shareable_link": "https://fb.me/adspreview/1",
                           "creative": {"instagram_permalink_url": "https://www.instagram.com/p/AbC1/"}},
                    "a2": {"id": "a2", "account_id": "22", "preview_shareable_link": "https://fb.me/adspreview/2",
                           "creative": {}}}
        return {"data": []}
    monkeypatch.setitem(m, "_call", call)
    m["_AD_LINKS"].clear()
    out = tools["form_leads"](since="2026-11-08T00:00:00+00:00")
    assert [r["id"] for r in out["leads"]] == ["1", "2"] and out["forms"] == 2 and out["complete"] is True
    assert [(r["ad_id"], r["ad_link"]) for r in out["leads"]] == [               # its Instagram post, else Meta's preview
        ("a1", "https://www.instagram.com/p/AbC1/"), ("a2", "https://fb.me/adspreview/2")]
    assert [r["ad_account"] for r in out["leads"]] == ["11", "22"]                   # whose ad: its ad account, no act_
    assert "account_id" in m["AD_LINK_FIELDS"].split(",")
    looked = [c for c in calls if c[1] == ""]
    assert len(looked) == 1 and looked[0][2] is None and looked[0][3]["ids"] == "a2,a1"       # the ads' token, one call
    assert "ad_id" in [c for c in calls if c[1].endswith("/leads")][0][3]["fields"].split(",")
    calls.clear()
    tools["form_leads"](since="2026-11-08T00:00:00+00:00")
    assert not [c for c in calls if c[1] == ""]                                        # an ad's link is read once
    reads = [c for c in calls if c[1].endswith("/leads")]
    assert all(c[0] == "GET" and c[2] == "PAGE-TOKEN" for c in calls if c[1] not in ("777", ""))   # reading only, the page's token
    assert reads[0][3]["filtering"] == [{"field": "time_created", "operator": "GREATER_THAN",
                                         "value": int(datetime(2026, 11, 8, tzinfo=timezone.utc).timestamp())}]
    assert tools["form_leads"](since="kecha")["error"].startswith("since must be")
    monkeypatch.setitem(m, "_call", lambda *a, **k: (_ for _ in ()).throw(m["MetaError"]("(#200) no leads_retrieval")))
    assert "leads_retrieval" in tools["form_leads"]()["error"]


def test_answers_read_in_the_forms_own_words_and_a_form_list_without_them_still_gives_the_leads(meta, monkeypatch):
    tools, m = meta
    form = {"id": "f1", "name": "Gold forma", "questions": [
        {"key": "full_name", "label": "Full name", "type": "FULL_NAME"},
        {"key": "yuz_turingiz", "label": "Yuz turingiz?", "type": "CUSTOM",
         "options": [{"key": "yog_li", "value": "Yog'li"}, {"key": "quruq", "value": "Quruq"}]},
        {"key": "q2", "label": "Qaysi shahardansiz?", "type": "CUSTOM"}]}
    row = {"id": "5", "created_time": "2026-11-18T10:00:00+0000", "field_data": [
        {"name": "full_name", "values": ["Dilnoza"]}, {"name": "phone_number", "values": ["+998901234567"]},
        {"name": "yuz_turingiz", "values": ["yog_li"]}, {"name": "q2", "values": ["Namangan"]}]}
    seen = []

    def call(method, path, _token=None, **params):
        seen.append(params.get("fields"))
        if path == "777":
            return {"access_token": "PAGE-TOKEN"}
        if path == "777/leadgen_forms":
            if refuse and "questions" in params["fields"]:
                raise m["MetaError"]("(#100) Tried accessing nonexisting field (questions)")
            return {"data": [form if "questions" in params["fields"] else {"id": "f1", "name": "Gold forma"}]}
        if path == "f1/leads":
            return {"data": [row]}
        return {}
    monkeypatch.setitem(m, "_call", call)
    m["_AD_LINKS"].clear()
    refuse = False
    lead = tools["form_leads"](since="2026-11-17T00:00:00+00:00")["leads"][0]
    assert (lead["name"], lead["phone"]) == ("Dilnoza", "+998901234567")
    assert lead["answers"] == [{"question": "Yuz turingiz", "answer": "Yog'li"},     # « ?» off, as a key read before
                               {"question": "Qaysi shahardansiz", "answer": "Namangan"}]
    refuse = True                                   # the questions are a convenience, never what stops the leads
    lead = tools["form_leads"](since="2026-11-17T00:00:00+00:00")["leads"][0]
    assert lead["answers"] == [{"question": "yuz turingiz", "answer": "yog li"}, {"question": "q2", "answer": "Namangan"}]
    assert "id,name" in seen


def test_an_ad_this_token_cannot_read_leaves_its_lead_without_a_link_and_never_stops_the_leads(meta, monkeypatch):
    tools, m = meta
    asked = []

    def call(method, path, _token=None, **params):
        if path == "777":
            return {"access_token": "PAGE-TOKEN"}
        if path == "777/leadgen_forms":
            return {"data": [{"id": "f1", "name": "Forma 1"}]}
        if path == "f1/leads":
            return {"data": [{"id": str(n), "created_time": "2026-11-09T09:00:00+0000", "ad_id": f"b{n}", "field_data": UZ_FORM}
                             for n in (1, 2, 3)] + [{"id": "4", "created_time": "2026-11-09T09:00:00+0000", "is_organic": True,
                                                     "field_data": UZ_FORM}]}
        asked.append(path)
        if path == "" or path == "b2":                                                  # Meta refuses the whole call, then b2
            raise m["MetaError"]("(#100) Some of the aliases you requested do not exist: b2")
        if path == "b3":
            return {"id": "b3", "preview_shareable_link": "javascript:alert(1)"}         # never anything but https
        return {"id": path, "preview_shareable_link": f"https://fb.me/adspreview/{path}"}
    monkeypatch.setitem(m, "_call", call)
    m["_AD_LINKS"].clear()
    out = tools["form_leads"](since="2026-11-08T00:00:00+00:00")
    assert [r["ad_link"] for r in out["leads"]] == ["https://fb.me/adspreview/b1", "", "", ""]
    assert asked == ["", "b1", "b2", "b3"]                                               # one by one after the refusal


def test_demo_forms_answer_the_contracts_demo(monkeypatch):
    monkeypatch.delenv("META_BRANDS", raising=False)
    tools = load_python_tools("meta-ads", "tools.py", "mock")
    assert tools["form_leads"]().get("demo") is True


# ------------------------------------------------------------------ kept on the desk

class Brands:
    """A fake `ads` connector with two brands' forms."""

    def __init__(self):
        self.asked, self.leads = [], {"Luma": [], "Bento Lab": []}

    def __call__(self, since="", brand=""):
        self.asked.append((brand, since))
        return {"leads": [r for r in self.leads[brand] if r["created_time"] > since.replace("+00:00", "+0000")[:19]]}


def entry(n, minutes_ago, now, **more):
    when = (now - timedelta(minutes=minutes_ago)).astimezone(timezone.utc)
    return {"id": str(n), "created_time": when.strftime("%Y-%m-%dT%H:%M:%S+0000"), "form": "Forma", "campaign": "Kuz",
            "ad": "Video 1", "name": f"Mijoz {n}", "phone": f"+99890000000{n}",
            "answers": [{"question": "qayerdansiz", "answer": "Toshkent"}], **more}


ENV = {"META_BRANDS": json.dumps({"lk": {"name": "Luma", "ad_account_id": "1", "page_id": "p1"},
                                  "bb": {"name": "Bento Lab", "ad_account_id": "2", "page_id": "p2"},
                                  "mel": {"name": "Mira", "page_id": "p3"}})}         # no ad account: not read


def test_each_entry_is_kept_once_as_a_new_lead_with_where_it_came_from():
    from agentco.apps.seller.models import SellerCustomer, SellerOrder
    store = Store()
    source = Brands()
    engine = SimpleNamespace(store=store, _impl=lambda cap: {"form_leads": source} if cap == "ads" else {})
    now = datetime.now(timezone.utc)
    source.leads["Luma"] = [entry(1, 30, now), entry(2, 10, now, campaign="", organic=True)]
    source.leads["Bento Lab"] = [entry(3, 5, now, answers=[], email="m@k.uz")]
    assert forms.form_tick(engine, now, ENV) == "lead forms: 3 new lead(s)"
    assert sorted(b for b, _ in source.asked) == ["Bento Lab", "Luma"]
    first = (now - timedelta(days=forms.FIRST_DAYS)).astimezone(timezone.utc).isoformat()
    assert all(s == first for _, s in source.asked)                                    # the first read: 3 days back
    with store.using():
        leads = store.manager(SellerOrder).listing("lead", ["new"])
    assert len(leads) == 3 and {r["channel"] for r in leads} == {"form"}
    one = next(r for r in leads if r["ref"] == "1")
    assert (one["name"], one["phone"], one["summary"]) == ("Mijoz 1", "+998900000001", "Qayerdansiz: Toshkent")
    assert one["brand"] == "Luma"
    with store.using():
        assert store.manager(SellerOrder).kinds_ever(["order", "lead", "handoff"]) == ["lead"]       # Orders: none yet
    assert one["source"] == "form:Forma · Kuz · Video 1" and one["cname"] == "Mijoz 1"
    assert next(r for r in leads if r["ref"] == "2")["source"] == "form:Forma · organic · Video 1"
    assert next(r for r in leads if r["ref"] == "3")["summary"] == "E-mail: m@k.uz"
    with store.using():
        assert store.manager(SellerCustomer).conversations() == []                     # no chat: only the Leads
    assert forms.form_tick(engine, now + timedelta(minutes=2), ENV) is None              # not due yet
    source.asked.clear()
    source.leads["Luma"].append(entry(4, -1, now))
    later = now + timedelta(minutes=6)
    assert forms.form_tick(engine, later, ENV) == "lead forms: 1 new lead(s)"            # the old ones are not kept twice
    since = dict(source.asked)
    assert since["Luma"] > first and since["Bento Lab"] > first                        # each brand from its last entry


def test_brands_sharing_one_page_keep_each_entry_once_under_its_ads_brand_and_the_rest_under_none():
    """A client (2026-11-24): five brands on one page had every entry five times. An entry is kept under the brand
    whose ad account its ad is in, whichever brand's read saw it; without one (no ad, an ad in no brand's account, or
    not known) under no brand when the page is shared, and under the page's own brand when it is not."""
    from agentco.apps.seller.models import SellerOrder
    store = Store()
    source = Brands()
    engine = SimpleNamespace(store=store, _impl=lambda cap: {"form_leads": source} if cap == "ads" else {})
    now = datetime.now(timezone.utc)
    env = {"META_BRANDS": json.dumps({"a": {"name": "Alfa", "ad_account_id": "act_1", "page_id": "p"},
                                      "b": {"name": "Beta", "ad_account_id": "2", "page_id": "p"},
                                      "c": {"name": "Gamma", "ad_account_id": "3", "page_id": "q"}})}
    shared = [entry(1, 30, now, ad_id="9001", ad_account="2"),                          # Beta's ad, on the shared page
              entry(2, 25, now, campaign="", organic=True),                             # no ad: no brand
              entry(3, 20, now, ad_id="9003", ad_account="77"),                         # an ad in no brand's account
              entry(4, 15, now, ad_id="9004", ad_account="1"),                          # Alfa's ad
              entry(6, 12, now, ad_id="9006", ad_account="")]                           # its account not known
    source.leads = {"Alfa": list(shared), "Beta": list(shared), "Gamma": [entry(5, 10, now, campaign="", organic=True)]}
    assert forms.form_tick(engine, now, env) == "lead forms: 6 new lead(s)"            # six entries, each once
    with store.using():
        leads = store.manager(SellerOrder).listing("lead", ["new"])
        none = store.manager(SellerOrder).listing("lead", ["new"], brand="")
    assert sorted((r["ref"], r["brand"]) for r in leads) == [
        ("1", "Beta"), ("2", ""), ("3", ""), ("4", "Alfa"), ("5", "Gamma"), ("6", "")]
    assert sorted(r["ref"] for r in none) == ["2", "3", "6"]
    assert forms.home_of({"ad_account": "act_2"}, "Alfa", *forms.brand_map(env)) == "Beta"
    assert forms.home_of({}, "Gamma", *forms.brand_map(env)) == "Gamma"                # its page alone: its own
    assert forms.home_of({}, "", {}, {}) == ""                                          # one ad account, no brands


def test_a_lead_reads_a_line_an_answer_with_the_phone_to_call_and_old_ones_are_written_again():
    from agentco.apps.seller.models import SellerOrder
    assert [forms.phone_of(p) for p in ("931234455", "998 93 123 44 55", "+998931234455", "+7 912 000")] == \
        ["+998931234455", "+998931234455", "+998931234455", "+7 912 000"]
    lead = {"id": "70", "created_time": "2026-11-09T17:27:48+0000", "form": "SHX LF 2", "campaign": "SHX || LDS", "ad": "1",
            "name": "Guli", "phone": "931234455", "other_names": ["feruza_k"], "other_phones": ["561112233", "931234455"],
            "answers": [{"question": "sizni qanday muammo mavjud", "answer": "soch to'kilishi"}, {"question": "qayerdansiz", "answer": "namangan"}]}
    assert forms.summary_of(lead, "uz") == ("Sizni qanday muammo mavjud: soch to'kilishi\nQayerdansiz: namangan\n"
                                            "Formadagi boshqa ism: feruza_k\nBoshqa telefon: +998561112233")
    store = Store()
    old = dict(lead, other_names=[], other_phones=[], answers=[{"question": "x", "answer": "y_z"}])
    assert forms.keep(store, "Bento Lab", old, datetime.now(timezone.utc))
    with store.using():
        oid = store.manager(SellerOrder).listing("lead", ["new"])[0]["id"]
        store.manager(SellerOrder).set_status(oid, "in_progress", "Malika", datetime.now(timezone.utc))
    assert forms.rewrite(store, "Bento Lab", lead, "uz") and not forms.rewrite(store, "Luma", lead, "uz")
    with store.using():
        row = store.manager(SellerOrder).listing("lead", ["in_progress"])[0]
    assert row["summary"].startswith("Sizni qanday") and row["phone"] == "+998931234455"
    assert (row["status"], row["handled_by"]) == ("in_progress", "Malika")                  # what staff did stays


def test_a_lead_keeps_its_ad_link_and_leads_kept_before_get_theirs_once_never_old_entries_as_new():
    from agentco.apps.marketing.models import MarketingSync
    from agentco.apps.seller.models import SellerOrder
    store = Store()
    source = Brands()
    engine = SimpleNamespace(store=store, _impl=lambda cap: {"form_leads": source} if cap == "ads" else {})
    now = datetime.now(timezone.utc)
    url = "https://www.instagram.com/p/AbC1/"
    source.leads["Luma"] = [entry(1, 30, now, ad_link=url)]
    assert forms.form_tick(engine, now, ENV) == "lead forms: 1 new lead(s)"
    with store.using():
        assert [r["link"] for r in store.manager(SellerOrder).listing("lead", ["new"])] == [url]
        state = store.manager(MarketingSync).state(forms.SOURCE)
    assert state["counts"]["linked"] == state["counts"]["ided"] == ["Bento Lab", "Luma"]   # a first read: never back
    # a desk from before the links: its leads kept without one, its state without "linked"
    store2 = Store()
    source2 = Brands()
    engine2 = SimpleNamespace(store=store2, _impl=lambda cap: {"form_leads": source2} if cap == "ads" else {})
    assert forms.keep(store2, "Luma", entry(1, 60 * 24 * 5, now), now)              # kept 5 days ago, no link
    since = (now - timedelta(days=2)).astimezone(timezone.utc).isoformat()
    with store2.using():
        store2.manager(MarketingSync).started(forms.SOURCE, now - timedelta(hours=1))
        store2.manager(MarketingSync).succeeded(forms.SOURCE, now - timedelta(hours=1),
                                                {"since": {"Luma": since, "Bento Lab": since}})
    source2.leads["Luma"] = [entry(1, 60 * 24 * 5, now, ad_link=url, ad_id="120200000000020235"),   # kept before:
                                                                                         # gets its link and its id
                                 entry(8, 60 * 24 * 10, now, ad_link=url),               # never kept (before the desk read): stays out
                                 entry(9, 5, now, ad_link="https://fb.me/adspreview/9")]  # new: kept with its link
    assert forms.form_tick(engine2, now, ENV) == "lead forms: 1 new lead(s)"
    back = (now - timedelta(days=forms.BACK_DAYS)).astimezone(timezone.utc).isoformat()
    assert sorted(source2.asked) == [("Bento Lab", back), ("Luma", back)]              # once, BACK_DAYS back
    with store2.using():
        rows = {r["ref"]: r["link"] for r in store2.manager(SellerOrder).listing("lead", ["new"])}
        state = store2.manager(MarketingSync).state(forms.SOURCE)
    assert rows == {"1": url, "9": "https://fb.me/adspreview/9"}
    assert state["counts"]["linked"] == state["counts"]["ided"] == ["Bento Lab", "Luma"]
    with store2.using():
        sources = {r["ref"]: r["source"] for r in store2.manager(SellerOrder).listing("lead", ["new"])}
    assert sources["1"] == "form:Forma · Kuz · Video 1 · #120200000000020235"            # the ad by its id
    assert forms.source_of(entry(3, 1, now, ad_id="77")) == "form:Forma · Kuz · Video 1 · #77"
    assert forms.source_of(entry(3, 1, now, ad_id="../x")) == "form:Forma · Kuz · Video 1"
    source2.asked.clear()
    assert forms.form_tick(engine2, now + timedelta(minutes=6), ENV) is None
    assert all(s > back for _, s in source2.asked)                                      # then as before: from the last entry
    assert not forms.link(store2, "Luma", entry(1, 1, now, ad_link="https://other"))   # a link is never written over
    assert not forms.link(store2, "Luma", entry(1, 1, now, ad_link="javascript:x"))


def test_a_demo_connector_or_a_failing_brand_keeps_nothing_wrong():
    from agentco.apps.marketing.models import MarketingSync
    from agentco.apps.seller.models import SellerOrder
    store = Store()
    now = datetime.now(timezone.utc)
    demo = SimpleNamespace(store=store, _impl=lambda cap: {"form_leads": lambda **k: {"demo": True, "leads": [entry(9, 1, now)]}})
    assert forms.form_tick(demo, now, ENV) is None
    with store.using():
        assert store.manager(SellerOrder).listing("lead", ["new"]) == []
        assert store.manager(MarketingSync).state(forms.SOURCE)["error"] == "demo"

    def half(since="", brand=""):
        return {"error": "(#200) no leads_retrieval"} if brand == "Bento Lab" else {"leads": [entry(5, 3, now)]}
    store2 = Store()
    engine = SimpleNamespace(store=store2, _impl=lambda cap: {"form_leads": half})
    later = now + timedelta(minutes=10)                                                  # the demo beat was a read too
    assert forms.form_tick(engine, later, ENV) == "lead forms: 1 new lead(s); not read: Bento Lab"
    with store2.using():
        state = store2.manager(MarketingSync).state(forms.SOURCE)
    assert state["ok"] is True and state["counts"]["failed"] == ["Bento Lab"] and "Bento Lab" not in state["counts"]["since"]
    assert state["counts"]["linked"] == ["Luma"]                                    # a brand not read is not linked yet
    assert forms.form_tick(SimpleNamespace(store=store2, _impl=lambda cap: {}), later + timedelta(hours=1), ENV) is None


def test_ad_links_gives_each_ads_link_by_its_id_and_only_reads(meta, monkeypatch):
    tools, m = meta
    calls = []

    def call(method, path, _token=None, **params):
        calls.append((method, path, params))
        return {"123": {"id": "123", "name": "1", "campaign": {"name": "SHX || LDS || 2.11.2026"},
                        "creative": {"instagram_permalink_url": "https://www.instagram.com/p/X1/"}},
                "456": {"id": "456", "preview_shareable_link": "javascript:alert(1)"},      # never anything but https
                "789": {"id": "789", "name": "Dark", "creative": {"body": "Tonal krem  —\n 199 000 so'm",
                                                                  "effective_instagram_media_id": "17950000000007868"}}}
    monkeypatch.setitem(m, "_call", call)
    m["_AD_LINKS"].clear()
    out = tools["ad_links"](ad_ids=["123", "456", "789", "../act_1"])                    # an id is digits only
    assert out["ads"] == {"123": {"link": "https://www.instagram.com/p/X1/", "name": "1",
                                  "campaign": "SHX || LDS || 2.11.2026", "text": "", "media": ""},   # 456: nothing
                          "789": {"link": "", "name": "Dark", "campaign": "", "text": "Tonal krem — 199 000 so'm",
                                  "media": "17950000000007868"}}                         # an ad-only post's words, media
    assert [(c[0], c[2]["ids"]) for c in calls] == [("GET", "123,456,789")]
    assert "campaign{name}" in calls[0][2]["fields"] and "body" in calls[0][2]["fields"]
    monkeypatch.delenv("META_BRANDS", raising=False)
    assert load_python_tools("meta-ads", "tools.py", "mock")["ad_links"](ad_ids=["1"]).get("demo") is True


def test_a_chat_opened_from_an_ad_gets_its_ads_link_on_the_leads_too():
    """The owner, 2026-11-16: «raqamlarni ustini bossam ham shunday bo'lsin», «kampaniya yo'q nega»: the lead of a
    person who opened a chat from an ad shows the ad's number; it opens the ad as a form lead's does, with the ad's name
    and its campaign, each brand's from its own ad account."""
    from agentco.apps.seller.models import SellerCustomer, SellerOrder
    store = Store()
    now = datetime.now(timezone.utc)
    with store.using():
        customers = store.manager(SellerCustomer)
        bb = customers.touch("amo", "1", now, name="Kamola")
        customers.set_amo_brand(bb["id"], "Bento Lab")
        customers.set_ad_source(bb["id"], "ad:123")
        gone = customers.touch("amo", "2", now, name="Aziza")
        customers.set_amo_brand(gone["id"], "Bento Lab")
        customers.set_ad_source(gone["id"], "ad:999")                                   # an ad Meta no longer has
        lk = customers.touch("ig", "3", now, brand="Luma", name="Dilnoza")
        customers.set_source_once(lk["id"], "ad:456 · GOLD LUXE SET")
    asked = []
    own = {"Bento Lab": {"123": {"link": "https://www.instagram.com/p/X1/", "name": "BENTO DM REELS",
                              "campaign": "BENTO DM REELS || 16.11.2026"}},
           "Luma": {"456": {"link": "https://fb.me/adspreview/456", "name": "", "campaign": "LUMA DM REELS"}}}

    def links(ad_ids, brand=""):
        asked.append((brand, sorted(ad_ids)))
        return {"ads": {a: own[brand][a] for a in ad_ids if a in own[brand]}}
    engine = SimpleNamespace(store=store, _impl=lambda cap: {"form_leads": Brands(), "ad_links": links} if cap == "ads" else {})
    assert forms.form_tick(engine, now, ENV) == "lead forms: 0 new lead(s); 2 chat lead(s) got their ad's link"
    with store.using():
        rows = {r["source"]: r["link"] for r in store.manager(SellerOrder).listing("lead", ["new"])}
    assert rows == {"ad:123 · BENTO DM REELS · BENTO DM REELS || 16.11.2026": "https://www.instagram.com/p/X1/",
                    "ad:999": "", "ad:456 · - · LUMA DM REELS": "https://fb.me/adspreview/456"}
    assert sorted(asked) == [("Bento Lab", ["123", "999"]), ("Luma", ["456"])]       # each brand its own ads
    asked.clear()
    assert forms.form_tick(engine, now + timedelta(minutes=6), ENV) is None
    assert asked == [("Bento Lab", ["999"])]                                                # only the one still without
    assert forms.link_chats(store, lambda **k: {"demo": True, "links": {"999": "https://x/"}}, "Bento Lab", now) == 0
