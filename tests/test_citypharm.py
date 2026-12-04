"""City Pharm's own parts of the platform: the procurement (Taʼminot) pages' numbers from the department's engine, and
the HR service framed inside the monitor with one sign-in (agentco/apps/pages/services/taminot.py and hr.py)."""

from __future__ import annotations

import hashlib
import hmac
from urllib.parse import parse_qs, urlsplit

import pytest

from agentco.apps.core import middleware
from agentco.apps.pages.services import hr, taminot

KEY = "k" * 40


@pytest.fixture
def hr_settings(monkeypatch):
    values = {"HR_URL": "http://127.0.0.1:8274", "HR_SSO_KEY": KEY}
    monkeypatch.setattr(hr, "company_setting", lambda name, default="": values.get(name, default))
    return values


def test_the_link_is_signed_for_this_login_and_lands_inside_the_hr_pages(hr_settings):
    found = hr.link("direktor", "/employees", now=1_000_000)
    parts = urlsplit(found["url"])
    assert (parts.scheme, parts.netloc, parts.path) == ("http", "127.0.0.1:8274", "/api/auth/sso")
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert q["u"] == "direktor" and q["e"] == str(1_000_000 + hr.LIFETIME) and q["next"] == "/hr/employees"
    want = hmac.new(KEY.encode(), f"{q['u']}\n{q['e']}\n{q['n']}".encode(), hashlib.sha256).hexdigest()
    assert hmac.compare_digest(q["s"], want)
    assert hr.link("direktor")["url"] != hr.link("direktor")["url"]                  # a new nonce every time


@pytest.mark.parametrize("to", ["//evil.example/x", "https://evil.example", "/a/../b", "/x?y=1", "employees", "/a b"])
def test_a_page_outside_the_hr_pages_opens_the_hr_home_instead(hr_settings, to):
    q = parse_qs(urlsplit(hr.link("direktor", to)["url"]).query)
    assert q["next"] == ["/hr"]


def test_without_the_address_or_a_long_enough_key_there_is_no_link(hr_settings):
    hr_settings["HR_SSO_KEY"] = "short"
    with pytest.raises(hr.HrError) as refused:
        hr.link("direktor")
    assert refused.value.status == 503
    hr_settings["HR_SSO_KEY"] = KEY
    hr_settings["HR_URL"] = "javascript:alert(1)"
    with pytest.raises(hr.HrError):
        hr.link("direktor")


def test_the_pages_may_frame_the_hr_service_and_nothing_else(hr_settings, monkeypatch):
    assert "frame-src http://127.0.0.1:8274;" in middleware.csp()
    assert "frame-ancestors 'none'" in middleware.csp()                               # the monitor itself is never framed
    hr_settings["HR_URL"] = ""
    assert middleware.csp() == middleware.CSP


def test_the_procurement_pages_read_the_engines_demo_chain(tmp_path):
    page = taminot.read(tmp_path, "home", "uz")
    assert (tmp_path / "taminot" / "taminot.db").is_file()
    assert page["meta"]["demo"] is True
    assert {k["id"] for k in page["kpi"]} >= {"ending", "lost", "revenue30", "dead"}
    summary = taminot.read(tmp_path, "summary", "ru")
    assert set(summary["debts"]) == {"unpaid_total", "owed_total", "we_n", "owed_n"}
    assert "dolgi" not in summary                                                      # only the totals on the home page
    with pytest.raises(taminot.TaminotError) as missing:
        taminot.read(tmp_path, "nothing", "uz")
    assert missing.value.status == 404


def _rows_of(answer, title_index=0):
    return [b for b in answer["blocks"] if b["type"] == "table"][title_index]["rows"]


def test_every_big_number_opens_into_the_rows_that_make_it(tmp_path):
    from agentco.apps.pages.services import taminot_drill as drill
    full = taminot.engine_answer(tmp_path, "ru")
    tiles = {k["id"]: k["v"]["raw"] for k in full["kpi"]}
    for key, column in (("ending", None), ("order_today", "cost_total"), ("lost", "lost_profit"),
                        ("dead", "money"), ("revenue30", "vyruchka"), ("stock_money", "ostatok_sum")):
        rows = _rows_of(drill.drill(tmp_path, "kpi", key, "ru"))
        got = len(rows) if column is None else sum(r[column]["raw"] or 0 for r in rows)
        assert got == pytest.approx(tiles[key], abs=len(rows) + 1), key
    debts = full["dolgi"]
    assert sum(r["net"]["raw"] for r in _rows_of(drill.drill(tmp_path, "kpi", "debt", "ru"))) == pytest.approx(debts["unpaid_total"]["raw"])
    assert len(_rows_of(drill.drill(tmp_path, "kpi", "soon", "ru"))) == full["bugun"]["soon"]["count"]


def test_a_product_a_supplier_a_branch_and_a_day_open_and_lead_further(tmp_path):
    from agentco.apps.pages.services import taminot_drill as drill
    full = taminot.engine_answer(tmp_path, "uz")
    name = full["order"]["rows"][0]["name"]
    item = drill.drill(tmp_path, "item", name, "uz")
    assert item["title"] == name and any(b["type"] == "bars" for b in item["blocks"])
    supplier = next(r["_open"] for b in item["blocks"] if b["type"] == "table" for r in b["rows"] if r["_open"]["kind"] == "supplier")
    assert drill.drill(tmp_path, "supplier", supplier["key"], "uz")["title"] == supplier["key"]
    branch = full["filialy"]["rows"][0]
    page = drill.drill(tmp_path, "branch", branch["id"], "uz")
    assert page["blocks"][0]["items"][0]["value"] == branch["vyruchka"]
    last = full["sales_daily"][-1]
    day = drill.drill(tmp_path, "day", last["iso"], "uz")
    assert day["total"]["value"]["raw"] == pytest.approx(last["revenue"]["raw"])
    assert sum(r["rev"]["raw"] for r in _rows_of(day)) == pytest.approx(last["revenue"]["raw"])
    for kind, key in (("item", "no such thing"), ("branch", "nope"), ("day", "yesterday"), ("kpi", "x"), ("nothing", "x")):
        with pytest.raises(taminot.TaminotError):
            drill.drill(tmp_path, kind, key, "uz")
