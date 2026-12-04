"""The seller guide (package `seller-guide`) and the Marketing department's seller who answers from it: the company's files
are the guide (each file and each heading a section), read again as soon as one is added, changed or removed; the whole
guide goes with every question of the seller (only the seller), and a long one as its contents, its general rules and
the closest sections, the rest through read and search; nothing outside the guide's folder is read; the seller is off
until a company switches it on with the package."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
from pathlib import Path

import pytest

from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.resolver import resolve
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.packages import search_path
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
PKG = MARKET / "packages" / "seller-guide"
EXAMPLE = PKG / "example"


def provider():
    spec = importlib.util.spec_from_file_location("seller_guide_provider", PKG / "provider.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


class FakeApp:
    """What register(app) uses: its id and config, the company folder, the tool and context decorators, a log."""

    def __init__(self, company_dir: Path, config=None):
        self.id, self.config, self.company_dir = "seller-guide", dict(config or {}), company_dir
        self.org = {"company": {"timezone": "Asia/Tashkent"}}
        self.tools, self.contexts, self.logged = {}, [], []

    def tool(self, name):
        def deco(fn):
            self.tools[name] = fn
            return fn
        return deco

    def context(self, fn):
        self.contexts.append(fn)
        return fn

    def log(self, kind, detail):
        self.logged.append((kind, detail))


SELLER = {"id": "marketing.seller", "tools": ["builtin:report", "seller-guide:sections", "seller-guide:read", "seller-guide:search"]}
OTHER = {"id": "marketing.copywriter", "tools": ["builtin:report", "social:post_stats"]}
# A company with Marketing alone (the general template names its systems: CRM, Instagram, Higgsfield …)
BASE = {"company": {"id": "t", "name": "Test Co", "industry_pack": "general"},
        "people": [{"name": "Owner", "telegram_id": 1, "owner": True}],
        "departments": {"marketing": True, "savdo": False, "taminot": False, "moliya": False, "hr": False, "bi": False}}


def with_seller(**extra):
    return {**BASE, "departments": {**BASE["departments"], "marketing": {"enabled": True, "agents": {"seller": True}}},
            "packages": {"seller-guide": True}, **extra}


def company(tmp_path: Path) -> Path:
    c = tmp_path / "client-t"
    shutil.copytree(EXAMPLE, c / "seller-guide")
    return c


def app_for(c: Path, **config) -> FakeApp:
    app = FakeApp(c, config)
    provider().register(app)
    return app


def bump(f: Path) -> None:
    """A file saved again a moment later (the guide notices by size and modification time)."""
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))


def test_every_file_and_every_heading_is_a_section_in_file_name_order(tmp_path):
    state = provider().Guide(company(tmp_path) / "seller-guide").current()
    titles = [s["title"] for s in state["sections"]]
    assert state["files"] == sorted(p.name for p in EXAMPLE.glob("*.md"))
    assert titles[0] == "Umumiy qoidalar" and "Salomlashish va ohang" in titles and "Ulgurji chegirma" in titles
    assert [s["id"] for s in state["sections"]] == [str(i) for i in range(1, len(titles) + 1)]
    assert all(s["first_file"] == (s["file"] == "01-umumiy-qoidalar.md") for s in state["sections"])
    assert not state["problems"] and state["updated"] is not None


def test_the_whole_guide_goes_to_the_seller_with_every_question_and_to_nobody_else(tmp_path):
    app = app_for(company(tmp_path))
    context = app.contexts[0]
    text = context(SELLER, "Keratin shampun qancha turadi?")
    assert "only source" in text and "115 000 so'm" in text and "Yakshanba kuni yetkazib berilmaydi" in text
    assert "Section 1: Umumiy qoidalar" in text and "longer than fits" not in text
    assert context(OTHER, "Keratin shampun qancha turadi?") is None
    assert app.logged[-1] == ("guide", {"mode": "full", "sections": app.logged[-1][1]["sections"], "files": 6, "problems": []})
    writer = {**OTHER, "tools": OTHER["tools"] + ["seller-guide:search", "seller-guide:read"]}   # granted, reads when needed
    assert context(writer, "Kurs uchun reklama matni yoz") is None


def test_the_copywriter_the_targetologist_smm_and_the_cmo_read_the_guides_facts_when_they_need_them(tmp_path):
    """2026-11-24: the copywriter wrote empty ads («kursga yoziling») — no document of theirs said what the course was;
    the facts were in the seller guide, the seller's alone."""
    app = app_for(company(tmp_path))
    found = app.tools["search"](query="Keratin shampun narxi")
    assert found["passages"] and "115 000" in json.dumps(found, ensure_ascii=False)
    on = resolve(load_catalog(MARKET), CompanyConfig(**with_seller()))
    for aid in ("marketing.copywriter", "marketing.ads", "marketing.smm", "marketing.head"):
        assert {"seller-guide:sections", "seller-guide:read", "seller-guide:search"} <= set(on.agents[aid].tools), aid
    assert not any(t.startswith("seller-guide:") for t in on.agents["marketing.analytics"].tools)


def test_a_new_section_a_changed_rule_and_a_removed_file_count_from_the_next_question(tmp_path):
    c = company(tmp_path)
    app = app_for(c)
    context = app.contexts[0]
    assert "Bonus karta" not in context(SELLER, "bonus")
    (c / "seller-guide" / "07-bonus-karta.md").write_text("# Bonus karta\n\nHar xariddan 3% bonus karta hisobiga.\n",
                                                           encoding="utf-8")
    assert "Section" in context(SELLER, "bonus") and "Har xariddan 3% bonus" in context(SELLER, "bonus")
    prices = c / "seller-guide" / "02-mahsulotlar-va-narxlar.md"
    prices.write_text(prices.read_text(encoding="utf-8").replace("115 000 so'm", "119 000 so'm"), encoding="utf-8")
    bump(prices)
    now = context(SELLER, "Keratin shampun narxi")
    assert "119 000 so'm" in now and "115 000 so'm" not in now
    (c / "seller-guide" / "07-bonus-karta.md").unlink()
    assert "Bonus karta" not in context(SELLER, "bonus")


def test_a_long_guide_gives_its_contents_its_general_rules_and_the_closest_sections_then_read_and_search(tmp_path):
    c = company(tmp_path)
    app = app_for(c, max_chars=2500)
    text = app.contexts[0](SELLER, "Viloyatga yetkazib berish qancha turadi?")
    assert "longer than fits" in text and "All its sections" in text
    assert "Assalomu alaykum" in text                                        # the first file, the general rules, always
    assert "Viloyatlar: 2–4 ish kuni" in text                                # the section closest to the question
    assert "Raqobatchilar nomi" not in text and "Not shown here: sections" in text
    assert app.logged[-1][1]["mode"] == "partial"
    sections = app.tools["sections"]()["sections"]
    banned = next(s for s in sections if s["title"] == "Hech qachon")
    got = app.tools["read"](banned["id"])
    assert "Raqobatchilar nomi" in got["text"] and got["parts"] == 1
    assert app.tools["read"]("chegirma")["title"] == "Chegirmalar va aksiyalar"   # by its title
    assert "error" in app.tools["read"]("999")
    hits = app.tools["search"]("nasiya bo'lib to'lash")["passages"]
    assert hits and hits[0]["title"] == "To'lov"
    assert app.tools["search"]("kosmik kema")["passages"] == []


def test_a_long_section_is_read_in_parts(tmp_path):
    c = tmp_path / "client-t"
    (c / "seller-guide").mkdir(parents=True)
    (c / "seller-guide" / "01-katta.md").write_text("# Katta bo'lim\n\n" + "\n\n".join(f"Qoida {i}: " + "x" * 400 for i in range(60)),
                                                    encoding="utf-8")
    app = app_for(c)
    first = app.tools["read"]("1")
    assert first["parts"] >= 3 and first["next"] == "read(section='1', part=2)" and len(first["text"]) <= 9000
    last = app.tools["read"]("1", part=first["parts"])
    assert "Qoida 59" in last["text"] and "next" not in last


def test_an_empty_or_missing_guide_tells_the_seller_to_say_so(tmp_path):
    c = tmp_path / "client-t"
    c.mkdir()
    app = app_for(c)
    assert "has not been given yet" in app.contexts[0](SELLER, "Narxlar qanday?")
    assert app.tools["sections"]()["note"].startswith("the guide is empty")
    assert app.logged[-1] == ("guide", {"mode": "empty", "sections": 0, "files": 0, "problems": []})


def test_only_the_guides_own_readable_files_are_read(tmp_path):
    c = company(tmp_path)
    guide = c / "seller-guide"
    secret = tmp_path / "secret.md"
    secret.write_text("# Maxfiy\n\nSIR-MATN\n", encoding="utf-8")
    try:
        (guide / "08-link.md").symlink_to(secret)
    except (OSError, NotImplementedError):
        pytest.skip("no symbolic links here")
    (guide / ".hidden.md").write_text("# Yashirin\n\nYASHIRIN-MATN\n", encoding="utf-8")
    (guide / "README.md").write_text("# Readme\n\nREADME-MATN\n", encoding="utf-8")
    (guide / "rasm.png").write_bytes(b"\x89PNG")
    (guide / "09-buzuq.docx").write_bytes(b"not a zip")
    text = app_for(c).contexts[0](SELLER, "savol")
    assert "SIR-MATN" not in text and "YASHIRIN-MATN" not in text and "README-MATN" not in text
    assert "09-buzuq.docx" in text and "Not readable" in text                  # a broken file is named, never guessed


def test_the_seller_is_off_until_switched_on_with_the_package_and_then_gets_its_tools():
    cat = load_catalog(MARKET)
    seller = next(a for a in cat.departments["marketing"].agents if a.id == "seller")
    assert seller.default is False and seller.answers_from == "company" and seller.reports_to == "head"
    for lang in ("en", "uz"):
        assert "{{persona}}" in seller.prompt[lang] and "{{company.name}}" in seller.prompt[lang]
    plan = resolve(cat, CompanyConfig(**BASE))
    assert plan.ok, plan.errors
    assert "marketing.seller" not in plan.agents and "seller-guide" not in plan.packages
    on = resolve(cat, CompanyConfig(**with_seller()))
    assert on.ok, on.errors
    assert on.agents["marketing.seller"].reports_to == "marketing.head"
    assert {"seller-guide:sections", "seller-guide:read", "seller-guide:search"} <= set(on.agents["marketing.seller"].tools)
    readers = {"marketing.seller", "marketing.copywriter", "marketing.ads", "marketing.smm", "marketing.head"}
    assert not any(t.startswith("seller-guide:") for aid, a in on.agents.items() if aid not in readers for t in a.tools)
    assert on.agents["marketing.seller"].answers_from == "company"


def test_the_seller_answers_with_the_guide_in_front_of_the_model(tmp_path):
    c = company(tmp_path)
    cat = load_catalog(MARKET, company_dir=c)
    plan = resolve(cat, CompanyConfig(**with_seller(packages={"seller-guide": True, "knowledge": False})))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    llm = ScriptedLLM([{"tool": "seller-guide:read", "input": {"section": "Ulgurji chegirma"}},
                       "Keratin shampun 115 000 so'm; 10 donadan 5% chegirma."])
    engine = Engine(org, llm, Store(), packages_path=search_path(), company_dir=c)
    turn = engine.run("marketing.seller", "Keratin shampun qancha, chegirma bormi?")
    first = llm.calls[0]["messages"][0]["content"]
    assert "115 000 so'm" in first and "Section 1: Umumiy qoidalar" in first          # the guide before the model runs
    assert {"seller-guide__sections", "seller-guide__read", "seller-guide__search"} <= set(llm.calls[0]["tools"])
    assert "50 dona va undan ko'p" in json.dumps(llm.calls[-1]["messages"], ensure_ascii=False)
    assert turn.text.startswith("Keratin shampun 115 000 so'm")


def test_a_brands_customer_gets_its_own_folder_and_the_common_files(tmp_path):
    """The owner, 2026-11-11: the seller answers by the brand the customer wrote to, from that brand's files alone."""
    from agentco.apps.seller.desk import serving
    c = tmp_path / "client-t"
    g = c / "seller-guide"
    (g / "aurora").mkdir(parents=True)
    (g / "lumen").mkdir()
    (g / "01-umumiy.md").write_text("# Umumiy qoidalar\n\nSiz deb murojaat qil.\n", encoding="utf-8")
    (g / "aurora" / "kraska.md").write_text("# Aurora kraska\n\nAurora soch bo'yog'i 12 rangda.\n", encoding="utf-8")
    (g / "lumen" / "argan.md").write_text("# Lumen Argan\n\nArgan shampun quruq soch uchun.\n", encoding="utf-8")
    app = app_for(c)
    context = app.contexts[0]
    with serving({"id": 1, "channel": "ig", "brand": "Aurora"}):
        text = context(SELLER, "soch bo'yog'i bormi?")
        found = app.tools["search"]("Argan shampun")["passages"]
        listed = [s["file"] for s in app.tools["sections"]()["sections"]]
    assert "12 rangda" in text and "Siz deb murojaat" in text and "Argan shampun" not in text
    assert "This customer wrote to Aurora" in text and app.logged[-1][1]["brand"] == "aurora"
    assert found == [] and listed == ["01-umumiy.md", "aurora/kraska.md"]     # the tools see its folder only
    with serving({"id": 2, "channel": "tg", "brand": ""}):                  # no brand known: every folder
        every = context(SELLER, "shampun")
    assert "12 rangda" in every and "Argan shampun" in every and "This customer wrote to" not in every
    assert "Never list, name or compare the company's brands" in every         # a customer of no known brand
    with serving({"id": 3, "channel": "ig", "brand": "Vega Lab"}):             # a brand with no folder: every folder
        assert "Argan shampun" in context(SELLER, "shampun")
    assert "Argan shampun" in context(SELLER, "shampun")                     # outside the desk: the whole guide
    (g / "nova").mkdir()                                                   # a brand whose files are not given yet
    with serving({"id": 4, "channel": "ig", "brand": "Nova"}):
        none_yet = context(SELLER, "shampun bormi?")
    assert "Argan shampun" not in none_yet and "12 rangda" not in none_yet and "Siz deb murojaat" in none_yet
    assert "not in the guide yet" in none_yet and "never offer the company's other brands" in none_yet


def test_a_long_file_with_no_heading_is_cut_into_passages_and_the_closest_are_chosen(tmp_path):
    c = tmp_path / "client-t"
    g = c / "seller-guide"
    g.mkdir(parents=True)
    (g / "01-umumiy.md").write_text("# Umumiy\n\nQisqa yoz.\n", encoding="utf-8")
    products = ["Tush mascara qora rangda, kipriklarni uzaytiradi."] + [f"Sovun {i}: " + "tabiiy moy. " * 60 for i in range(30)]
    (g / "nova.txt").write_text("\n\n".join(products), encoding="utf-8")   # as a Word file without headings reads
    state = provider().Guide(g).current()
    titles = [s["title"] for s in state["sections"]]
    assert len(titles) > 3 and titles[1] == f"nova (1/{len(titles) - 1})"
    app = app_for(c, max_chars=8000)
    text = app.contexts[0](SELLER, "tush mascara bormi")
    assert "kipriklarni uzaytiradi" in text and "Sovun 29" not in text           # the passage asked about, not the whole file


def rag_guide(tmp_path: Path) -> Path:
    """A guide shaped as a company with brands keeps it: general files, then a folder per brand with its list file (00…) and its cards."""
    c = tmp_path / "client-t"
    g = c / "seller-guide"
    (g / "nova").mkdir(parents=True)
    (g / "01-umumiy.md").write_text("# Umumiy qoidalar\n\n> Manba: anketa\n\nSiz deb murojaat qil.\n", encoding="utf-8")
    (g / "nova" / "00-nova-mahsulotlar.md").write_text(
        "# Nova mahsulotlari\n\n- Olive Soap — quruq teri uchun sovun (olive-soap.md)\n"
        "- Nova to'plamlari (nabor) — Gold, Snail (toplamlar.md)\n", encoding="utf-8")
    (g / "nova" / "olive-soap.md").write_text(
        "# Nova Olive Soap\n\n**Kimga mos:** quruq teri.\n**Qo'llash:** kuniga 2 marta.\n"
        "**Kalit so'zlar:** sovun, quruq teri, мыло, сухая кожа\n\nManba: sovun.docx\n", encoding="utf-8")
    (g / "nova" / "toplamlar.md").write_text(
        "# Nova to'plamlari (nabor)\n\n**To'plamlar:** Gold: BB krem, pudra, tush.\n"
        "**Kalit so'zlar:** to'plam, nabor, набор, set\n", encoding="utf-8")
    for n in range(6):                                                        # cards nobody asks about
        (g / "nova" / f"krem-{n}.md").write_text(f"# Nova krem {n}\n\nYuz uchun krem {n}, teri uchun.\n",
                                                    encoding="utf-8")
    return c


def test_rag_gives_the_general_rules_the_list_and_only_the_closest_cards(tmp_path):
    """The owner, 2026-11-14 («iloji boricha kamroq token, lekin aniq natija»): `context: rag` sends the general files
    and the brand's list in full, a card only when the question is about it; the seller reads any other itself."""
    from agentco.apps.seller.desk import serving
    c = rag_guide(tmp_path)
    app = app_for(c, context="rag")
    context = app.contexts[0]
    with serving({"id": 1, "channel": "amo", "brand": "Nova"}):
        sets = context(SELLER, "Assalomu alaykum, naborlar bormi?")
        nothing = context(SELLER, "Rahmat, hozircha kerak emas")
        russian = context(SELLER, "Здравствуйте, есть наборы?")
        by_file = app.tools["read"]("olive-soap.md")
        found = app.tools["search"]("quruq terim uchun")["passages"]
    assert app.logged[0][1]["mode"] == "rag"
    assert "Siz deb murojaat" in sets and "Olive Soap — quruq teri uchun sovun" in sets       # the rules, the list
    assert "Gold: BB krem, pudra, tush" in sets and "kuniga 2 marta" not in sets            # the set's card, not soap's
    assert "Yuz uchun krem" not in sets and "seller-guide:read" in sets
    assert "Gold: BB krem" not in nothing and "kuniga 2 marta" not in nothing              # nothing asked: no card
    assert "Gold: BB krem" in russian                                                       # «наборы» finds «набор»
    for text in (sets, by_file["text"], found[0]["text"]):
        assert "Kalit so'zlar" not in text and "Manba:" not in text and "anketa" not in text
    assert by_file["title"] == "Nova Olive Soap" and "kuniga 2 marta" in by_file["text"]   # read by its file name
    assert found[0]["title"] == "Nova Olive Soap"                                           # «terim» finds «teri»
    full = app_for(c).contexts[0]                                                              # the default: as before
    with serving({"id": 2, "channel": "amo", "brand": "Nova"}):
        whole = full(SELLER, "naborlar bormi?")
    assert "kuniga 2 marta" in whole and "Yuz uchun krem 5" in whole and "Kalit so'zlar" not in whole


def test_search_reads_cyrillic_uzbek_endings_and_weighs_rare_words(tmp_path):
    g = provider()
    assert g.latin("қуруқ") == "quruq" and g.latin("ўзбек") == "o'zbek"
    assert g.stem("terim") == "teri" and g.stem("naborlar") == "nabor" and g.stem("кожи") == "кож"
    assert g.forms("bormi? есть") == []                                                       # words that say nothing
    state = provider().Guide(rag_guide(tmp_path) / "seller-guide").current()
    ranked = g.best(state["sections"], "Ассалому алайкум, қуруқ терига мыло", 3)
    assert ranked[0][1]["title"] == "Nova Olive Soap"                                     # Cyrillic finds Latin
    nabor = g.best(state["sections"], "teri uchun nabor", 2)
    assert nabor[0][1]["title"] == "Nova to'plamlari (nabor)"                             # the rare word wins
