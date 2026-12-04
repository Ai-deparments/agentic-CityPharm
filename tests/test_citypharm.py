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
