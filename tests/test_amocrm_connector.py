"""The amoCRM connector's real mode against a fake amoCRM (API v4, as its official docs describe it): deals, pipelines
and contacts mapped to the crm contract, every page read, calls paced under 7 a second, a 429 waited out, the
company's days (not UTC) sent as Unix time, and errors that never carry the token."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
import pytest

from agentco import contracts
from agentco.runtime.connectors import load_python_tools

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
BASE = "https://shop.amocrm.ru/api/v4"
TOKEN = "amo-secret-token"
TASHKENT = ZoneInfo("Asia/Tashkent")


def ts(text: str) -> int:
    """A Tashkent wall-clock time as Unix seconds."""
    return int(datetime.fromisoformat(text).replace(tzinfo=TASHKENT).timestamp())


def lead(id, pipeline, status, created, price=0, resp=5, closed=None, **more):
    return {"id": id, "name": f"Deal {id}", "price": price, "responsible_user_id": resp, "pipeline_id": pipeline,
            "status_id": status, "created_at": ts(created), "closed_at": ts(closed) if closed else None,
            "is_deleted": False, **more}


def stage(id, name, sort, type=0):
    return {"id": id, "name": name, "sort": sort, "type": type, "is_editable": id not in (142, 143), "color": "#fff"}


PIPELINES = [
    {"id": 100, "name": "Sotuv", "sort": 1, "is_main": True, "is_archive": False, "_embedded": {"statuses": [
        stage(143, "Закрыто и не реализовано", 11000), stage(1001, "Неразобранное", 10, type=1),
        stage(1002, "Переговоры", 20), stage(1003, "Счёт выставлен", 30), stage(142, "Успешно реализовано", 10000)]}},
    {"id": 200, "name": "Opt", "sort": 2, "is_main": False, "is_archive": False, "_embedded": {"statuses": [
        stage(2001, "Yangi", 10), stage(142, "Успешно реализовано", 10000), stage(143, "Закрыто и не реализовано", 11000)]}},
    {"id": 300, "name": "Eski", "sort": 3, "is_main": False, "is_archive": True, "_embedded": {"statuses": [
        stage(3001, "Old", 10), stage(142, "Успешно реализовано", 10000), stage(143, "Закрыто и не реализовано", 11000)]}},
]

LEADS = (
    [lead(i, 100, 1002, "2026-10-01T10:00", price=1000) for i in range(1, 256)]              # 255: two pages
    + [lead(300, 100, 142, "2026-09-20T12:00", price=5_000_000, resp=6, closed="2026-10-02T18:00"),
       lead(301, 100, 143, "2026-10-02T23:30", price=0, resp=6, closed="2026-10-03T09:00"),  # 18:30 UTC: still the 2nd here
       lead(302, 200, 2001, "2026-10-02T00:10", price=2_500_000, resp=6),                    # 19:10 UTC on the 1st
       lead(303, 100, 1003, "2026-09-30T23:59", price=900),                                   # the day before, here
       lead(304, 100, 1003, "2026-10-01T04:00", price=700),                                   # 23:00 UTC on Sept 30
       lead(305, 100, 1002, "2026-10-01T11:00", price=10 ** 9, is_deleted=True),
       lead(306, 200, 142, "2026-08-01T10:00", price=1_200_000, resp=6, closed="2026-10-03T01:00")]   # 20:00 UTC on the 2nd
)

CONTACTS = [
    {"id": 11, "name": "Aziz Karimov", "custom_fields_values": [
        {"field_code": "EMAIL", "values": [{"value": "aziz@example.com"}]},
        {"field_code": "PHONE", "field_type": "multitext", "values": [{"value": "+998 90 123-45-67", "enum_code": "WORK"}]}],
     "_embedded": {"tags": [{"id": 1, "name": "vip"}], "leads": [{"id": 300}, {"id": 302}, {"id": 9999}]}},
    {"id": 12, "name": "Malika", "custom_fields_values": None, "_embedded": {"tags": [], "leads": []}},
    {"id": 13, "name": "Ivan Petrov", "custom_fields_values": [{"field_code": "PHONE", "values": [{"value": "8 (912) 345-67-89"}]}],
     "_embedded": {"tags": [{"id": 2, "name": "opt"}, {"id": 3, "name": "moskva"}], "leads": [{"id": 301}, {"id": 306}]}},
]

FIELDS = (                                       # a lead card's fields as amoCRM lists them: 50 a page at most
    [{"id": 9001, "name": "utm_referrer", "type": "tracking_data", "sort": 1, "enums": None},
     {"id": 9002, "name": "Юз тури", "type": "multiselect", "sort": 30, "enums": [
         {"id": 3, "value": "аралаш", "sort": 3}, {"id": 1, "value": "ёғли", "sort": 1}, {"id": 2, "value": "қуруқ", "sort": 2}]},
     {"id": 9003, "name": "Вилояти", "type": "select", "sort": 20, "enums": [
         {"id": 7, "value": "Тошкент шахар", "sort": 1}, {"id": 8, "value": "Самарқанд вилояти", "sort": 2}]},
     {"id": 9004, "name": "Изох", "type": "textarea", "sort": 40, "enums": None},
     {"id": 9005, "name": "Meta Ads ID объявления", "type": "tracking_data", "sort": 50}]
    + [{"id": 2000000 + i, "name": f"Maydon {i}", "type": "text", "sort": 100 + i} for i in range(50)])


class Clock:
    """time.monotonic and time.sleep for the connector: sleeping moves the clock, nothing really waits."""

    def __init__(self):
        self.now, self.slept = 5000.0, []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


class FakeAmo:
    """amoCRM API v4 as its docs describe it: _embedded lists, limit/page, filters, 204 when a page is empty."""

    def __init__(self, clock, base=BASE, users_forbidden=False):
        self.clock, self.base, self.calls, self.queue = clock, base, [], {}
        self.users_forbidden = users_forbidden

    def request(self, method, url, params=None, json=None, headers=None, timeout=None):
        assert method == "GET" and url.startswith(self.base), url        # only reads, only at the account's address
        path, p = url[len(self.base):], dict(params or {})
        self.calls.append({"path": path, "params": p, "headers": dict(headers or {}), "at": self.clock.now})
        if self.queue.get(path):
            code, body = self.queue[path].pop(0)
            return httpx.Response(code, json=body)
        if path == "/leads/pipelines":
            return httpx.Response(200, json={"_total_items": len(PIPELINES), "_embedded": {"pipelines": PIPELINES}})
        if path == "/account":
            return httpx.Response(200, json={"id": 1, "name": "Shop", "subdomain": "shop", "currency": "UZS", "currency_symbol": "сўм"})
        if path == "/users":
            if self.users_forbidden:
                return httpx.Response(403, json={"title": "Forbidden", "status": 403})
            return self._page(p, "users", [{"id": 5, "name": "Dilnoza Karimova"}, {"id": 6, "name": "Bobur Aliyev"}])
        if path == "/leads":
            return self._page(p, "leads", self._leads(p))
        if path == "/contacts":
            q = str(p.get("query") or "").casefold()
            return self._page(p, "contacts", [c for c in CONTACTS if q in c["name"].casefold()])
        if path == "/leads/custom_fields":
            return self._page(p, "custom_fields", FIELDS)
        return httpx.Response(404, json={"title": "Not found"})

    @staticmethod
    def _page(p, key, rows):
        limit, page = int(p.get("limit", 50)), int(p.get("page", 1))
        assert limit <= 250                                              # amoCRM's largest page
        part = rows[(page - 1) * limit: page * limit]
        if not part:
            return httpx.Response(204)
        return httpx.Response(200, json={"_page": page, "_links": {"self": {"href": "…"}}, "_embedded": {key: part}})

    @staticmethod
    def _leads(p):
        rows = list(LEADS)
        for field in ("created_at", "closed_at"):
            if f"filter[{field}][from]" in p:
                lo, hi = int(p[f"filter[{field}][from]"]), int(p[f"filter[{field}][to]"])
                rows = [r for r in rows if r[field] is not None and lo <= r[field] <= hi]
        if "filter[pipeline_id][0]" in p:
            rows = [r for r in rows if r["pipeline_id"] == int(p["filter[pipeline_id][0]"])]
        if "filter[statuses][0][pipeline_id]" in p:
            rows = [r for r in rows if r["pipeline_id"] == int(p["filter[statuses][0][pipeline_id]"])
                    and r["status_id"] == int(p["filter[statuses][0][status_id]"])]
        people = {int(v) for k, v in p.items() if k.startswith("filter[responsible_user_id][")}
        if people:
            rows = [r for r in rows if r["responsible_user_id"] in people]
        ids = {int(v) for k, v in p.items() if k.startswith("filter[id][")}
        if ids:
            rows = [r for r in rows if r["id"] in ids]
        if p.get("order[id]") == "desc":
            rows.sort(key=lambda r: -r["id"])
        return rows


@pytest.fixture
def amo(monkeypatch):
    """The connector in real mode against FakeAmo, in Tashkent, on a fake clock."""
    monkeypatch.setenv("AMOCRM_URL", "https://shop.amocrm.ru")
    monkeypatch.setenv("AMOCRM_TOKEN", TOKEN)
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    clock = Clock()
    fake = FakeAmo(clock)
    monkeypatch.setattr(httpx, "request", fake.request)
    tools = load_python_tools("amocrm", "tools.py", "real", MARKET)
    module = next(iter(tools.values())).__globals__
    monkeypatch.setitem(module, "time", SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep))
    return SimpleNamespace(tools=tools, fake=fake, clock=clock, module=module)


def test_deals_in_the_companys_days_with_totals_paging_pacing_and_a_429(amo):
    amo.fake.queue["/leads/pipelines"] = [(429, {"title": "Too many requests"})]
    got = amo.tools["deals"]("2026-10-01", "2026-10-02")
    assert contracts.check_answer("crm", "deals", got) == []
    assert (got["date_field"], got["currency"], got["total"], got["amount"], got["without_amount"]) == ("created", "UZS", 258, 2_755_700, 1)
    assert (got["won"], got["lost"], got["open"]) == ({"count": 0, "amount": 0}, {"count": 1, "amount": 0},
                                                      {"count": 257, "amount": 2_755_700})
    assert got["by_stage"] == [                                    # in the pipelines' and stages' own order
        {"pipeline": "Sotuv", "stage": "Переговоры", "status": "open", "count": 255, "amount": 255_000},
        {"pipeline": "Sotuv", "stage": "Счёт выставлен", "status": "open", "count": 1, "amount": 700},
        {"pipeline": "Sotuv", "stage": "Закрыто и не реализовано", "status": "lost", "count": 1, "amount": 0},
        {"pipeline": "Opt", "stage": "Yangi", "status": "open", "count": 1, "amount": 2_500_000}]
    assert got["by_responsible"] == [
        {"responsible": "Bobur Aliyev", "count": 2, "amount": 2_500_000, "won": 0, "won_amount": 0},
        {"responsible": "Dilnoza Karimova", "count": 256, "amount": 255_700, "won": 0, "won_amount": 0}]
    assert len(got["deals"]) == 50 and "partial" not in got
    first, second = got["deals"][:2]                               # newest first, in Tashkent's time
    assert first == {"id": "301", "name": "Deal 301", "amount": None, "pipeline": "Sotuv", "stage": "Закрыто и не реализовано",
                     "status": "lost", "responsible": "Bobur Aliyev", "created": "2026-10-02 23:30", "closed": "2026-10-03 09:00"}
    assert second["id"] == "302" and second["created"] == "2026-10-02 00:10" and second["closed"] is None

    calls = amo.fake.calls
    assert [c["path"] for c in calls] == ["/leads/pipelines", "/leads/pipelines", "/leads", "/leads", "/users", "/account"]
    assert amo.clock.slept[0] > 0 and 1 in amo.clock.slept         # paced, and the 429 waited a second
    gaps = [b["at"] - a["at"] for a, b in zip(calls, calls[1:])]
    assert min(gaps) >= amo.module["GAP"] - 1e-9 and amo.module["GAP"] >= 1 / 7       # under 7 requests a second
    page1, page2 = calls[2]["params"], calls[3]["params"]
    assert (page1["page"], page1["limit"], page2["page"]) == (1, 250, 2)
    assert page1["filter[created_at][from]"] == ts("2026-10-01T00:00") and page1["filter[created_at][to]"] == ts("2026-10-03T00:00") - 1
    assert all(c["headers"]["Authorization"] == f"Bearer {TOKEN}" for c in calls)
    assert not any(TOKEN in str(c["params"]) for c in calls)


def test_won_deals_by_closing_day_one_stage_and_one_person(amo):
    won = amo.tools["deals"]("2026-10-01", "2026-10-02", status="won", pipeline="sotuv")
    assert (won["date_field"], won["total"], won["amount"], won["won"]) == ("closed", 1, 5_000_000, {"count": 1, "amount": 5_000_000})
    assert won["deals"][0]["closed"] == "2026-10-02 18:00" and contracts.check_answer("crm", "deals", won) == []
    sent = amo.fake.calls[-3]["params"]                            # then /users and /account
    assert sent["filter[closed_at][from]"] == ts("2026-10-01T00:00")
    assert (sent["filter[statuses][0][pipeline_id]"], sent["filter[statuses][0][status_id]"]) == (100, 142)

    talks = amo.tools["deals"]("2026-10-01", "2026-10-02", stage="переговоры", responsible="dilnoza", limit=2)
    assert (talks["total"], talks["amount"], len(talks["deals"])) == (255, 255_000, 2)        # totals of all, two listed
    sent = next(c["params"] for c in amo.fake.calls if c["params"].get("filter[responsible_user_id][0]") == 5)
    assert (sent["filter[statuses][0][pipeline_id]"], sent["filter[statuses][0][status_id]"]) == (100, 1002)

    lost_late = amo.tools["deals"]("2026-10-03", "2026-10-03", status="lost")
    assert [d["id"] for d in lost_late["deals"]] == ["301"]        # closed at 09:00 on the 3rd, Tashkent
    assert amo.tools["deals"]("2026-10-01", "2026-10-02", pipeline="opt")["total"] == 1
    assert "no pipeline 'nope'; pipelines: Sotuv, Opt, Eski" in amo.tools["deals"](pipeline="nope")["error"]
    assert "no stage 'xyz'" in amo.tools["deals"](stage="xyz")["error"]
    assert "nobody called 'olim'" in amo.tools["deals"](responsible="olim")["error"]
    assert "open deals are not closed" in amo.tools["deals"](status="open", date_field="closed")["error"]
    assert amo.tools["deals"]("2026-10-05", "2026-10-01")["error"] == "date_from is after date_to"

    amo.module["DEAL_PAGES"] = 1                                   # more deals than one question reads
    cut = amo.tools["deals"]("2026-10-01", "2026-10-02")
    assert cut["partial"] and cut["total"] == 249 and contracts.check_answer("crm", "deals", cut) == []


def test_an_empty_day_is_zero_deals_not_an_error(amo):
    got = amo.tools["deals"]("2026-11-01", "2026-11-01")           # amoCRM answers 204 No Content
    assert (got["total"], got["amount"], got["deals"], got["by_stage"]) == (0, 0, [], [])
    assert contracts.check_answer("crm", "deals", got) == []


def test_pipelines_count_the_open_deals_and_money_in_each_stage(amo):
    got = amo.tools["pipelines"]()
    assert contracts.check_answer("crm", "pipelines", got) == []
    sotuv, opt = got["pipelines"]                                  # the archived one only when asked for
    assert (sotuv["id"], sotuv["is_main"], sotuv["open_deals"], sotuv["open_amount"]) == ("100", True, 257, 256_600)
    assert [(s["id"], s["name"], s["kind"], s["deals"], s["amount"]) for s in sotuv["stages"]] == [
        ("1001", "Неразобранное", "unsorted", 0, 0), ("1002", "Переговоры", "open", 255, 255_000),
        ("1003", "Счёт выставлен", "open", 2, 1_600),
        ("142", "Успешно реализовано", "won", None, None), ("143", "Закрыто и не реализовано", "lost", None, None)]
    assert (opt["open_deals"], opt["open_amount"]) == (1, 2_500_000) and got["currency"] == "UZS"
    asked = [c["params"] for c in amo.fake.calls if c["path"] == "/leads"]
    assert {(p["filter[statuses][0][pipeline_id]"], p["filter[statuses][0][status_id]"]) for p in asked} == {
        (100, 1001), (100, 1002), (100, 1003), (200, 2001)}          # one stage of one pipeline a request; never won or lost
    eski, = amo.tools["pipelines"]("eski")["pipelines"]
    assert eski["open_deals"] == 0 and "pipelines: Sotuv, Opt, Eski" in amo.tools["pipelines"]("nope")["error"]

    amo.module["STAGE_PAGES"] = 1                                  # a stage with more deals than are counted
    cut = amo.tools["pipelines"]("sotuv")
    talks = cut["pipelines"][0]["stages"][1]
    assert (talks["deals"], talks["amount"], cut["pipelines"][0]["open_deals"]) == (None, None, None)   # unknown, not 250
    assert "Sotuv → Переговоры" in cut["partial"] and contracts.check_answer("crm", "pipelines", cut) == []


def test_contacts_with_masked_phones_tags_and_their_won_deals(amo):
    got = amo.tools["list_contacts"]()
    assert contracts.check_answer("crm", "list_contacts", got) == []
    aziz, malika, ivan = got["contacts"]
    assert got["total"] == 3
    assert aziz == {"id": "11", "name": "Aziz Karimov", "phone": "+998 90 *** ** 67", "segment": "vip",
                    "last_purchase": "2026-10-02", "total_spent": 5_000_000, "deals": 3, "won_deals": 1}
    assert (malika["phone"], malika["total_spent"], malika["last_purchase"], malika["segment"]) == (None, 0, None, None)
    assert (ivan["phone"], ivan["segment"], ivan["total_spent"]) == ("+7 912 *** ** 89", "opt, moskva", 1_200_000)
    assert ivan["last_purchase"] == "2026-10-03"                   # closed at 01:00 Tashkent, still the 2nd in UTC
    listed, looked = (c["params"] for c in amo.fake.calls)
    assert (listed["with"], listed["limit"], listed["page"]) == ("leads", 50, 1)
    assert sorted(v for k, v in looked.items() if k.startswith("filter[id][")) == [300, 301, 302, 306, 9999]
    assert all("aziz@example.com" not in str(c) for c in got["contacts"])         # only what the contract asks

    two = amo.tools["list_contacts"]("a", limit=2)
    assert two["total"] is None and len(two["contacts"]) == 2      # more may exist: unknown, not 2
    assert amo.fake.calls[-2]["params"]["query"] == "a"


def test_refusals_never_show_the_token_and_the_key_goes_only_to_amocrm(amo, monkeypatch):
    amo.fake.queue["/leads/pipelines"] = [(401, {"title": "Unauthorized", "detail": f"bad token {TOKEN}"})]
    refused = amo.tools["pipelines"]()
    assert "401" in refused["error"] and "AMOCRM_TOKEN" in refused["error"] and TOKEN not in refused["error"]
    amo.fake.queue["/leads/pipelines"] = [(500, {"title": "Internal", "detail": f"crashed on {TOKEN}"})]
    crashed = amo.tools["pipelines"]()
    assert "500" in crashed["error"] and TOKEN not in crashed["error"] and "***" in crashed["error"]

    before = len(amo.fake.calls)
    for wrong in ("https://evil.example.com", "http://shop.amocrm.ru", "https://shop.amocrm.ru.evil.com", "https://amocrm.ru"):
        monkeypatch.setenv("AMOCRM_URL", wrong)
        assert "AMOCRM_URL must be your amoCRM address" in amo.tools["deals"]()["error"], wrong
    assert len(amo.fake.calls) == before                           # nothing was sent anywhere

    monkeypatch.delenv("AMOCRM_TOKEN")
    monkeypatch.delenv("AMOCRM_URL")
    assert amo.tools["list_contacts"]()["needs"] == ["AMOCRM_URL", "AMOCRM_TOKEN"]


def test_a_subdomain_alone_and_a_token_that_may_not_list_people(monkeypatch):
    monkeypatch.setenv("AMOCRM_URL", "shop")
    monkeypatch.setenv("AMOCRM_TOKEN", TOKEN)
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    clock = Clock()
    fake = FakeAmo(clock, users_forbidden=True)
    monkeypatch.setattr(httpx, "request", fake.request)
    tools = load_python_tools("amocrm", "tools.py", "real", MARKET)
    monkeypatch.setitem(next(iter(tools.values())).__globals__, "time", SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep))
    got = tools["deals"]("2026-10-01", "2026-10-02", pipeline="opt")
    assert got["deals"][0]["responsible"] == "user 6" and contracts.check_answer("crm", "deals", got) == []
    assert "administrator" in tools["deals"](responsible="bobur")["error"]
    assert tools["deals"]("2026-10-01", "2026-10-02", responsible="6", pipeline="opt")["total"] == 1   # by id it works


def test_demo_mode_answers_the_contract_marked_demo():
    demo = load_python_tools("amocrm", "tools.py", "mock", MARKET)
    for name in ("list_contacts", "deals", "pipelines"):
        answer = demo[name](**contracts.tool("crm", name).sample)
        assert answer["demo"] is True and contracts.check_answer("crm", name, answer) == []


def test_a_lead_cards_fields_with_their_answers_never_a_deals_value_and_explore_reaches_amocrm(amo):
    """2026-11-18: a lead form's questions taken from the card — each field's name and options in amoCRM's order,
    tracking fields left out, every page read; and amoCRM's explore asks the API's own path (it asked /api/v4/api/v4/…)."""
    got = amo.tools["lead_fields"]()
    fields = {f["name"]: f for f in got["fields"]}
    assert [f["name"] for f in got["fields"]][:3] == ["Вилояти", "Юз тури", "Изох"]
    assert fields["Юз тури"] == {"id": "9002", "name": "Юз тури", "kind": "choices", "options": ["ёғли", "қуруқ", "аралаш"]}
    assert fields["Вилояти"]["kind"] == "choice" and fields["Изох"] == {"id": "9004", "name": "Изох", "kind": "text"}
    assert "utm_referrer" not in fields and "Meta Ads ID объявления" not in fields and len(fields) == 53
    assert [c["params"]["page"] for c in amo.fake.calls if c["path"] == "/leads/custom_fields"] == [1, 2]
    assert all(c["params"]["limit"] == 50 for c in amo.fake.calls if c["path"] == "/leads/custom_fields")
    assert amo.tools["lead_fields"](name="юз")["fields"] == [fields["Юз тури"]]
    assert "no deal field 'Соч'" in amo.tools["lead_fields"](name="Соч")["error"]
    amo.fake.calls.clear()
    seen = amo.tools["explore"](endpoint="lead_fields")
    assert "error" not in seen and [c["path"] for c in amo.fake.calls] == ["/leads/custom_fields"]
