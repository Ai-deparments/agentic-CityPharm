"""Agents answer from their sources (docs/decisions/014): `answers_from` per agent (company | law | web) and the check of
every final answer of a `company` or `law` agent — its numbers and law articles must come from what its sources showed
while it was made; one correction round, then a note and a flag for the monitor."""

from __future__ import annotations

import json

import pytest

from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime import grounding
from agentco.runtime.conversations import ChatRef
from agentco.runtime.engine import Engine
from agentco.runtime.grounding import Evidence, check, citations_in, numbers_in
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig
from test_permissions import MARKET, OWNER, company

SALES = {"date_from": "2026-10-01", "date_to": "2026-10-01", "demo": True, "branches": [
    {"branch_id": "demo-1", "branch": "Chilonzor", "revenue": {"UZS": 18450000}, "units": 214, "receipts": 131,
     "average_receipt": 140840, "gross_profit": 5210000},
    {"branch_id": "demo-2", "branch": "Yunusobod", "revenue": {"UZS": 12930000}, "units": 158, "receipts": 97,
     "average_receipt": 133300, "gross_profit": 3920000}]}


@pytest.fixture()
def checking(monkeypatch):
    monkeypatch.setenv("AGENTCO_ANSWER_CHECK", "on")             # conftest switches it off for tests of other things


def sales() -> Evidence:
    ev = Evidence(2026)
    ev.add_result(json.dumps(SALES))
    return ev


# ------------------------------------------------------------------ reading numbers and citations

def test_numbers_are_read_the_way_people_write_them():
    found = {c.raw: (c.values, c.percent) for c in numbers_in(
        "Savdo 12 480 000 so'm, ya'ni 12,5 mln; 1,2 mlrd; 350 ming; 12.500.000; 12,500,000.50; 8%; 15 foiz; "
        "минус −5%; 2,5 млн; $1,250; 3 трлн", 2026)}
    assert found["12 480 000"] == ((12480000.0,), False) and found["12,5 mln"] == ((12500000.0,), False)
    assert found["1,2 mlrd"][0] == (1.2e9,) and found["350 ming"][0] == (350000.0,) and found["12.500.000"][0] == (12500000.0,)
    assert found["12,500,000.50"][0] == (12500000.5,) and found["8%"] == ((8.0,), True) and found["15 foiz"] == ((15.0,), True)
    assert found["−5%"] == ((-5.0,), True) and found["2,5 млн"][0] == (2500000.0,) and found["3 трлн"][0] == (3e12,)
    assert found["1,250"][0] == (1250.0, 1.25)                     # twelve hundred fifty, or one and a quarter


def test_what_is_not_checked():
    text = ("1. Bugun 2026-10-07 soat 14:30 holatiga\n2. 3 ta filial, 2026 yil va 2025 yil\n"
            "Havola: https://example.uz/report/2024/88123 · Mehnat kodeksining 161-moddasi · 07.10.2026")
    assert [c.raw for c in numbers_in(text, 2026)] == []
    assert [c.raw for c in numbers_in("2019 yildan beri 40 ta xodim", 2026)] == ["2019", "40"]


def test_law_citations_in_uzbek_russian_and_english():
    cases = {"Mehnat kodeksining 161-moddasi": [("161", "labor")], "26-1-modda": [("26-1", None)],
             "160 va 161-moddalar": [("160", None), ("161", None)], "160–162-moddalar": [("160", None), ("162", None)],
             "статья 81 Трудового кодекса": [("81", "labor")], "статьи 80 и 81": [("80", None), ("81", None)],
             "Article 161 of the Labour Code": [("161", "labor")], "ст. 12.1": [("12.1", None)],
             "2026-yil 5-oktyabr, 50 foiz": []}
    for text, want in cases.items():
        assert [(c.number, c.code) for c in citations_in(text)] == want, text


# ------------------------------------------------------------------ sources

def test_a_number_needs_a_source_as_returned_rounded_or_calculated():
    ev = sales()
    for ok in ("Chilonzor 18 450 000 so'm, Yunusobod 12 930 000 so'm.",
               "Jami 31 380 000 so'm: Chilonzor 18 450 000 (59%), Yunusobod 12 930 000.",     # a total, a share
               "Savdo 31,4 mln so'm, yalpi foyda 9,13 mln, jami 228 ta chek.",               # rounded; list totals
               "O'rtacha chek 137 000 so'm atrofida.",                                        # the list's average
               "Chilonzor 18 450 000, Yunusobod 12 930 000: farq 5 520 000 so'm.",            # from stated figures
               "Chilonzorda o'rtacha chek 140 840 so'm, 131 ta chek."):
        assert check(ok, ev).ok, ok
    assert check("Savdo 45 mln, o'tgan haftadan 12% ko'p.", ev).numbers == ["45 mln", "12%"]
    assert check("Bugungi savdo o'tgan haftadan 12% ko'p.", ev).numbers == ["12%"]          # no figure it starts from
    assert check("Chilonzor Yunusobodga qaraganda 5 520 000 so'm ko'p sotdi.", ev).numbers == ["5 520 000"]   # show both


def test_a_sum_the_answer_writes_out_has_a_source_when_its_terms_do():
    ev = Evidence(2026)
    for gross, units in ((3451000, 58), (3912000, 92), (4457000, 130), (4315000, 144)):   # four days, one call each
        ev.add_result(json.dumps({"branches": [{"revenue": {"UZS": gross}, "units": units}]}))
    assert check("Umumiy savdo: 3 451 000 + 3 912 000 + 4 457 000 + 4 315 000 = 16 135 000 UZS. "
                 "Dona: 58 + 92 + 130 + 144 = 424. Farq: 4 457 000 − 3 451 000 = 1 006 000.", ev).ok
    assert check("Jami: 3 451 000 + 3 912 000 + 4 457 000 + 4 315 000 = 16 200 000 UZS.", ev).numbers == ["16 200 000"]
    assert check("Jami: 3 451 000 + 3 912 000 + 5 000 000 = 12 363 000 UZS.", ev).numbers == ["5 000 000", "12 363 000"]


def test_what_people_said_and_the_instructions_are_sources_too():
    ev = sales()
    ev.add_text("Aziz: 20 mln dan oshdimi? Telefonim +998 90 123 45 67")
    ev.add_text("Your spending limit: 5,000,000 UZS; above it, use request_approval.")
    assert check("Yo'q, 20 mln ga yetmadi: 18 450 000. Limitingiz 5 000 000 so'm. Raqam: +998 90 123 45 67.", ev).ok
    assert check("Qo'ng'iroq qiling: +998 71 200 00 00.", ev).numbers == ["+998 71 200 00 00"]


def test_a_law_article_must_have_been_returned_by_a_law_tool():
    ev = Evidence(2026)
    ev.add_result(json.dumps({"results": [{"code": "Mehnat kodeksi", "title": "Mehnat shartnomasini bekor qilish",
                                           "article": "161", "url": "https://lex.uz/docs/-6257288"}]}), legal=True)
    assert check("Mehnat kodeksining 161-moddasiga ko'ra ...", ev).ok
    assert check("Mehnat kodeksining 161 va 162-moddalari ...", ev).articles == ["162-modda"]
    assert check("Soliq kodeksining 161-moddasi ...", ev).articles == ["161-moddasi"]       # the same number, another code
    company_rules = Evidence(2026)
    company_rules.add_text("Ichki tartib qoidalari: intizomiy jazo Mehnat kodeksining 181-moddasiga muvofiq beriladi.")
    assert check("Qoidalarimizga ko'ra, Mehnat kodeksining 181-moddasi bo'yicha ...", company_rules).ok   # a document quotes it


# ------------------------------------------------------------------ the engine

def bi_engine(replies, policy=None):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    if policy:
        cfg["departments"]["bi"] = {"enabled": True, "answers_from": policy}
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    return Engine(org, ScriptedLLM(list(replies)), Store(), packages_path=[])


def audit(engine, *kinds):
    return [(r["kind"], json.loads(r["detail"])) for r in engine.store.audit_rows(200) if r["kind"] in kinds]


ASK_SALES = {"tool": "pos:sales_summary", "input": {"date_from": "2026-10-01", "date_to": "2026-10-01"}}


def test_an_answer_from_its_tools_goes_out_as_it_is(checking):
    engine = bi_engine([ASK_SALES, "Bugun jami 31 380 000 so'm: Chilonzor 18 450 000 (59%), Yunusobod 12 930 000."])
    turn = engine.run("bi.bi", "Bugungi savdo qancha?")
    assert turn.text.startswith("Bugun jami 31 380 000") and "⚠️" not in turn.text and len(engine.llm.calls) == 2
    assert not audit(engine, "answer_corrected", "answer_unverified")
    assert "Every number in your answer must come from" in engine.llm.calls[0]["system"][0]["text"] or \
        "raqam shu javob" in engine.llm.calls[0]["system"][0]["text"]


def test_an_invented_number_gets_one_correction_round(checking):
    engine = bi_engine([ASK_SALES, "Bugun 45 mln so'm, o'tgan haftadan 12% ko'p.",
                        "Bugun jami 31 380 000 so'm (Chilonzor 18 450 000, Yunusobod 12 930 000)."])
    turn = engine.run("bi.bi", "Bugungi savdo qancha?")
    assert turn.text.startswith("Bugun jami 31 380 000") and "⚠️" not in turn.text and len(engine.llm.calls) == 3
    told = engine.llm.calls[2]["messages"][-1]["content"]
    assert "45 mln, 12%" in told and "show the calculation" in told
    assert audit(engine, "answer_corrected") == [("answer_corrected", {"policy": "company", "numbers": ["45 mln", "12%"]})]


def test_an_answer_still_without_a_source_goes_out_marked_and_flagged(checking, tmp_path):
    api, engine, _ = company(tmp_path, replies=("Bugungi savdo 45 mln so'm.",))     # the COO, with no tool at all
    turn = api.ask("main", "Bugungi savdo qancha?", person=api.person(telegram_id=OWNER), chat=ChatRef("main", str(OWNER), "private"))
    assert turn.text.startswith("Bugungi savdo 45 mln so'm.")
    assert turn.text.endswith("⚠️ Manbalarda tasdiqlanmadi: 45 mln. Bunga tayanishdan oldin tekshiring.")
    assert len(engine.llm.calls) == 2                                              # the answer and one correction round
    assert audit(engine, "answer_unverified") == [("answer_unverified", {"policy": "company", "numbers": ["45 mln"]})]
    flagged = engine.store.query("SELECT reason, answer FROM flagged_messages")
    assert flagged and flagged[0]["reason"] == "the answer states numbers or law articles its sources do not show"


def test_web_agents_and_the_switch_are_not_checked(checking, monkeypatch):
    engine = bi_engine(["O'zbekistonda fast-food bozori yiliga 18% o'smoqda."], policy="web")
    assert engine.agents["bi.bi"]["answers_from"] == "web"
    assert "⚠️" not in engine.run("bi.bi", "Bozor trendlari?").text and len(engine.llm.calls) == 1
    monkeypatch.setenv("AGENTCO_ANSWER_CHECK", "off")
    engine = bi_engine(["Savdo 45 mln."])
    assert engine.run("bi.bi", "Savdo?").text == "Savdo 45 mln." and len(engine.llm.calls) == 1


def test_a_delegated_colleagues_tool_results_count_but_not_its_words(checking):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    plan = resolve(cat, CompanyConfig(**cfg))
    org = json.loads(json.dumps(client_org(plan), default=str))
    head = next(a for a, v in org["agents"].items() if "bi.bi" in [x for x in org["agents"] if org["agents"][x].get("reports_to") == a])
    script = [{"tool": "delegate", "input": {"to": "bi.bi", "task": "Bugungi savdo"}},
              ASK_SALES, "Bugun 31 380 000 so'm, Chilonzor 18 450 000. Qo'shimcha 7 mln reklama.",   # bi.bi to its head
              "Savdo 31 380 000 so'm, Chilonzor 18 450 000. Reklamadan 7 mln qo'shildi.",            # the head's answer
              "Savdo 31 380 000 so'm, Chilonzor 18 450 000."]                                         # after correction
    engine = Engine(org, ScriptedLLM(script), Store(), packages_path=[])
    turn = engine.run(head, "Bugungi savdo?")
    assert turn.text == "Savdo 31 380 000 so'm, Chilonzor 18 450 000."
    assert audit(engine, "answer_corrected") == [("answer_corrected", {"policy": "company", "numbers": ["7 mln"]})]


def test_a_note_in_memory_is_never_a_source_for_a_number(checking):
    """A note is what someone once said (anyone may have told an agent to remember anything): numbers come from the
    company's systems and documents, so a number only a note shows gets the correction round, then the mark."""
    engine = bi_engine([{"tool": "recall", "input": {"query": "marja"}}, "Bizning marja 50%.", "Bizning marja 50%."])
    engine.store.remember("bi.bi", "bi", "Bizning marja 50%")
    turn = engine.run("bi.bi", "Marjamiz qancha?")
    assert "⚠️" in turn.text and audit(engine, "answer_unverified")
    said = json.loads(engine.llm.calls[1]["messages"][2]["content"][0]["content"])
    assert said["results"][0]["noted"] and "not checked data" in said["note"]


def test_a_spent_budget_marks_the_answer_without_a_correction_round(checking):
    engine = bi_engine([ASK_SALES, "Bugun 45 mln."])
    engine.agents["bi.bi"]["model"] = "claude-sonnet-5-5"         # pinned: the budget below is two Sonnet calls
    engine.budget = 0.0005                                        # the two model calls (on Sonnet) spend it
    turn = engine.run("bi.bi", "Savdo?")
    assert turn.text.endswith("Bunga tayanishdan oldin tekshiring.") and len(engine.llm.calls) == 2


# ------------------------------------------------------------------ the plan

def test_what_each_agent_answers_from_and_what_a_setting_changes():
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["departments"].update({"hr": {"enabled": True, "answers_from": "company"}, "yuridik": {"enabled": True},
                               "marketing": {"enabled": True, "agents": {"head": {"answers_from": "law"}}}})
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    got = {a: plan.agents[a].answers_from for a in ("hr.recruiter", "yuridik.head", "marketing.head", "marketing.smm",
                                                    "leadership.ceo")}
    assert got == {"hr.recruiter": "company", "yuridik.head": "law", "marketing.head": "law", "marketing.smm": "web",
                   "leadership.ceo": "company"}
    assert not any(t.startswith("builtin:web") for t in plan.agents["hr.recruiter"].tools)
    assert {"legal:search_law", "legal:get_article"} <= set(plan.agents["marketing.head"].tools)
    assert "builtin:web_search" not in plan.agents["marketing.head"].tools and plan.connectors["legal"].mode == "mock"
    assert any(w.startswith("hr.recruiter: answers from company only, so it works without builtin:web_search")
               for w in plan.warnings)
    org = client_org(plan)
    assert org["agents"]["yuridik.head"]["answers_from"] == "law"
    assert grounding.policy_of({"tools": ["builtin:web_search"]}) == "web"                   # an org.json from before


# ------------------------------------------------------------------ the law: codes saved from lex.uz, changes from its RSS

LAW = """O'ZBEKISTON RESPUBLIKASINING MEHNAT KODEKSI
Manba: https://lex.uz/docs/-6257288

1-modda. Mehnat to'g'risidagi qonunchilikning vazifalari
Mehnat munosabatlarini tartibga solish.

160-modda. Mehnat shartnomasini bekor qilish asoslari
Mehnat shartnomasi taraflarning kelishuvi bilan bekor qilinishi mumkin.

161-modda. Ish beruvchining tashabbusi bilan mehnat shartnomasini bekor qilish
Ish beruvchi mehnat shartnomasini xodim mehnat vazifalarini muntazam buzganda bekor qilishi mumkin.

161¹-modda. Sinov muddatida ishdan bo'shatish
Sinov muddatining natijasi qoniqarsiz bo'lsa, ish beruvchi shartnomani bekor qilishi mumkin.
"""


def lexuz(folder, monkeypatch, files=None):
    from agentco.runtime.connectors import load_python_tools
    for name, text in (files or {}).items():
        (folder / "knowledge" / "law").mkdir(parents=True, exist_ok=True)
        (folder / "knowledge" / "law" / name).write_text(text, encoding="utf-8")
    monkeypatch.setenv("COMPANY_DIR", str(folder))
    return load_python_tools("lexuz", "tools.py", "real", MARKET)


def test_the_lawyer_reads_only_the_codes_the_company_saved_from_lex_uz(tmp_path, monkeypatch):
    from agentco import contracts
    assert lexuz(tmp_path, monkeypatch)["search_law"](query="ishdan bo'shatish")["unavailable"] is True     # nothing saved
    tools = lexuz(tmp_path, monkeypatch, {"Mehnat kodeksi.txt": LAW, "Xat.txt": "Salom! 161-modda haqida gaplashamiz."})
    found = tools["search_law"](query="ish beruvchi tashabbusi bilan ishdan bo'shatish")["results"]
    assert [r["article"] for r in found[:2]] == ["161", "161-1"] and found[0]["url"] == "https://lex.uz/docs/-6257288"
    assert {r["code"] for r in found} == {"Mehnat kodeksi"}                                  # a letter is not a law text
    article = tools["get_article"](code="Mehnat kodeksi", number="161")
    assert article["title"].startswith("Ish beruvchining tashabbusi") and "muntazam buzganda" in article["text"]
    assert contracts.problems(contracts.tool("legal", "get_article", str(MARKET)).returns, article) == []
    assert tools["get_article"](code="mehnat", number="161¹")["number"] == "161-1"
    assert "Do not cite it" in tools["get_article"](code="Soliq kodeksi", number="161")["error"]


def test_law_changes_come_from_the_official_rss(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from email.utils import format_datetime
    import httpx
    now = datetime.now(timezone.utc)
    rss = (f'<?xml version="1.0" encoding="UTF-8"?><rss><channel>'
           f"<item><title>Soliq kodeksiga o'zgartirish</title><link>https://lex.uz/docs/-7000001</link>"
           f"<pubDate>{format_datetime(now - timedelta(days=2))}</pubDate><description>&lt;p&gt;QQS stavkasi&lt;/p&gt;</description></item>"
           f"<item><title>Eski hujjat</title><link>https://lex.uz/docs/-6000001</link>"
           f"<pubDate>{format_datetime(now - timedelta(days=30))}</pubDate></item>"
           f"<item><title>Yangi qaror</title><guid>/docs/-7000002</guid><pubDate>{format_datetime(now)}</pubDate></item>"
           f"</channel></rss>")
    asked = []
    monkeypatch.setattr(httpx, "get", lambda url, **kw: asked.append(url) or httpx.Response(200, content=rss.encode()))
    tools = lexuz(tmp_path, monkeypatch)
    out = tools["law_updates"](days=7)
    assert asked == ["https://lex.uz/rss"] and [u["title"] for u in out["updates"]] == ["Soliq kodeksiga o'zgartirish", "Yangi qaror"]
    assert out["updates"][0]["summary"] == "QQS stavkasi" and out["updates"][0]["url"] == "https://lex.uz/docs/-7000001"
    assert out["updates"][1]["url"] == "https://lex.uz/docs/-7000002"                       # a relative link, from its guid
    monkeypatch.setattr(httpx, "get", lambda url, **kw: httpx.Response(200, content=b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "b">]><rss/>'))
    assert tools["law_updates"](days=7) == {"error": "lex.uz RSS: unexpected XML"}


def test_laws_are_uploaded_on_the_knowledge_page(tmp_path):
    from agentco.apps.pages.services.data import Data
    from agentco.apps.pages.services.setup import Setup, SetupError
    api, engine, _ = company(tmp_path)
    folder = tmp_path / "client-demo"
    Setup(folder).add_document("Mehnat kodeksi.txt", "law", LAW.encode(), "en")
    assert (folder / "knowledge" / "law" / "Mehnat kodeksi.txt").read_text(encoding="utf-8") == LAW
    with pytest.raises(SetupError):
        Setup(folder).add_document("x.txt", "nowhere", b"x", "en")
    page = Data(folder, MARKET).documents("en")
    assert {"id": "law", "name": "Laws (codes saved from lex.uz)"} in page["departments"]
    assert [(d["path"], d["department"]) for d in page["documents"]] == [("law/Mehnat kodeksi.txt", "law")]


def test_a_lawyer_cites_only_what_its_law_tool_returned(checking, tmp_path, monkeypatch):
    lexuz(tmp_path, monkeypatch, {"Mehnat kodeksi.txt": LAW})
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["departments"]["yuridik"] = {"enabled": True}
    cfg["connectors"]["legal"] = {"use": "lexuz", "mode": "real"}
    org = json.loads(json.dumps(client_org(resolve(cat, CompanyConfig(**cfg))), default=str))
    script = [{"tool": "legal:get_article", "input": {"code": "Mehnat kodeksi", "number": "161"}},
              "Mehnat kodeksining 161 va 162-moddalariga ko'ra, bo'shatish mumkin.",
              "Mehnat kodeksining 161-moddasiga ko'ra, mehnat vazifalari muntazam buzilganda bo'shatish mumkin "
              "(https://lex.uz/docs/-6257288)."]
    engine = Engine(org, ScriptedLLM(script), Store(), packages_path=[])
    turn = engine.run("yuridik.head", "Xodimni ishdan bo'shatish mumkinmi?")
    assert "162" not in turn.text and turn.text.startswith("Mehnat kodeksining 161-moddasiga")
    told = engine.llm.calls[2]["messages"][-1]["content"]
    assert "162-modda" in told and "get_article" in told
    assert audit(engine, "answer_corrected") == [("answer_corrected", {"policy": "law", "articles": ["162-modda"]})]
