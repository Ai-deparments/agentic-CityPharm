"""Explore (agentco/explore.py, Engine._builtin_explore): an agent reads what its built questions do not give, from the
read-only endpoints its connected system lists, and nothing else."""

from __future__ import annotations

import json

import pytest

from agentco import explore as ex
from test_permissions import company

LIST = [
    {"id": "deals", "method": "GET", "path": "/api/deals", "about": "deals", "params": {"limit": "≤ 250"}},
    {"id": "deal", "method": "GET", "path": "/api/deals/{id}", "about": "one deal"},
    {"id": "docs", "method": "GET", "path": "/entity/{type}", "about": "documents", "choices": {"type": ["demand", "supply"]}},
    {"id": "report", "method": "POST", "path": "/reports/olap", "about": "a read the vendor does with POST"},
]


def fetcher(calls, answer=None):
    def fetch(method, path, params):
        calls.append((method, path, params))
        return answer if answer is not None else {"rows": [{"id": 1, "amount": 500}]}
    return fetch


def test_the_first_call_lists_what_can_be_read_and_a_read_goes_only_to_a_listed_endpoint():
    calls = []
    listed = ex.run("Demo CRM", LIST, fetcher(calls), None, None, "real")
    assert [e["id"] for e in listed["endpoints"]] == ["deals", "deal", "docs", "report"] and listed["endpoints"][2]["choices"]
    assert ex.run("Demo CRM", LIST, fetcher(calls), "deals", {"limit": 5}, "real")["data"] == {"rows": [{"id": 1, "amount": 500}]}
    assert calls == [("GET", "/api/deals", {"limit": 5})]
    assert "no endpoint 'delete_deal'" in ex.run("Demo CRM", LIST, fetcher(calls), "delete_deal", {}, "real")["error"]
    assert ex.run("Demo CRM", LIST, fetcher(calls), "report", {"x": 1}, "real")["endpoint"] == "report"
    assert calls[-1] == ("POST", "/reports/olap", {"x": 1})            # a documented read POST keeps its method
    assert "demo mode" in ex.run("Demo CRM", LIST, fetcher(calls), "deals", {}, "mock")["error"]


def test_path_values_stay_values_and_choices_limit_them():
    calls = []
    assert ex.run("S", LIST, fetcher(calls), "deal", {"id": 42}, "real")["endpoint"] == "deal" and calls[-1][1] == "/api/deals/42"
    for bad in ("../admin", "1/delete", "x?y=1", ""):
        assert "error" in ex.run("S", LIST, fetcher(calls), "deal", {"id": bad}, "real")
    assert "needs id" in ex.run("S", LIST, fetcher(calls), "deal", {}, "real")["error"]
    assert "must be one of: demand, supply" in ex.run("S", LIST, fetcher(calls), "docs", {"type": "webhook"}, "real")["error"]
    assert calls[-1][1] == "/api/deals/42"                              # nothing refused was sent
    with pytest.raises(ValueError):
        ex.run("S", [{"id": "x", "method": "DELETE", "path": "/x"}], fetcher(calls), "x", {}, "real")


def test_big_answers_are_cut_so_a_question_stays_cheap():
    rows = [{"id": i, "note": "n" * 1000, "file": "QUJD" * 1000} for i in range(300)]
    out = ex.run("S", LIST, fetcher([], {"rows": rows}), "deals", {}, "real")
    data = out["data"]["rows"]
    assert out["cut"] and len(json.dumps(out, ensure_ascii=False)) <= ex.MAX_CHARS + 500
    assert data[-1].get("_more") and data[0]["file"] == "(binary data left out)" and data[0]["note"].endswith("…")


def test_an_agent_explores_only_the_systems_of_its_own_tools(tmp_path):
    api, engine, _ = company(tmp_path, replies=(
        {"tool": "explore", "input": {"capability": "stock", "endpoint": "deals", "params": {"limit": 3}}},
        {"tool": "explore", "input": {"capability": "crm"}}, "Tayyor."))
    calls = []
    engine.connector_tools["stock"]["explore"] = lambda endpoint=None, params=None: ex.run(
        "Demo stock", LIST, fetcher(calls), endpoint, params, "real")
    head = engine.agents["taminot.head"]
    assert not any(s["name"] == "explore" for s in engine._tool_specs(head))     # demo systems: nothing to explore
    engine.org["connectors"]["stock"]["mode"] = "real"                           # stock connected for real, sales not
    spec = next(s for s in engine._tool_specs(head) if s["name"] == "explore")
    assert spec["input_schema"]["properties"]["capability"]["enum"] == ["stock"]   # offered with its own real system only
    engine.run("taminot.head", "Qaysi hujjatlar bor?")
    results = [m["content"] for m in engine.llm.calls[-1]["messages"] if m["role"] == "user" and isinstance(m["content"], list)]
    said = [json.loads(r[0]["content"]) for r in results]
    assert said[0]["endpoint"] == "deals" and calls == [("GET", "/api/deals", {"limit": 3})]
    assert "only the systems of your own tools: stock" in said[1]["error"]          # crm is not its system
    hr = engine.agents["hr.recruiter"]
    assert not any(s["name"] == "explore" for s in engine._tool_specs(hr))        # hh in demo mode: not offered


def test_peoples_personal_data_never_leaves_through_explore_whatever_the_system():
    person = {"id": 7, "name": "Aziz Karimov", "inn": "301234567", "ПолноеНаименование": "OOO Baby",
              "phone": "+998 90 123 45 67", "email": "aziz@mail.uz", "birthday": "1990-01-01", "ДатаРождения": "1990",
              "Пол": "М", "passport_series": "AA", "pinfl": "31234567890123", "home_address": "Chilonzor 1",
              "salary": 9000000, "photo_url": "https://x/p.jpg", "card_number": "8600 1234 5678 9012",
              "custom_fields_values": [{"field_code": "PHONE", "values": [{"value": "+998901234567"}]},
                                       {"field_name": "Tug'ilgan sana", "values": [{"value": "1990-01-01"}]}],
              "attributes": [{"name": "Телефон", "value": "+998 71 200 00 00"}]}
    data = ex.run("S", LIST, fetcher([], {"rows": [person]}), "deals", {}, "real")["data"]["rows"][0]
    for gone in ("birthday", "ДатаРождения", "Пол", "passport_series", "pinfl", "home_address", "salary", "photo_url", "card_number"):
        assert gone not in data, gone
    assert (data["name"], data["inn"], data["ПолноеНаименование"]) == ("Aziz Karimov", "301234567", "OOO Baby")   # kept
    assert data["phone"] == "+998 90 *** ** 67" and data["email"] == "a***@mail.uz"
    assert data["custom_fields_values"][0]["values"][0]["value"] == "+99890*****67"
    assert "values" not in data["custom_fields_values"][1]                                    # a labelled birth date
    assert "200 00 00" not in json.dumps(data, ensure_ascii=False)
