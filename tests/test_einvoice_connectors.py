"""The e-invoice connectors (Didox, Faktura.uz) against fake APIs: their sign-ins (kept, and Didox's never retried with a
refused password: Didox locks the account), paging, the company's dates, and answers that fit the einvoice contract.
No real key is needed; a real account is checked with ./bin/agentco check didox|faktura --real."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from agentco import contracts
from agentco.runtime.clock import company_date
from agentco.runtime.connectors import load_python_tools

MARKET = Path(__file__).resolve().parent.parent / "marketplace"
DIDOX = "https://api-partners.didox.uz"
DIDOX_SIGN_IN = f"{DIDOX}/v1/auth/302936161/password/ru"
FAKTURA = "https://api.faktura.uz"
FAKTURA_TOKEN = "https://account.faktura.uz/token"
UZT = timezone(timedelta(hours=5))


class Fake:
    """A stand-in for a vendor API: answers by (method, full URL); an answer may be a function of the call, a list used in
    order, an exception to raise, or (status, body)."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def request(self, method, url, params=None, json=None, data=None, headers=None, timeout=None):
        call = {"method": method, "url": url, "params": dict(params or {}), "json": json, "data": data, "headers": dict(headers or {})}
        self.calls.append(call)
        answer = self.routes[(method, url)]
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if callable(answer):
            answer = answer(call)
        if isinstance(answer, Exception):
            raise answer
        code, body = answer if isinstance(answer, tuple) else (200, answer)
        return httpx.Response(code, text=body) if isinstance(body, str) else httpx.Response(code, json=body)

    def to(self, url):
        return [c for c in self.calls if c["url"] == url]


def _globals(tools):
    return next(iter(tools.values())).__globals__


def _load(monkeypatch, connector, fake, env):
    monkeypatch.setenv(f"{connector.upper()}_MODE", "real")          # restored after the test
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    monkeypatch.delenv("DIDOX_API_URL", raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(httpx, "request", fake.request)
    tools = load_python_tools(connector, "tools.py", "real", MARKET)
    slept = []
    monkeypatch.setattr(_globals(tools)["time"], "sleep", slept.append)
    return tools, _globals(tools), slept


def _no_secret(answer, *secrets):
    text = json.dumps(answer, ensure_ascii=False)
    return all(s not in text for s in secrets)


# ------------------------------------------------------------------ Didox

SEPTEMBER = {"date_from": "2026-09-01", "date_to": "2026-09-30"}
DIDOX_ENV = {"DIDOX_PARTNER_TOKEN": "partner-tok-123", "COMPANY_TIN": "302936161", "DIDOX_PASSWORD": "pa$$word-9"}


def _didox_row(n, status=3, doctype="002", day="2026-09-30"):
    return {"pid": n, "doc_id": f"D{n:030d}", "name": str(n), "doc_date": day, "doc_status": status, "doctype": doctype,
            "owner": 0, "partnerTin": "305111222", "partnerCompany": "\"UN SAVDO\" MCHJ", "total_sum": 7,
            "total_delivery_sum": 1000.4, "total_vat_sum": 120.5, "total_delivery_sum_with_vat": 1120.5}


def _didox_documents(call):
    p = call["params"]
    if p["doctype"] != "002":
        return {"data": [], "total": 0, "next_page_url": None}
    if p["owner"] == 0:                                   # incoming: 101 invoices on two pages
        rows = [_didox_row(n) for n in range(100)] if p["page"] == 1 else [_didox_row(100)]
        return {"data": rows, "total": 101, "next_page_url": "…" if p["page"] == 1 else None}
    return {"data": [_didox_row(500, status=1), _didox_row(501, status=4), _didox_row(502, status=3, day="2026-08-01")],
            "total": 3, "next_page_url": None}            # outgoing; the last one is outside the dates asked


def test_didox_signs_in_once_pages_and_answers_the_contract(monkeypatch):
    fake = Fake({("POST", DIDOX_SIGN_IN): {"token": "f2782e75-c37b-4b17-bdb9-b53de8b29b89", "taxId": "302936161"},
                 ("GET", f"{DIDOX}/v2/documents"): [(429, {"message": "slow down"}), _didox_documents]})
    didox, g, slept = _load(monkeypatch, "didox", fake, DIDOX_ENV)
    answer = didox["list_invoices"](date_from="2026-09-01", date_to="2026-09-30")
    assert contracts.check_answer("einvoice", "list_invoices", answer) == []
    sign_in, = fake.to(DIDOX_SIGN_IN)
    assert sign_in["json"] == {"password": "pa$$word-9"} and sign_in["headers"]["Partner-Authorization"] == "partner-tok-123"
    reads = fake.to(f"{DIDOX}/v2/documents")
    assert slept == [1] and reads[0]["params"] == reads[1]["params"]            # a 429 on a read: a pause, then again
    assert all(c["headers"]["user-key"] == "f2782e75-c37b-4b17-bdb9-b53de8b29b89" and
               c["headers"]["Partner-Authorization"] == "partner-tok-123" for c in reads)
    first = reads[1]["params"]
    assert first == {"owner": 0, "doctype": "002", "docDateFromCreated": "2026-09-01", "docDateToCreated": "2026-09-30",
                     "page": 1, "limit": 100}
    assert [(c["params"]["owner"], c["params"]["doctype"], c["params"]["page"]) for c in reads[2:]] == [
        (0, "002", 2), (0, "008", 1), (0, "023", 1), (1, "002", 1), (1, "008", 1), (1, "023", 1)]
    assert len(answer["invoices"]) == 103 and answer["complete"] is True
    inv = next(i for i in answer["invoices"] if i["number"] == "7")
    assert inv == {"id": f"D{7:030d}", "number": "7", "date": "2026-09-30", "direction": "incoming",
                   "counterparty": "\"UN SAVDO\" MCHJ", "tin": "305111222", "amount": 1121, "vat": 121,  # whole sums
                   "status": "signed", "status_detail": "signed"}
    out = {i["number"]: (i["direction"], i["status"], i["status_detail"]) for i in answer["invoices"] if i["direction"] == "outgoing"}
    assert out == {"500": ("outgoing", "sent", "waiting for the partner's signature"), "501": ("outgoing", "rejected", "rejected")}
    assert answer["totals"] == {"incoming": {"signed": {"count": 101, "amount": 101 * 1121, "vat": 101 * 121}},
                                "outgoing": {"sent": {"count": 1, "amount": 1121, "vat": 121},
                                             "rejected": {"count": 1, "amount": 1121, "vat": 121}}}
    again = didox["list_invoices"](direction="outgoing")                         # the token is kept: no second sign-in
    assert len(fake.to(DIDOX_SIGN_IN)) == 1 and {i["direction"] for i in again["invoices"]} <= {"outgoing"}
    last = fake.to(f"{DIDOX}/v2/documents")[-1]["params"]
    today = company_date()                                                       # the last 30 days, in the company's time
    assert (last["docDateFromCreated"], last["docDateToCreated"]) == ((today - timedelta(days=29)).isoformat(), today.isoformat())
    assert didox["list_invoices"](direction="sideways")["error"] and didox["list_invoices"](date_from="30.09.2026")["error"]


def test_didox_never_tries_a_refused_password_again(monkeypatch):
    fake = Fake({("POST", DIDOX_SIGN_IN): (422, "Incorrect login"), ("GET", f"{DIDOX}/v2/documents"): _didox_documents})
    didox, g, slept = _load(monkeypatch, "didox", fake, DIDOX_ENV)
    first = didox["list_invoices"]()
    assert "DIDOX_PASSWORD" in first["error"] and "Incorrect login" in first["error"]
    assert _no_secret(first, "pa$$word-9", "partner-tok-123")
    for _ in range(5):                                                           # the agent asks again and again
        assert didox["list_invoices"]()["error"] == first["error"]
    assert len(fake.to(DIDOX_SIGN_IN)) == 1 and slept == [] and not fake.to(f"{DIDOX}/v2/documents")
    monkeypatch.setenv("DIDOX_PASSWORD", "the-right-one")                         # the owner saves the right password
    fake.routes[("POST", DIDOX_SIGN_IN)] = {"token": "tok-2"}
    assert len(didox["list_invoices"](**SEPTEMBER)["invoices"]) == 103
    assert len(fake.to(DIDOX_SIGN_IN)) == 2 and fake.to(DIDOX_SIGN_IN)[-1]["json"] == {"password": "the-right-one"}


@pytest.mark.parametrize("answer, said", [
    ((423, {"message": "Пользователь заблокирован. Обратитесь в техподдержку"}), "locked"),
    ((429, {"message": "Слишком много попыток. Попробуйте через 9 минут. 10 секунд"}), "too many sign-ins"),
    ((422, "User not registered"), "COMPANY_TIN"),
    ((401, {"message": "bad partner"}), "DIDOX_PARTNER_TOKEN"),
])
def test_didox_a_locked_or_limited_sign_in_is_not_retried_either(monkeypatch, answer, said):
    fake = Fake({("POST", DIDOX_SIGN_IN): answer})
    didox, g, slept = _load(monkeypatch, "didox", fake, DIDOX_ENV)
    assert said in didox["list_invoices"]()["error"] and said in didox["list_invoices"]()["error"]
    assert len(fake.to(DIDOX_SIGN_IN)) == 1 and slept == []


def test_didox_a_sign_in_without_an_answer_waits_ten_minutes(monkeypatch):
    fake = Fake({("POST", DIDOX_SIGN_IN): [httpx.ConnectError("down"), {"token": "tok-3"}],
                 ("GET", f"{DIDOX}/v2/documents"): _didox_documents})
    didox, g, slept = _load(monkeypatch, "didox", fake, DIDOX_ENV)
    assert "did not answer" in didox["list_invoices"]()["error"]
    assert "next one is tried in 10 min" in didox["list_invoices"]()["error"] and len(fake.to(DIDOX_SIGN_IN)) == 1
    g["_silent"]["until"] = 0                                                     # ten minutes later
    assert didox["list_invoices"](**SEPTEMBER)["invoices"] and len(fake.to(DIDOX_SIGN_IN)) == 2


def test_didox_an_expired_token_signs_in_once_more_never_in_a_loop(monkeypatch):
    fake = Fake({("POST", DIDOX_SIGN_IN): [{"token": "tok-a"}, {"token": "tok-b"}],
                 ("GET", f"{DIDOX}/v2/documents"): _didox_documents})
    didox, g, slept = _load(monkeypatch, "didox", fake, DIDOX_ENV)
    assert didox["list_invoices"](direction="outgoing", **SEPTEMBER)["invoices"]
    g["_session"]["since"] -= 3600                                               # an hour later Didox ends the token early
    fake.routes[("GET", f"{DIDOX}/v2/documents")] = [(401, {"message": "Unauthorized"}), _didox_documents]
    assert didox["list_invoices"](direction="outgoing", **SEPTEMBER)["invoices"]
    assert len(fake.to(DIDOX_SIGN_IN)) == 2 and fake.to(f"{DIDOX}/v2/documents")[-1]["headers"]["user-key"] == "tok-b"
    fake.routes[("GET", f"{DIDOX}/v2/documents")] = (401, {"message": "Unauthorized"})   # a fresh token refused too
    assert "Didox answered 401" in didox["list_invoices"](direction="outgoing")["error"]
    assert len(fake.to(DIDOX_SIGN_IN)) == 2


def test_didox_needs_its_keys_and_a_real_tin_before_any_sign_in(monkeypatch):
    fake = Fake({})
    didox, g, slept = _load(monkeypatch, "didox", fake, dict(DIDOX_ENV, COMPANY_TIN="30293616"))
    assert "COMPANY_TIN" in didox["list_invoices"]()["error"] and fake.calls == []
    monkeypatch.delenv("DIDOX_PASSWORD")
    assert didox["list_invoices"]()["needs"] == ["DIDOX_PASSWORD"]
    monkeypatch.setenv("DIDOX_API_URL", "https://testapi3.didox.uz/")
    monkeypatch.setenv("DIDOX_PASSWORD", "x-pass")
    monkeypatch.setenv("COMPANY_TIN", "302936161")
    fake.routes[("POST", "https://testapi3.didox.uz/v1/auth/302936161/password/ru")] = {"token": "t"}
    fake.routes[("GET", "https://testapi3.didox.uz/v2/documents")] = {"data": [], "total": 0}
    assert didox["list_invoices"]() == {"date_from": (company_date() - timedelta(days=29)).isoformat(),
                                        "date_to": company_date().isoformat(), "invoices": [],
                                        "totals": {"incoming": {}, "outgoing": {}}, "complete": True}


# ------------------------------------------------------------------ Faktura.uz

FAKTURA_ENV = {"FAKTURA_LOGIN": "ai-user", "FAKTURA_PASSWORD": "fk-pass-77", "FAKTURA_CLIENT_ID": "client-1",
               "FAKTURA_CLIENT_SECRET": "client-secret-xyz", "COMPANY_TIN": "302936161"}
LATE = int(datetime(2026, 9, 29, 20, 30, tzinfo=timezone.utc).timestamp())       # 30.09 01:30 in Tashkent


def _faktura_row(n, incoming=True, status=3):
    us, them = {"inn": "302936161", "name": "Biz MCHJ"}, {"inn": "305111222", "name": "UN SAVDO MCHJ"}
    return {"uniqueId": f"u{n}", "title": "Счёт-фактура", "fileName": f"f{n}.xml", "totalPrice": "1 120 000,50",
            "createdDateTime": LATE * 1000 if n == 4 else LATE, "status": status, "contractor": us if incoming else them,
            "ownerMember": them if incoming else us, "contractorMember": us if incoming else them}


def _faktura_documents(call):
    p = call["params"]
    if p["isInbox"] == "true":
        rows = [_faktura_row(1), _faktura_row(2, status=1)] if p["skip"] == 0 else [_faktura_row(3, status=9)]
    else:
        rows = [_faktura_row(4, incoming=False, status=4)]
    return {"documents": rows}


def _faktura_content(call):
    docs = []
    for uid in call["json"]["DocumentUniqueIds"]:
        if uid == "u2":                                   # content that is not JSON: the list's own values stay
            docs.append({"UniqueId": uid, "Content": "<invoice/>"})
            continue
        content = {"invoice": {"document": {"document_number": f"N-{uid}", "document_date": "28.09.2026",
                                            "column_summary_values": {"column_subtotal_with_taxes_total": "1120000.50",
                                                                      "column_subtotal_with_taxes_total_uzs": "",
                                                                      "column_vat_value": "120000.49"}}}}
        docs.append({"UniqueId": uid, "Content": json.dumps(content, ensure_ascii=False)})
    return {"Success": True, "Documents": docs}


def _faktura_fake(token=None):
    return Fake({
        ("POST", FAKTURA_TOKEN): token or {"access_token": "fk-token-1", "token_type": "bearer", "expires_in": 604799},
        ("GET", f"{FAKTURA}/Api/Document/GetDocumentTypes"): (200, [{"id": 1, "code": "Contract"}, {"id": 5, "code": "Invoice", "description": "Счёт-фактура"}]),
        ("GET", f"{FAKTURA}/Api/Document/GetDocumentStatuses"): (200, [   # fixtures: the docs do not list Faktura.uz's own names
            {"id": 1, "code": "WaitingForContractor", "description": "Ожидает подписи контрагента"},
            {"id": 3, "code": "ContractorSigned", "description": "Подписан контрагентом"},
            {"id": 4, "code": "ContractorRejected", "description": "Отклонён контрагентом"},
            {"id": 9, "code": "Special", "description": "Особый"}]),
        ("GET", f"{FAKTURA}/Api/Document/GetDocuments"): _faktura_documents,
        ("POST", f"{FAKTURA}/Api/Document/GetDocumentsContent"): _faktura_content,
    })


def test_faktura_signs_in_pages_reads_content_and_answers_the_contract(monkeypatch):
    fake = _faktura_fake()
    faktura, g, slept = _load(monkeypatch, "faktura", fake, FAKTURA_ENV)
    assert g["PAGE"] == 500
    monkeypatch.setitem(g, "PAGE", 2)
    monkeypatch.setitem(g, "CONTENT_BATCH", 2)
    monkeypatch.setitem(g, "MAX_CONTENT", 3)
    answer = faktura["list_invoices"](date_from="2026-09-01", date_to="2026-09-30")
    assert contracts.check_answer("einvoice", "list_invoices", answer) == []
    token, = fake.to(FAKTURA_TOKEN)
    assert token["data"] == {"grant_type": "password", "username": "ai-user", "password": "fk-pass-77",
                             "client_id": "client-1", "client_secret": "client-secret-xyz"}
    lists = fake.to(f"{FAKTURA}/Api/Document/GetDocuments")
    start = int(datetime(2026, 9, 1, tzinfo=UZT).timestamp() * 1000)
    end = int(datetime(2026, 10, 1, tzinfo=UZT).timestamp() * 1000) - 1          # milliseconds, GMT+05:00, the whole 30th
    assert lists[0]["params"] == {"companyInn": "302936161", "isInbox": "true", "types": 5, "invoiceDateFrom": start,
                                  "invoiceDateTo": end, "limit": 2, "skip": 0}
    assert [(c["params"]["isInbox"], c["params"]["skip"]) for c in lists] == [("true", 0), ("true", 2), ("false", 0)]
    assert all(c["headers"]["Authorization"] == "Bearer fk-token-1" for c in fake.calls[1:])
    reads = fake.to(f"{FAKTURA}/Api/Document/GetDocumentsContent")
    assert [c["json"]["DocumentUniqueIds"] for c in reads] == [["u1", "u2"], ["u3"]]
    assert reads[0]["params"] == {"companyInn": "302936161", "isDeserialized": "true"}
    by_id = {i["id"]: i for i in answer["invoices"]}
    assert by_id["u1"] == {"id": "u1", "number": "N-u1", "date": "2026-09-28", "direction": "incoming",
                           "counterparty": "UN SAVDO MCHJ", "tin": "305111222", "amount": 1120001, "vat": 120000,
                           "status": "signed", "status_detail": "Подписан контрагентом", "title": "Счёт-фактура"}
    assert (by_id["u2"]["number"], by_id["u2"]["vat"], by_id["u2"]["date"], by_id["u2"]["status"]) == (None, None, "2026-09-30", "sent")
    assert by_id["u3"]["status"] == "особый" and by_id["u3"]["status_detail"] == "Особый"       # an unknown name as it is
    out = by_id["u4"]                                     # past MAX_CONTENT: the list's own values; the date in Tashkent time
    assert (out["direction"], out["counterparty"], out["status"], out["number"], out["date"]) == (
        "outgoing", "UN SAVDO MCHJ", "rejected", None, "2026-09-30")
    assert answer["number_and_vat"] == "read for the first 3 invoices only" and answer["complete"] is True
    assert answer["totals"]["incoming"]["signed"] == {"count": 1, "amount": 1120001, "vat": 120000}
    faktura["list_invoices"](direction="incoming")                               # kept: no new token, types or statuses
    assert len(fake.to(FAKTURA_TOKEN)) == 1 and len(fake.to(f"{FAKTURA}/Api/Document/GetDocumentTypes")) == 1
    assert len(fake.to(f"{FAKTURA}/Api/Document/GetDocumentStatuses")) == 1
    assert slept == []


def test_faktura_a_refused_sign_in_waits_and_never_shows_the_keys(monkeypatch):
    fake = _faktura_fake(token=(400, {"error": "invalid_grant", "error_description": "The user name or password is incorrect."}))
    faktura, g, slept = _load(monkeypatch, "faktura", fake, FAKTURA_ENV)
    first = faktura["list_invoices"]()
    assert "FAKTURA_PASSWORD" in first["error"] and "incorrect" in first["error"]
    assert _no_secret(first, "fk-pass-77", "client-secret-xyz")
    assert faktura["list_invoices"]()["error"] == first["error"] and len(fake.to(FAKTURA_TOKEN)) == 1
    monkeypatch.setenv("FAKTURA_PASSWORD", "fixed")                               # new keys: tried at once
    fake.routes[("POST", FAKTURA_TOKEN)] = {"access_token": "fk-token-2", "expires_in": 604799}
    assert "invoices" in faktura["list_invoices"]() and len(fake.to(FAKTURA_TOKEN)) == 2


def test_faktura_an_expired_token_is_renewed_once_and_content_failures_keep_the_list(monkeypatch):
    fake = _faktura_fake(token=[{"access_token": "old", "expires_in": 604799}, {"access_token": "new", "expires_in": 604799}])
    faktura, g, slept = _load(monkeypatch, "faktura", fake, FAKTURA_ENV)
    assert faktura["list_invoices"](direction="outgoing", **SEPTEMBER)["invoices"]
    g["_session"]["since"] -= 3600
    fake.routes[("GET", f"{FAKTURA}/Api/Document/GetDocuments")] = [(401, {"Message": "Authorization has been denied"}), _faktura_documents]
    fake.routes[("POST", f"{FAKTURA}/Api/Document/GetDocumentsContent")] = httpx.ReadTimeout("slow")
    answer = faktura["list_invoices"](direction="outgoing", **SEPTEMBER)
    assert len(fake.to(FAKTURA_TOKEN)) == 2 and fake.to(f"{FAKTURA}/Api/Document/GetDocuments")[-1]["headers"]["Authorization"] == "Bearer new"
    inv, = answer["invoices"]
    assert (inv["number"], inv["vat"], inv["amount"]) == (None, None, 1120001) and "not given" in answer["number_and_vat"]
    fake.routes[("GET", f"{FAKTURA}/Api/Document/GetDocuments")] = (401, {"Message": "Authorization has been denied"})
    assert "COMPANY_TIN" in faktura["list_invoices"]()["error"] and len(fake.to(FAKTURA_TOKEN)) == 2   # no loop


def test_faktura_needs_its_keys_and_the_company_tin(monkeypatch):
    fake = Fake({})
    env = dict(FAKTURA_ENV)
    env.pop("COMPANY_TIN")
    monkeypatch.delenv("COMPANY_TIN", raising=False)
    faktura, g, slept = _load(monkeypatch, "faktura", fake, env)
    assert faktura["list_invoices"]()["needs"] == ["COMPANY_TIN"] and fake.calls == []


@pytest.mark.parametrize("connector", ["didox", "faktura"])
def test_demo_answers_are_marked_and_fit_the_contract(monkeypatch, connector):
    monkeypatch.setenv(f"{connector.upper()}_MODE", "mock")
    answer = load_python_tools(connector, "tools.py", "mock", MARKET)["list_invoices"]()
    assert answer["demo"] is True and contracts.check_answer("einvoice", "list_invoices", answer) == []
