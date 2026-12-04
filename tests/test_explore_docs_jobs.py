"""Explore (agentco/explore.py) in the e-invoice connectors (Faktura.uz, Didox) and hh.uz, against fake APIs: each lists
only read endpoints of its official API, a read reaches the vendor with the right method, path and parameters, through
the connector's own sign-in (Didox: a refused password is never tried again, explore included), and nothing is read in
demo mode, without keys, or with a parameter that would spend or change something. No real key is needed."""

from __future__ import annotations

import json
import re
from datetime import datetime

import httpx
import pytest

from agentco import explore as ex
from agentco.runtime.connectors import load_python_tools
from test_einvoice_connectors import (DIDOX, DIDOX_ENV, DIDOX_SIGN_IN, FAKTURA, FAKTURA_ENV, FAKTURA_TOKEN, MARKET, UZT, Fake,
                                      _didox_documents, _load, _no_secret)

WRITES = ("create", "update", "delete", "sign", "send", "reject", "add", "import", "recover", "give", "return", "cancel",
          "publish", "invite", "archive", "download", "watch", "hash", "auth", "prolongate", "with_contact")


@pytest.mark.parametrize("connector, reads_by_post", [("faktura", {"/Api/Document/GetDocumentsContent", "/Api/GetDocumentStatus"}),
                                                      ("didox", set()), ("hh", set())])
def test_each_lists_only_reads_of_its_official_api(monkeypatch, connector, reads_by_post):
    monkeypatch.setenv(f"{connector.upper()}_MODE", "real")
    g = next(iter(load_python_tools(connector, "tools.py", "real", MARKET).values())).__globals__
    listed = g["EXPLORE"]
    assert len({e["id"] for e in listed}) == len(listed) and callable(g["TOOLS"]["explore"])
    for e in listed:
        words = re.sub(r"\{\w+\}", "", e["path"]).lower().replace("archived", "")      # archived vacancies: a list to read
        assert not any(w in words for w in WRITES), e["path"]
        assert e["method"] == "GET" or (e["method"] == "POST" and e["path"] in reads_by_post), e
    ex.catalog(connector, listed)                         # well formed


# ------------------------------------------------------------------ Faktura.uz

def _faktura_explore_fake(token=None):
    def content(call):
        return {"Success": True, "Documents": [{"UniqueId": uid, "Content": json.dumps({"document": {"document_number": f"N-{uid}"}})}
                                               for uid in call["json"]["DocumentUniqueIds"]]}
    return Fake({
        ("POST", FAKTURA_TOKEN): token or {"access_token": "fk-token-1", "expires_in": 604799},
        ("GET", f"{FAKTURA}/Api/Document/GetDocuments"): {"documents": [{"uniqueId": "u1", "title": "Акт", "totalPrice": "5 000"}]},
        ("GET", f"{FAKTURA}/Api/Document/GetDetails/u1"): {"uniqueId": "u1", "status": 3},
        ("POST", f"{FAKTURA}/Api/Document/GetDocumentsContent"): content,
        ("GET", f"{FAKTURA}/Api/Company/GetCompanyBasicDetails"): {"name": "UN SAVDO MCHJ"},
        ("GET", f"{FAKTURA}/Api/Company/IsNdsPayer/305111222"): (200, True),
    })


def test_faktura_explore_reads_with_its_own_tin_and_sign_in(monkeypatch):
    fake = _faktura_explore_fake()
    faktura, g, slept = _load(monkeypatch, "faktura", fake, FAKTURA_ENV)
    listed = faktura["explore"]()
    assert {"documents", "document", "documents_content", "company", "vat_payer"} <= {e["id"] for e in listed["endpoints"]}
    assert fake.calls == []                                                  # the list is ours: no sign-in for it
    out = faktura["explore"]("documents", {"isInbox": "false", "types": 5, "invoiceDateFrom": "2026-09-01",
                                           "invoiceDateTo": "2026-09-30", "createdFrom": 1756666800000, "companyInn": "999999999", "limit": 5})
    assert out["data"]["documents"][0]["uniqueId"] == "u1" and out["endpoint"] == "documents"
    call, = fake.to(f"{FAKTURA}/Api/Document/GetDocuments")
    start = int(datetime(2026, 9, 1, tzinfo=UZT).timestamp() * 1000)
    end = int(datetime(2026, 10, 1, tzinfo=UZT).timestamp() * 1000) - 1           # a day as Faktura.uz's milliseconds
    assert call["method"] == "GET" and call["params"] == {"isInbox": "false", "types": 5, "invoiceDateFrom": start, "invoiceDateTo": end,
                                                          "createdFrom": 1756666800000, "companyInn": "302936161", "limit": 5}
    assert call["headers"]["Authorization"] == "Bearer fk-token-1"           # never another company's documents
    assert faktura["explore"]("document", {"id": "u1"})["data"] == {"uniqueId": "u1", "status": 3}
    assert fake.to(f"{FAKTURA}/Api/Document/GetDetails/u1")[0]["params"] == {"companyInn": "302936161"}
    content = faktura["explore"]("documents_content", {"ids": "u1, u2"})
    read, = fake.to(f"{FAKTURA}/Api/Document/GetDocumentsContent")
    assert read["method"] == "POST" and read["json"] == {"DocumentUniqueIds": ["u1", "u2"]}
    assert read["params"] == {"companyInn": "302936161", "isDeserialized": "true"}
    assert content["data"]["Documents"][1]["Content"] == {"document": {"document_number": "N-u2"}}   # JSON, not one long text
    faktura["explore"]("company", {})
    faktura["explore"]("company", {"companyInn": "305111222"})               # a counterparty can be looked up
    assert [c["params"]["companyInn"] for c in fake.to(f"{FAKTURA}/Api/Company/GetCompanyBasicDetails")] == ["302936161", "305111222"]
    assert faktura["explore"]("vat_payer", {"tin": "305111222"})["data"] is True
    assert len(fake.to(FAKTURA_TOKEN)) == 1 and slept == []                  # one sign-in, kept
    before = len(fake.calls)
    assert "no endpoint 'delete'" in faktura["explore"]("delete", {"id": "u1"})["error"]
    assert "error" in faktura["explore"]("document", {"id": "../Delete"})
    assert "at most 20" in faktura["explore"]("documents_content", {"ids": [f"u{i}" for i in range(21)]})["error"]
    assert "ids" in faktura["explore"]("documents_status", {})["error"]
    assert "error" in faktura["explore"]("documents", {"invoiceDateFrom": "2026-13-01"})
    assert len(fake.calls) == before                                         # nothing refused was sent


def test_faktura_explore_keeps_the_sign_in_rules_and_the_keys_out(monkeypatch):
    fake = _faktura_explore_fake(token=(400, {"error": "invalid_grant", "error_description": "The user name or password is incorrect."}))
    faktura, g, slept = _load(monkeypatch, "faktura", fake, FAKTURA_ENV)
    first = faktura["explore"]("documents", {"isInbox": "true"})
    assert "FAKTURA_PASSWORD" in first["error"] and _no_secret(first, "fk-pass-77", "client-secret-xyz")
    assert faktura["explore"]("documents", {})["error"] == first["error"] and faktura["list_invoices"]()["error"] == first["error"]
    assert len(fake.to(FAKTURA_TOKEN)) == 1 and not fake.to(f"{FAKTURA}/Api/Document/GetDocuments")   # not tried again for 10 min
    fake.routes[("POST", FAKTURA_TOKEN)] = {"access_token": "fk-token-2", "expires_in": 604799}
    fake.routes[("GET", f"{FAKTURA}/Api/Document/GetDocuments")] = (500, {"Message": "fk-pass-77 broke"})
    g["_refused"]["until"] = 0                                               # ten minutes later
    broken = faktura["explore"]("documents", {})
    assert "Faktura.uz answered 500" in broken["error"] and _no_secret(broken, "fk-pass-77")


def test_faktura_explore_needs_keys_and_never_reads_demo(monkeypatch):
    fake = Fake({})
    env = dict(FAKTURA_ENV, FAKTURA_CLIENT_SECRET="")
    faktura, g, slept = _load(monkeypatch, "faktura", fake, env)
    assert faktura["explore"]("documents", {})["needs"] == ["FAKTURA_CLIENT_SECRET"] and faktura["explore"]()["needs"]
    monkeypatch.setenv("FAKTURA_MODE", "mock")
    demo = load_python_tools("faktura", "tools.py", "mock", MARKET)["explore"]
    assert "demo mode" in demo()["error"] and "demo mode" in demo("documents", {})["error"] and fake.calls == []


# ------------------------------------------------------------------ Didox

def test_didox_explore_reads_with_the_same_user_token(monkeypatch):
    doc = "D" * 32
    fake = Fake({("POST", DIDOX_SIGN_IN): {"token": "tok-1"},
                 ("GET", f"{DIDOX}/v2/documents"): _didox_documents,
                 ("GET", f"{DIDOX}/v2/documents/statistics/all"): {"1": 90, "3": 12},
                 ("GET", f"{DIDOX}/v1/documents/{doc}"): {"data": {"json": {"facturano": "70"}, "toSign": "x"}},
                 ("GET", f"{DIDOX}/v1/profile/vatRegStatus/305111222"): {"status": "success", "vatRegStatus": 20},
                 ("GET", f"{DIDOX}/v1/measures/all"): (200, [{"id": 1, "name": "шт"}])})
    didox, g, slept = _load(monkeypatch, "didox", fake, DIDOX_ENV)
    assert {"documents", "document_counts", "document", "vat_status"} <= {e["id"] for e in didox["explore"]()["endpoints"]}
    assert fake.calls == []
    out = didox["explore"]("documents", {"owner": 1, "doctype": "002", "status": "1,4"})
    call, = fake.to(f"{DIDOX}/v2/documents")
    assert call["method"] == "GET" and call["params"] == {"owner": 1, "doctype": "002", "status": "1,4", "page": 1, "limit": 20}
    assert call["headers"]["user-key"] == "tok-1" and call["headers"]["Partner-Authorization"] == "partner-tok-123"
    assert out["data"]["data"][0]["name"] == "500"
    assert didox["explore"]("document_counts", {"owner": 0})["data"] == {"1": 90, "3": 12}
    assert didox["explore"]("document", {"id": doc, "owner": 1})["data"]["data"]["json"] == {"facturano": "70"}
    assert fake.to(f"{DIDOX}/v1/documents/{doc}")[0]["params"] == {"owner": 1}
    assert didox["explore"]("vat_status", {"tin": "305111222", "isSeller": "true"})["data"]["vatRegStatus"] == 20
    assert didox["explore"]("measures")["data"] == {"data": [{"id": 1, "name": "шт"}]}
    assert len(fake.to(DIDOX_SIGN_IN)) == 1                                  # one sign-in, the token kept
    before = len(fake.calls)
    assert "must be one of: ru, uz" in didox["explore"]("document_benefits", {"id": doc, "lang": "en"})["error"]
    assert "error" in didox["explore"]("document", {"id": f"{doc}/sign"})
    assert "no endpoint 'sign'" in didox["explore"]("sign", {"id": doc})["error"]
    assert len(fake.calls) == before


@pytest.mark.parametrize("first", ["explore", "list_invoices"])
def test_didox_explore_never_tries_a_refused_password_again(monkeypatch, first):
    fake = Fake({("POST", DIDOX_SIGN_IN): (422, "Incorrect login"), ("GET", f"{DIDOX}/v2/documents"): _didox_documents})
    didox, g, slept = _load(monkeypatch, "didox", fake, DIDOX_ENV)
    refused = didox["explore"]("documents", {}) if first == "explore" else didox["list_invoices"]()
    assert "DIDOX_PASSWORD" in refused["error"] and _no_secret(refused, "pa$$word-9", "partner-tok-123")
    for _ in range(5):                                                       # the agent explores again and again
        assert didox["explore"]("documents", {"owner": 0})["error"] == refused["error"]
        assert didox["explore"]("document_counts", {})["error"] == refused["error"]
    assert "endpoints" in didox["explore"]()                                 # the list needs no sign-in
    assert len(fake.to(DIDOX_SIGN_IN)) == 1 and slept == [] and not fake.to(f"{DIDOX}/v2/documents")
    monkeypatch.setenv("DIDOX_PASSWORD", "the-right-one")                     # the owner saves the right password
    fake.routes[("POST", DIDOX_SIGN_IN)] = {"token": "tok-2"}
    assert didox["explore"]("documents", {"owner": 0, "doctype": "002"})["data"]["total"] == 101 and len(fake.to(DIDOX_SIGN_IN)) == 2


def test_didox_explore_locked_or_silent_sign_ins_wait_too(monkeypatch):
    fake = Fake({("POST", DIDOX_SIGN_IN): (423, {"message": "Пользователь заблокирован"})})
    didox, g, slept = _load(monkeypatch, "didox", fake, DIDOX_ENV)
    assert "locked" in didox["explore"]("documents", {})["error"] and "locked" in didox["explore"]("profile", {})["error"]
    assert len(fake.to(DIDOX_SIGN_IN)) == 1
    fake2 = Fake({("POST", DIDOX_SIGN_IN): httpx.ConnectError("down")})
    didox, g, slept = _load(monkeypatch, "didox", fake2, DIDOX_ENV)
    assert "did not answer" in didox["explore"]("documents", {})["error"]
    assert "next one is tried in 10 min" in didox["explore"]("documents", {})["error"] and len(fake2.to(DIDOX_SIGN_IN)) == 1


def test_didox_explore_needs_keys_and_never_reads_demo(monkeypatch):
    fake = Fake({})
    didox, g, slept = _load(monkeypatch, "didox", fake, dict(DIDOX_ENV, DIDOX_PASSWORD=""))
    assert didox["explore"]("documents", {})["needs"] == ["DIDOX_PASSWORD"]
    monkeypatch.setenv("DIDOX_PASSWORD", "x-pass")
    monkeypatch.setenv("COMPANY_TIN", "30293616")                             # not a TIN: no sign-in at all
    assert "COMPANY_TIN" in didox["explore"]("documents", {})["error"] and fake.calls == []
    monkeypatch.setenv("DIDOX_MODE", "mock")
    assert "demo mode" in load_python_tools("didox", "tools.py", "mock", MARKET)["explore"]("documents", {})["error"]


# ------------------------------------------------------------------ hh.uz

class HHFake:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": dict(params or {}), "headers": dict(headers or {})})
        answer = self.routes[url]
        if isinstance(answer, Exception):
            raise answer
        code, body = answer if isinstance(answer, tuple) else (200, answer)
        return httpx.Response(code, json=body)


def _hh(monkeypatch, fake, token="hh-token-42"):
    monkeypatch.setenv("HH_MODE", "real")
    if token:
        monkeypatch.setenv("HH_TOKEN", token)
    else:
        monkeypatch.delenv("HH_TOKEN", raising=False)
    monkeypatch.setattr(httpx, "get", fake.get)
    return load_python_tools("hh", "tools.py", "real", MARKET)


def test_hh_explore_reads_the_official_api_on_hh_uz(monkeypatch):
    api = "https://api.hh.ru"
    fake = HHFake({f"{api}/vacancies": {"found": 1, "items": [{"id": "9", "name": "Oshpaz"}]},
                   f"{api}/employers/123/vacancies/active": {"found": 2, "items": [{"id": "1"}, {"id": "2"}]},
                   f"{api}/negotiations/response": {"items": [{"id": "n1", "state": {"id": "response"}}]},
                   f"{api}/resumes/abc": (403, {"errors": [{"type": "forbidden", "value": "paid_access"}]}),
                   f"{api}/vacancies/9/stats": (404, {"description": "vacancy unknown to hh-token-42"}),
                   f"{api}/areas/97": httpx.ConnectError("down")})
    hh = _hh(monkeypatch, fake)
    listed = hh["explore"]()
    assert {"vacancies", "vacancy", "our_vacancies", "responses", "resumes", "resume", "areas"} <= {e["id"] for e in listed["endpoints"]}
    assert fake.calls == []
    out = hh["explore"]("vacancies", {"text": "oshpaz", "area": "2759", "per_page": 5, "host": "hh.ru"})
    assert out["data"]["items"][0]["name"] == "Oshpaz"
    call = fake.calls[-1]
    assert call["url"] == f"{api}/vacancies" and call["params"] == {"text": "oshpaz", "area": "2759", "per_page": 5, "host": "hh.uz"}
    assert call["headers"]["Authorization"] == "Bearer hh-token-42" and call["headers"]["HH-User-Agent"]
    assert hh["explore"]("our_vacancies", {"employer_id": "123", "per_page": 20})["data"]["found"] == 2
    assert fake.calls[-1]["url"] == f"{api}/employers/123/vacancies/active"
    assert hh["explore"]("responses", {"collection": "response", "vacancy_id": "9"})["data"]["items"][0]["id"] == "n1"
    assert fake.calls[-1]["params"] == {"vacancy_id": "9", "host": "hh.uz"}
    denied = hh["explore"]("resume", {"resume_id": "abc"})
    assert denied["needs_access"] and "forbidden:paid_access" in denied["error"]
    missing = hh["explore"]("vacancy_stats", {"vacancy_id": "9"})
    assert "hh answered 404" in missing["error"] and _no_secret(missing, "hh-token-42")
    assert "did not answer" in hh["explore"]("areas", {"area_id": "97"})["error"]
    before = len(fake.calls)
    assert "spends one of the company's paid contacts" in hh["explore"]("resume", {"resume_id": "abc", "with_contact": "x1"})["error"]
    assert "mark a response as read" in hh["explore"]("resume", {"resume_id": "abc", "topic_id": "n1"})["error"]
    assert "no endpoint 'invite'" in hh["explore"]("invite", {})["error"]
    assert "error" in hh["explore"]("vacancy", {"vacancy_id": "9?x=1"}) and "needs employer_id" in hh["explore"]("our_vacancies", {})["error"]
    assert len(fake.calls) == before                                         # nothing refused was sent


def test_hh_explore_needs_the_token_and_never_reads_demo(monkeypatch):
    fake = HHFake({})
    hh = _hh(monkeypatch, fake, token=None)
    assert hh["explore"]("vacancies", {"text": "x"})["needs"] == ["HH_TOKEN"] and hh["explore"]()["needs"] == ["HH_TOKEN"]
    monkeypatch.setenv("HH_MODE", "mock")
    demo = load_python_tools("hh", "tools.py", "mock", MARKET)["explore"]
    assert "demo mode" in demo("vacancies", {"text": "x"})["error"] and fake.calls == []
