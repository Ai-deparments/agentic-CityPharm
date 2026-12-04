"""The marketing playbook (package `marketing-playbook`): every topic has its header, is written for agents that exist, is
free of the source system's plumbing (Hermes, Kanban, Apify…) and of the books themselves; the tools list, page through
and search it; the Marketing department gets it, with the copywriter, from its industry template."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
PKG = MARKET / "packages" / "marketing-playbook"
# what marketolog (Hermes) had and this platform has not: a topic that still names it would send an agent looking for it
PLUMBING = re.compile(r"kanban|apify|hermes|content_note_save|content_find|team_post|image_generate|instagram_insights|"
                      r"(?<!ads:)ads_report|ads_boost_prepare|ads_activate|yt-dlp|video_watch|data/client|\{\{CLIENT|SOUL\.md|/opt/|"
                      r"tavily|cronjob", re.I)


def provider():
    spec = importlib.util.spec_from_file_location("marketing_playbook_provider", PKG / "provider.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


class FakeApp:
    """What register(app) uses: the tool decorator, the asking agent, a log."""

    def __init__(self, agent):
        self.tools, self.logged, self._agent = {}, [], agent
        self.engine = self

    def current_agent(self):
        return self._agent

    def tool(self, name):
        def deco(fn):
            self.tools[name] = fn
            return fn
        return deco

    def log(self, kind, detail):
        self.logged.append((kind, detail))


def test_every_topic_has_its_header_is_for_agents_that_exist_and_names_only_this_platforms_tools():
    marketing = {a.id for a in load_catalog(MARKET).departments["marketing"].agents}
    topics = provider().load(PKG / "library")
    assert len(topics) >= 25
    for t in topics.values():
        assert re.fullmatch(r"[a-z0-9-]+", t["id"]), t["id"]
        assert t["title"] and t["about"] and t["source"] and len(t["body"]) > 800, t["id"]
        assert t["for"] and set(t["for"]) <= marketing, (t["id"], t["for"])
        found = PLUMBING.search(t["body"])
        assert found is None, (t["id"], found and found.group())
        assert len(t["body"]) < 20000, t["id"]
    readers = {r for t in topics.values() for r in t["for"]}
    assert {"head", "smm", "copywriter", "ads", "analytics", "montage"} <= readers
    assert {"content-plan", "sales-copywriting", "ads-analysis", "image-prompt", "weekly-report"} <= set(topics)


def test_the_books_are_notes_not_the_books_and_borrowed_methods_keep_their_license():
    assert not [p for p in PKG.rglob("*") if p.suffix.lower() in (".pdf", ".epub") or p.stem == "source"]
    books = {k: v for k, v in provider().load(PKG / "library").items() if k.startswith("book-")}
    assert set(books) == {"book-scientific-advertising", "book-breakthrough-advertising", "book-boron-letters"}
    assert all(len(b["body"]) < 14000 for b in books.values())
    assert "MIT License" in (PKG / "LICENSE-marketingskills").read_text(encoding="utf-8")


def test_the_tools_list_page_and_search_the_playbook():
    app = FakeApp("marketing.smm")
    provider().register(app)
    listed = app.tools["topics"]()["topics"]
    assert listed[0]["yours"] and not listed[-1]["yours"] or all(t["yours"] for t in listed)
    assert next(t for t in listed if t["id"] == "content-plan")["yours"]
    plan = app.tools["read"]("content-plan")
    assert plan["title"] and plan["part"] == 1 and plan["text"] and plan["source"]
    whole = "".join(app.tools["read"]("content-plan", n)["text"] for n in range(1, plan["parts"] + 1))
    assert len(whole) > 800 and app.logged[0] == ("read", {"topic": "content-plan", "part": 1})
    assert "no topic 'content'" in app.tools["read"]("content")["error"] and "content-plan" in app.tools["read"]("content")["error"]
    found = app.tools["search"]("hook first seconds")["passages"]
    assert found and all({"topic", "title", "text", "score"} <= set(p) for p in found)
    assert app.tools["search"]("zzqx")["passages"] == []
    long = provider().parts("## A\n" + "x " * 9000 + "\n\n## B\nend", 4000)
    assert len(long) > 2 and all(len(p) <= 4000 for p in long) and long[-1].endswith("end")


def test_the_marketing_department_gets_the_playbook_and_the_copywriter_from_its_template():
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["departments"]["marketing"] = True
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    assert "marketing-playbook" in plan.packages and "marketing.copywriter" in plan.agents
    assert {"marketing-playbook:read", "marketing-playbook:search"} <= set(plan.agents["marketing.copywriter"].tools)
    assert all("marketing-playbook:read" in a.tools for a in plan.agents.values() if a.department == "marketing" and a.kind == "agent")
    assert not any(t.startswith("marketing-playbook:") for a in plan.agents.values() if a.department != "marketing" for t in a.tools)
    assert plan.agents["marketing.copywriter"].reports_to == "marketing.head"
    assert json.dumps(plan.agents["marketing.copywriter"].role, ensure_ascii=False)


def test_competitors_videos_feed_a_plan_only_where_they_close_our_own_weak_spots():
    """The owner's wish (2026-11-10): asked to watch the competitors' best videos for a content plan, the agent watches
    them itself, but the plan stays built on our own account and takes from them only what closes one of its weak
    spots, never a copy of them."""
    plan = (PKG / "library" / "content-plan.md").read_text(encoding="utf-8")
    weak, rivals = plan.index("Our weak spots, before any competitor"), plan.index("**Competitors**")
    assert weak < rivals                                                         # our weak spots are read first
    assert "video:watch_video" in plan[rivals:] and "our weak spot → what they do and how it did" in plan
    assert "What we take from competitors" in plan and "Never copy, never rebuild the plan" in plan
    assert "What closes our weak spots" in (PKG / "library" / "competitor-analysis.md").read_text(encoding="utf-8")
    agents = {a.id: a for a in load_catalog(MARKET).departments["marketing"].agents}
    smm = agents["smm"]
    assert {"social:competitor_posts", "video:watch_video", "brand_page:brand_page"} <= set(smm.tools)
    for lang in ("en", "uz"):
        assert "video:watch_video" in smm.prompt[lang] and "→" in smm.prompt[lang]
    assert "find our account's own weak spots first" in smm.prompt["en"]
    assert "zaif joy" in smm.prompt["uz"] and "zaif joy" in agents["analytics"].prompt["uz"]
    assert "closes one of those weak spots" in agents["analytics"].prompt["en"]
    # a plain "look at the competitors" or "make a plan" does it too: the brand page's competitors, their best watched
    assert "for every new plan, whether or not the" in plan
    analysis = (PKG / "library" / "competitor-analysis.md").read_text(encoding="utf-8")
    assert analysis.index("brand_page:brand_page(brand)") < analysis.index("`recall` the competitor list")
    assert "brand_page:brand_page" in agents["analytics"].tools and "start from them" in agents["analytics"].prompt["en"]
    assert "Asked only to look at the competitors" in smm.prompt["en"] and "rejasiz" in smm.prompt["uz"]
