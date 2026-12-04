"""Quotes: what a company would pay us for what it switches on, from our price list (docs/licenses.md)."""

from __future__ import annotations

import stat
from datetime import date
from pathlib import Path

import pytest
import yaml

from agentco import cli
from agentco.catalog import load_catalog
from agentco.licensing import vendor_dir
from agentco.quote import PriceList, build, load_prices, money, render
from agentco.resolver import resolve
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
CFG = {"company": {"id": "acme", "name": "Acme", "industry_pack": "fast-food", "locations": ["Chilonzor", "Yunusobod"]},
       "people": [{"name": "Owner", "telegram_id": 1, "owner": True}],
       "departments": {"taminot": True, "moliya": True, "data": False, "sifat": False, "hr": False, "bi": False},
       "connectors": {"pos": {"use": "billz", "mode": "real"}, "stock": {"use": "billz", "mode": "real"}}}
PRICES = {"vendor": {"name": "Us", "contact": "@us"}, "currency": "USD", "valid_days": 10, "setup_fee": 1000,
          "per_agent": {"T1": 10, "T2": 40, "T3": 100, "job": 0}, "extra_copy": 0.5,
          "departments": {"leadership": 0, "taminot": 60}, "agents": {"moliya.head": 70},
          "packages": {"knowledge": 0, "recruiting": 25}, "integration": {"default": 300, "billz": 200},
          "tax": {"name": "QQS", "rate": 12, "included": False}}


@pytest.fixture()
def plan_and_cat():
    cat = load_catalog(MARKET)
    return resolve(cat, CompanyConfig(**CFG)), cat


def test_a_quote_prices_exactly_what_is_switched_on(plan_and_cat):
    plan, cat = plan_and_cat
    q = build(plan, cat, PriceList(**PRICES), "en", discount_pct=10, months=2, today=date(2026, 10, 1), quote_id="Q-acme-1")
    rows = {r.label: r for r in q.team}
    assert rows["Leadership"].amount == 0 and rows["Leadership"].note == "included"               # CEO + COO come with it
    # head 70 (its own price) + 2 cashiers 40 × 1.5 + accountant, analyst and auditor 40 each
    assert rows["Finance"].amount == 250 and "×2" in rows["Finance"].detail
    assert rows["Procurement"].amount == 60 and rows["Procurement"].note == "department price"   # 100 capped at 60
    assert rows["Add-on: Recruiting search links"].amount == 25
    assert q.subtotal == 335 and q.discount == 33.5 and q.monthly == 301.5 and q.monthly_tax == 36.18
    assert [(r.label, r.amount) for r in q.once] == [("Installation and onboarding", 1000), ("Connecting BILLZ", 200)]
    assert [s for s in q.systems if "OpenRouter" in s] == ["OpenRouter · Gemini: connected to your data"]   # voice, once
    assert q.once_tax == 144 and q.first_payment == round(1200 + 144 + (301.5 + 36.18) * 2, 2)
    assert q.valid_until == date(2026, 10, 11)
    assert "BILLZ: connected to your data" in q.systems and "Bank statements: demo data; a real connection needs development, priced separately" in q.systems
    assert any("1C" in s and "until you give us access" in s for s in q.systems)              # 1C has a real mode: connecting it


def test_the_quote_reads_well_in_english_and_uzbek(plan_and_cat):
    plan, cat = plan_and_cat
    prices = PriceList(**{**PRICES, "example": True, "currency": "UZS", "per_agent": {"T1": 100000, "T2": 400000, "T3": 1000000, "job": 0}})
    en = render(build(plan, cat, prices, "en", quote_id="Q-acme-1"))
    assert en.startswith("# Quote Q-acme-1") and "EXAMPLE PRICES" in en and "## Your AI team" in en
    assert "From Us · @us" in en and "First payment (one-time + 1 month(s))" in en
    uz = render(build(plan, cat, prices, "uz", quote_id="Q-acme-1"))
    assert "Tijorat taklifi" in uz and "Sizning AI jamoangiz" in uz and "NAMUNA NARXLAR" in uz
    assert "Moliya" in uz and "Bosh kassir ×2" in uz and "BILLZ ni ulash" in uz
    assert money(1250000, "UZS", "uz") == "1 250 000 UZS" and money(301.5, "USD", "en") == "301.50 USD"
    client_pays = render(build(plan, cat, PriceList(**PRICES), "en"))
    assert "## Model usage (Claude)" in client_pays and f"about ${plan.monthly_cost_usd:,.0f} a month" in client_pays
    resold = build(plan, cat, PriceList(**{**PRICES, "api_costs": "resell", "api_markup": 1.2}), "en")
    assert resold.team[-1].amount == round(plan.monthly_cost_usd * 1.2, 2) and "## Model usage" not in render(resold)


def test_the_first_quote_makes_our_price_list_from_the_example():
    prices, path, made = load_prices()
    assert made and prices.example and path == vendor_dir() / "vendor.yaml"
    assert stat.S_IMODE(vendor_dir().stat().st_mode) == 0o700
    assert load_prices()[2] is False                                          # made once
    path.write_text("per_agent: {T2: forty}\n")
    with pytest.raises(ValueError):
        load_prices()


def test_quote_from_the_command_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENTCO_LANG", "en")
    vendor_dir().mkdir(parents=True)
    (vendor_dir() / "vendor.yaml").write_text(yaml.safe_dump(PRICES))
    folder = tmp_path / "client-acme"
    folder.mkdir()
    (folder / "company.yaml").write_text(yaml.safe_dump(CFG))
    assert cli.main(["quote", "--company", str(folder), "--lang", "uz"]) == 0
    out = capsys.readouterr().out
    first = next((folder / "quotes").glob("Q-acme-*.md"))
    assert "Q-acme-" in out and str(first) in out and "example" not in out.lower()
    assert "Tijorat taklifi" in first.read_text()
    assert cli.main(["quote", "--company", str(folder)]) == 0                  # a second quote the same day
    assert len(list((folder / "quotes").glob("Q-acme-*.md"))) == 2
