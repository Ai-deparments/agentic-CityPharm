"""HR candidate search: the web with sources (both model backends), hh.uz through its official API, and search links a
person opens. No scraping: nothing here logs in to or automates LinkedIn or hh."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.switch import ManageError, add
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime.engine import Engine
from agentco.runtime.llm import AnthropicLLM, LLMReply, ScriptedLLM, web_sources
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"


def org_with_hr(**company):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food", **company}}, cat)
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    return json.loads(json.dumps(client_org(plan), default=str)), cfg, plan


def test_hr_recruiter_gets_the_web_hh_and_search_links():
    org, cfg, plan = org_with_hr()
    tools = org["agents"]["hr.recruiter"]["tools"]
    assert {"builtin:web_search", "builtin:web_fetch", "jobs:resume_search", "jobs:vacancy_search", "recruiting:search_links"} <= set(tools)
    assert plan.connectors["jobs"].connector == "hh" and plan.connectors["jobs"].mode == "mock"
    assert "recruiting" in plan.packages and "builtin:web_search" in org["agents"]["hr.head"]["tools"]
    assert "Uzbekistan" in org["agents"]["hr.recruiter"]["prompt"] or "O'zbekiston" in org["agents"]["hr.recruiter"]["prompt"]


class WebLLM(ScriptedLLM):
    """Answers like the API does after a server-side web search: with cited sources."""

    def complete(self, model, tier, system, messages, tools, web=False):
        self.calls.append({"web": web, "tools": [t["name"] for t in tools]})
        if len(self.calls) == 1:
            return LLMReply([{"type": "text", "text": "…"}], "pause_turn", {}, model)           # a long search: continue
        return LLMReply([{"type": "text", "text": "Topildi: 2 nomzod.\n\n**Sources:**\n- https://hh.uz/search"}], "end_turn", {}, model,
                        sources=[{"url": "https://hh.uz/resume/1", "title": "Oshpaz"}, {"url": "https://example.org/x", "title": "X"}],
                        web_calls=[{"name": "web_search", "input": {"query": "oshpaz Toshkent site:hh.uz"}}])


def test_engine_gives_the_web_only_to_allowed_agents_and_lists_sources():
    import io
    from agentco.progress import Progress
    org, _, _ = org_with_hr()
    engine = Engine(org, WebLLM([]), Store(), packages_path=[])
    out = io.StringIO()
    progress = Progress("en", out=out, live=False)
    progress.event("ready", org=org)
    engine.hub.subscribe("tool_call", lambda **e: progress.event("tool_call", **e), owner="test")
    turn = engine.run("hr.recruiter", "Toshkentda oshpaz toping")
    assert "Rauf · Rekruter searched the web: oshpaz Toshkent site:hh.uz" in out.getvalue()     # the search is visible
    assert engine.llm.calls[0]["web"] is True and len(engine.llm.calls) == 2           # pause_turn → one more call
    assert "web_search" not in engine.llm.calls[0]["tools"]                             # model-side, not a function tool
    assert turn.text.startswith("Topildi: 2 nomzod.\n\n**Manbalar:**") and "Sources" not in turn.text   # heading in Uzbek
    assert turn.text.endswith("- https://hh.uz/search\n- Oshpaz — https://hh.uz/resume/1\n- X — https://example.org/x")
    assert turn.text.count("Manbalar") == 1                                               # one list, not two
    other = Engine(org, ScriptedLLM(["ok"]), Store(), packages_path=[])
    other.run("taminot.head", "salom")
    assert other.llm.calls[0]["web"] is False


def test_api_request_uses_the_right_web_tools_and_reads_citations():
    class Messages:
        searches = 0

        content: list = []

        def create(self, **kwargs):
            self.kwargs = kwargs
            n, blocks = self.searches, self.content

            class R:
                content, stop_reason = blocks, "end_turn"

                class usage:
                    input_tokens = output_tokens = cache_read_input_tokens = cache_creation_input_tokens = 0
                    server_tool_use = type("S", (), {"web_search_requests": n})()
            return R
    llm = AnthropicLLM.__new__(AnthropicLLM)
    llm.max_tokens, llm.client = 16000, type("C", (), {"messages": Messages()})()
    assert llm.complete("claude-sonnet-5", "T2", [], [{"role": "user", "content": "x"}], [], web=True).cost is None
    types = [t.get("type") for t in llm.client.messages.kwargs["tools"]]
    assert types == ["web_search_20260209", "web_fetch_20260209"]
    assert llm.client.messages.kwargs["tools"][1]["blocked_domains"] == ["linkedin.com", "hh.uz", "hh.ru"]
    llm.client.messages.searches = 3                                                   # $10 per 1,000 searches on top
    assert llm.complete("claude-sonnet-5", "T2", [], [{"role": "user", "content": "x"}], [], web=True).cost == pytest.approx(0.03)
    block = lambda **b: type("B", (), {"model_dump": lambda self, exclude_none=True: b})()          # noqa: E731
    Messages.content = [block(type="server_tool_use", name="code_execution", input={"code": "..."}),
                        block(type="server_tool_use", name="web_search", input={"query": "oshpaz Toshkent"})]
    reply = llm.complete("claude-sonnet-5", "T2", [], [{"role": "user", "content": "x"}], [], web=True)
    assert reply.web_calls == [{"name": "web_search", "input": {"query": "oshpaz Toshkent"}}]      # searches only, not code runs
    llm.complete("claude-haiku-4-5", "T1", [], [{"role": "user", "content": "x"}], [], web=True)
    assert [t.get("type") for t in llm.client.messages.kwargs["tools"]] == ["web_search_20250305", "web_fetch_20250910"]
    content = [{"type": "web_search_tool_result", "content": [{"type": "web_search_result", "url": "https://a.uz", "title": "A"}]},
               {"type": "text", "text": "…", "citations": [{"type": "web_search_result_location", "url": "https://b.uz", "title": "B"}]}]
    assert web_sources(content) == [{"url": "https://b.uz", "title": "B"}]                 # citations win
    assert web_sources(content[:1]) == [{"url": "https://a.uz", "title": "A"}]             # else the search results


FAKE_WEB_CLAUDE = """#!{python}
import json, os, sys
args = sys.argv[1:]
here = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(here, "args.json"), "w").write(json.dumps(args))
open(os.path.join(here, "system.md"), "w").write(open(args[args.index("--system-prompt-file") + 1]).read())
sys.stdin.read()
def emit(o): print(json.dumps(o), flush=True)
emit({{"type": "assistant", "message": {{"content": [{{"type": "tool_use", "id": "w1", "name": "WebSearch", "input": {{"query": "oshpaz Toshkent"}}}}]}}}})
emit({{"type": "user", "message": {{"content": [{{"type": "tool_result", "tool_use_id": "w1",
      "content": 'Links: [{{"title": "Oshpaz rezyume", "url": "https://hh.uz/resume/abc"}}, {{"title": "Chef, Tashkent", "url": "https://www.linkedin.com/in/demo"}}]'}}]}}}})
emit({{"type": "result", "is_error": False, "structured_output": {{"answer": "Ikki nomzod topildi."}}, "usage": {{}}}})
"""


def test_subscription_mode_switches_on_claude_codes_web_tools_and_keeps_the_links(tmp_path):
    from agentco.runtime.llm import ClaudeCodeLLM
    exe = tmp_path / "claude"
    import sys
    exe.write_text(FAKE_WEB_CLAUDE.format(python=sys.executable))
    exe.chmod(0o755)
    reply = ClaudeCodeLLM(binary=str(exe)).complete("m", "T2", [{"type": "text", "text": "You are the recruiter."}],
                                                   [{"role": "user", "content": "Oshpaz toping"}], [], web=True)
    args = json.loads((tmp_path / "args.json").read_text())
    assert args[args.index("--tools") + 1: args.index("--tools") + 3] == ["WebSearch", "WebFetch"]
    assert args[args.index("--allowedTools") + 1: args.index("--allowedTools") + 3] == ["WebSearch", "WebFetch"]
    denied = args[args.index("--disallowedTools") + 1: args.index("--strict-mcp-config")]       # LinkedIn/hh pages never opened
    assert {"WebFetch(domain:linkedin.com)", "WebFetch(domain:*.linkedin.com)", "WebFetch(domain:hh.uz)"} <= set(denied)
    assert reply.text == "Ikki nomzod topildi." and reply.web_calls == [{"name": "web_search", "input": {"query": "oshpaz Toshkent"}}]
    assert "THE INTERNET" in (tmp_path / "system.md").read_text() and "Manbalar:" in (tmp_path / "system.md").read_text()
    assert {"url": "https://hh.uz/resume/abc", "title": "Oshpaz rezyume"} in reply.sources     # shown under Sources


def load_hh(monkeypatch, mode):
    monkeypatch.setenv("HH_MODE", mode)
    spec = importlib.util.spec_from_file_location("hh_tools_test", MARKET / "connectors" / "hh" / "tools.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_hh_demo_mode_is_marked_as_demo(monkeypatch):
    hh = load_hh(monkeypatch, "mock")
    res = hh.resume_search("oshpaz")
    assert res["items"] and all(i["demo"] and i["source"] == "demo data" and i["url"].startswith("https://example.org/") for i in res["items"])
    assert "oshpaz" in res["items"][0]["title"].lower()


def test_hh_real_mode_uses_the_official_api_or_says_what_is_missing(monkeypatch):
    hh = load_hh(monkeypatch, "real")
    monkeypatch.delenv("HH_TOKEN", raising=False)
    calls = []

    class Response:
        def __init__(self, status, data):
            self.status_code, self._data = status, data

        def json(self):
            return self._data

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(self.status_code)

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append((url, params, headers))
        if url.endswith("/areas/97"):
            return Response(200, {"areas": [{"id": "2759", "name": "Ташкент", "areas": []}, {"id": "2778", "name": "Самарканд", "areas": []}]})
        if "Authorization" not in headers:
            return Response(403, {"errors": [{"type": "forbidden"}]})
        return Response(200, {"found": 1, "items": [{"title": "Oshpaz", "area": {"name": "Ташкент"}, "age": 30,
                                                     "total_experience": {"months": 62}, "salary": {"from": 7000000, "currency": "UZS"},
                                                     "experience": [{"company": "Demo Burger", "position": "Oshpaz"}],
                                                     "alternate_url": "https://hh.uz/resume/xyz"}]})
    import httpx
    monkeypatch.setattr(httpx, "get", fake_get)
    res = hh.resume_search("oshpaz", city="Toshkent")
    assert res["needs_access"] and res["open_yourself"] == "https://hh.uz/search/resume?text=oshpaz&area=2759"
    monkeypatch.setenv("HH_TOKEN", "t")
    res = hh.resume_search("oshpaz", city="Toshkent", experience="moreThan6")
    item = res["items"][0]
    assert item == {"title": "Oshpaz", "city": "Ташкент", "age": 30, "experience_years": 5.2, "salary": "from 7000000 UZS",
                    "last_job": "Demo Burger, Oshpaz", "url": "https://hh.uz/resume/xyz", "source": "hh.uz"}
    url, params, headers = calls[-1]
    assert url == "https://api.hh.ru/resumes" and params["host"] == "hh.uz" and params["area"] == "2759"
    assert params["experience"] == "moreThan6" and headers["Authorization"] == "Bearer t" and "@" not in headers["HH-User-Agent"]


def test_search_links_for_a_person_to_open():
    spec = importlib.util.spec_from_file_location("recruiting_provider", MARKET / "packages" / "recruiting" / "provider.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tools = {}

    class App:
        def tool(self, name):
            return lambda fn: tools.setdefault(name, fn)
    module.register(App())
    links = tools["search_links"]("Oshpaz", "Toshkent", ["fastfud"])
    assert links["hh_resumes"] == "https://hh.uz/search/resume?text=Oshpaz+fastfud&area=2759"
    assert links["linkedin_people"].startswith("https://www.linkedin.com/search/results/people/?keywords=Oshpaz+fastfud+Toshkent")
    assert '"Oshpaz" AND "fastfud"' in links["linkedin_boolean"] and "site%3Aolx.uz" in links["olx_uz"]


def test_the_only_connector_for_a_capability_is_picked_and_add_can_choose_real():
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "X", "industry_pack": "fast-food"}}, cat)
    cat.packs["fast-food"].connectors.pop("jobs")                       # no template default: hh is the only jobs connector
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok and plan.connectors["jobs"].connector == "hh"
    data = json.loads(json.dumps(cfg))
    add(cat, data, "hh", mode="real")
    assert data["connectors"]["jobs"] == {"use": "hh", "mode": "real"}
    with pytest.raises(ManageError):
        add(cat, data, "alipos", mode="real")                            # demo only until AliPOS opens its API


def test_a_malformed_tool_input_is_caught_when_the_catalog_loads():
    from agentco.catalog import CatalogError, _check_references
    cat = load_catalog(MARKET)
    props = cat.connectors["hh"].tools[0].input_schema["properties"]
    props["text"] = {"type": "string", "description": "role and skills", 'e.g. "oshpaz"': None}   # what an unquoted comma does
    with pytest.raises(CatalogError, match="vacancy_search' input 'text' is malformed"):
        _check_references(cat)
