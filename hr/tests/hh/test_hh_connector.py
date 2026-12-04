"""The hh connector as agents call it: the tool names, work-only answers, a clear answer when hh refuses."""

from __future__ import annotations

import json

import httpx
import pytest
import yaml

from hrapp.runtime.connectors import load_python_tools

PERSON = {"first_name": "Lola", "last_name": "Saidova", "middle_name": "Akmalovna", "age": 27, "gender": {"id": "female"},
          "photo": {"small": "https://img.hh.ru/x.jpg"}, "contact": [{"value": "+998 90 123 45 67"}],
          "birth_date": "1999-01-01", "citizenship": [{"name": "Узбекистан"}], "description": "Oilaliman, 2 farzandim bor"}
RESUME = dict(PERSON, id="cv42", title="Sotuv menejeri", area={"name": "Ташкент"}, total_experience={"months": 50},
              salary={"amount": 7000000, "currency": "UZS"}, alternate_url="https://hh.uz/resume/cv42",
              experience=[{"company": "Demo Savdo", "position": "Sotuvchi", "start": "2021-03-01", "end": None,
                           "description": "tel +998901234567"}],
              skill_set=["Savdo", "1C"], education={"level": {"name": "Высшее"}}, language=[{"name": "Русский", "level": {"name": "C1"}}],
              actions={"with_contact": {"url": "https://api.hh.ru/resumes/cv42?with_contact=true"}})
LEAKS = ("Lola", "Saidova", "Akmalovna", "+998", "img.hh.ru", "1999", "farzand", "with_contact", "\"age\"", "female")


@pytest.fixture
def tools(make_client, monkeypatch, connect, company):
    t = load_python_tools("hh", "tools.py", "real", company_dir=company)
    client = make_client()
    connect(client)
    module = t["vacancy_search"].__globals__
    monkeypatch.setitem(module, "_client", lambda: client)
    module["_areas"].clear()
    return t


def test_agents_tool_names_are_kept():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2]
    names = {t["name"] for t in yaml.safe_load((root / "marketplace/connectors/hh/connector.yaml").read_text())["tools"]}
    called = set()
    for f in (root / "marketplace/departments/hr/agents").glob("*.yaml"):
        called |= {x.split(":", 1)[1] for x in (yaml.safe_load(f.read_text()).get("tools") or []) if str(x).startswith("jobs:")}
    assert {"vacancy_search", "resume_search"} <= called <= names
    mock = load_python_tools("hh", "tools.py", "mock")
    assert names <= set(mock)


def test_resume_search_is_work_only(tools, fake):
    fake.on("GET", "/areas/97", {"areas": [{"id": "2759", "name": "Ташкент", "areas": []}]})
    fake.on("GET", "/resumes", {"found": 1, "items": [RESUME]})
    out = tools["resume_search"](text="sotuv", city="Toshkent")
    req = [r for r in fake.requests if r.url.path == "/resumes"][0]
    assert req.url.params["area"] == "2759" and req.url.params["host"] == "hh.uz"
    item = out["items"][0]
    assert item["title"] == "Sotuv menejeri" and item["experience_years"] == 4.2 and item["last_job"] == "Demo Savdo, Sotuvchi"
    text = json.dumps(out, ensure_ascii=False)
    for leak in LEAKS:
        assert leak not in text, leak


def test_resume_search_403_is_an_answer_not_a_crash(tools, fake):
    fake.on("GET", "/resumes", httpx.Response(403, json={"errors": [{"type": "forbidden"}]}))
    out = tools["resume_search"](text="oshpaz")
    assert out["needs_access"] and out["open_yourself"].startswith("https://hh.uz/search/resume?") and out["items"] == []


def test_responses_and_summary_are_work_only(tools, fake):
    fake.on("GET", "/negotiations/response", {"found": 1, "page": 0, "pages": 1, "items": [
        {"id": "n1", "state": {"name": "Не просмотрен"}, "created_at": "2026-11-20T10:00:00+0500", "has_updates": True,
         "resume": RESUME}]})
    fake.on("GET", "/resumes/cv42", RESUME)
    out = tools["vacancy_responses"](vacancy_id="v1")
    req = fake.requests[-1]
    assert req.url.params["vacancy_id"] == "v1" and "topic_id" not in req.url.params
    one = tools["resume_summary"](resume_id="cv42")
    assert "with_contact" not in str(fake.requests[-1].url)
    assert one["skills"] == ["Savdo", "1C"] and one["education_level"] == "Высшее" and one["positions"][0]["company"] == "Demo Savdo"
    text = json.dumps([out, one], ensure_ascii=False)
    for leak in LEAKS:
        assert leak not in text, leak
    assert tools["vacancy_responses"](vacancy_id="v1", collection="evil")["error"]


def test_our_vacancies_uses_the_signed_in_employer(tools, fake):
    fake.on("GET", "/employers/777/vacancies/active", {"found": 1, "items": [
        {"id": "v1", "name": "Sotuv menejeri", "area": {"name": "Ташкент"}, "counters": {"responses": 9, "unread_responses": 2},
         "alternate_url": "https://hh.uz/vacancy/v1"}]})
    out = tools["our_vacancies"]()
    assert out["items"][0]["vacancy_id"] == "v1" and out["items"][0]["new_responses"] == 2


def test_not_connected_answers_with_what_to_do(make_client, monkeypatch, company):
    t = load_python_tools("hh", "tools.py", "real", company_dir=company)
    client = make_client()                                       # nobody signed in
    monkeypatch.setitem(t["vacancy_search"].__globals__, "_client", lambda: client)
    out = t["our_vacancies"]()
    assert "hrapp hh login" in out["error"]
    out = t["vacancy_search"](text="oshpaz")
    assert out["open_yourself"].startswith("https://hh.uz/search/vacancy?")


def test_explore_lists_no_candidate_endpoints():
    t = load_python_tools("hh", "tools.py", "real")
    ids = {e["id"] for e in t["explore"].__globals__["EXPLORE"]}
    assert not ids & {"responses", "resume", "resumes"}
    assert all(e["method"] == "GET" for e in t["explore"].__globals__["EXPLORE"])


def test_hr_cabinet_view_keeps_the_resume_but_not_hh_actions():
    from hrapp.hh.views import for_hr_cabinet
    full = for_hr_cabinet(RESUME)
    assert full["first_name"] == "Lola" and "actions" not in full
