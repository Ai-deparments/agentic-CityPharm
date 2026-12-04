"""`agentco quote`: what a company would pay us for its team, from its plan and our price list (docs/licenses.md).

Our name, contact and prices live in the vendor folder (~/.agentco-vendor/vendor.yaml): never in the platform or a
client's repository. The first quote copies agentco/vendor.example.yaml there; until its line `example: true` is
deleted, every quote says EXAMPLE PRICES.

A quote prices exactly what company.yaml switches on: each agent at its tier's monthly price (or its own), each further
copy of an agent (per branch, per category) at a share of that, and a department never above its department price;
add-on packages monthly; installation and each system connected to real data once (not the voice systems every
company has, unless the price list names one). Model usage is paid by the client
to Anthropic with their own key (the quote shows an estimate), unless the price list resells it.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Literal, Optional, Tuple

import yaml
from pydantic import BaseModel, ConfigDict, Field

from .licensing import vendor_dir
from .resolver import VOICE_DEFAULTS
from .schema import text_of
from .setup_text import text

EXAMPLE = Path(__file__).resolve().parent / "vendor.example.yaml"
NO_CENTS = {"UZS", "KZT", "KGS", "TJS"}


class QuoteError(ValueError):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Vendor(_Strict):
    name: str = ""
    contact: str = ""


class Tax(_Strict):
    name: str = "VAT"
    rate: float = 0                                   # percent
    included: bool = True


class PriceList(_Strict):
    example: bool = False
    vendor: Vendor = Field(default_factory=Vendor)
    currency: str = "USD"
    valid_days: int = 14
    setup_fee: float = 0
    per_agent: Dict[str, float] = Field(default_factory=dict)     # T1 / T2 / T3 / job → monthly
    extra_copy: float = 1.0
    departments: Dict[str, float] = Field(default_factory=dict)   # the most a department costs a month
    agents: Dict[str, float] = Field(default_factory=dict)        # "dept.agent" → its own monthly price
    packages: Dict[str, float] = Field(default_factory=dict)
    integration: Dict[str, float] = Field(default_factory=dict)   # "default" and per connector, one-time
    api_costs: Literal["client", "resell"] = "client"
    api_markup: float = 1.0
    usd_rate: float = 1.0
    tax: Tax = Field(default_factory=Tax)


def vendor_file() -> Path:
    return vendor_dir() / "vendor.yaml"


def load_prices(create: bool = True) -> Tuple[PriceList, Path, bool]:
    """(our price list, its file, whether it was just made from the example). Raises ValueError on a mistake in it."""
    path, made = vendor_file(), False
    if not path.exists():
        if not create:
            return PriceList(), path, False
        path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(path.parent, 0o700)
        shutil.copyfile(EXAMPLE, path)
        made = True
    return PriceList(**(yaml.safe_load(path.read_text(encoding="utf-8")) or {})), path, made


def money(amount: float, currency: str, lang: str) -> str:
    whole = currency.upper() in NO_CENTS or float(round(amount, 2)).is_integer()
    s = f"{amount:,.0f}" if whole else f"{amount:,.2f}"
    if lang == "uz":                                  # 1 250 000,50
        s = s.replace(",", " ").replace(".", ",")
    return f"{s.replace('-', '−')} {currency}"


@dataclass
class Row:
    label: str
    amount: float
    detail: str = ""
    note: str = ""


@dataclass
class Quote:
    id: str
    customer: str
    lang: str
    currency: str
    today: date
    valid_until: date
    team: List[Row]
    once: List[Row]
    systems: List[str]
    discount_pct: float
    discount: float
    months: int
    api_usd: float
    budget_usd: float
    api_resold: bool
    example: bool
    vendor: Vendor = field(default_factory=Vendor)
    tax: Tax = field(default_factory=Tax)

    @property
    def subtotal(self) -> float:
        return round(sum(r.amount for r in self.team), 2)

    @property
    def monthly(self) -> float:
        """Every month, after the discount, before any tax added on top."""
        return round(self.subtotal - self.discount, 2)

    @property
    def once_total(self) -> float:
        return round(sum(r.amount for r in self.once), 2)

    def _tax(self, amount: float) -> float:
        return round(amount * self.tax.rate / 100, 2) if self.tax.rate and not self.tax.included else 0.0

    @property
    def monthly_tax(self) -> float:
        return self._tax(self.monthly)

    @property
    def once_tax(self) -> float:
        return self._tax(self.once_total)

    @property
    def first_payment(self) -> float:
        return round(self.once_total + self.once_tax + (self.monthly + self.monthly_tax) * self.months, 2)


def _agent_name(catalog, base: str, lang: str) -> str:
    dept, local = base.split(".", 1)
    agent = next((a for a in catalog.departments[dept].agents if a.id == local), None)
    return text_of(agent.name, lang) if agent else base


def _price_of(prices: PriceList, base: str, kind: str, model: Optional[str], tier: str) -> float:
    if base in prices.agents:
        return prices.agents[base]
    key = "job" if kind == "job" or not model else tier
    if key not in prices.per_agent:
        raise QuoteError(f"per_agent has no price for {key} (needed for {base})")
    return prices.per_agent[key]


def next_id(folder: Path, company_id: str, today: Optional[date] = None) -> str:
    base = f"Q-{company_id}-{(today or date.today()):%Y%m%d}"
    n, qid = 1, base
    while (Path(folder) / f"{qid}.md").exists():
        n += 1
        qid = f"{base}-{n}"
    return qid


def build(plan, catalog, prices: PriceList, lang: str = "en", discount_pct: float = 0.0, months: int = 1,
          today: Optional[date] = None, quote_id: str = "") -> Quote:
    """The quote for everything `plan` switches on."""
    today = today or date.today()
    copies: Dict[str, Dict[str, int]] = {}                       # department → agent → how many run
    first: Dict[str, object] = {}
    for full, ra in plan.agents.items():
        base = full.split("#")[0]
        copies.setdefault(ra.department, {})
        copies[ra.department][base] = copies[ra.department].get(base, 0) + 1
        first.setdefault(base, ra)
    team: List[Row] = []
    for dept in sorted(catalog.departments.values(), key=lambda d: d.number):
        if dept.id not in copies:
            continue
        total, names = 0.0, []
        for base, n in copies[dept.id].items():
            ra = first[base]
            each = _price_of(prices, base, ra.kind, ra.model, ra.tier)
            total += each * (1 + (n - 1) * prices.extra_copy)
            names.append(_agent_name(catalog, base, lang) + (f" ×{n}" if n > 1 else ""))
        cap = prices.departments.get(dept.id)
        capped = cap is not None and total > cap
        amount = round(cap if capped else total, 2)
        team.append(Row(text_of(dept.name, lang), amount, "; ".join(names),
                        text("q.included", lang) if not amount else text("q.capped", lang) if capped else ""))
    for pid in sorted(plan.packages):
        price = prices.packages.get(pid, 0.0)
        team.append(Row(text("q.package", lang, name=text_of(catalog.packages[pid].name, lang)), price,
                        note="" if price else text("q.included", lang)))
    api_usd = plan.monthly_cost_usd
    if prices.api_costs == "resell":
        team.append(Row(text("q.api_resell", lang), round(api_usd * prices.api_markup * prices.usd_rate, 2)))

    once: List[Row] = [Row(text("q.setup", lang), prices.setup_fee)] if prices.setup_fee else []
    systems: List[str] = []
    for conn_id in sorted({rc.connector for rc in plan.connectors.values()}):
        conn = catalog.connectors[conn_id]
        name = text_of(conn.name, lang).split(" (")[0]          # "BILLZ", not "BILLZ (sales and stock)"
        mode = next(rc.mode for rc in plan.connectors.values() if rc.connector == conn_id)
        outside = bool(conn.env)                                 # no keys = the company's own data (the staff list): nothing to connect
        builtin = conn_id in VOICE_DEFAULTS.values()             # voice: in every company, one key pasted
        fee = prices.integration.get(conn_id, prices.integration.get("default", 0.0) if outside and not builtin else 0.0)
        if mode == "real":
            line = text("q.sys_real", lang, name=name)
            if fee:
                once.append(Row(text("q.integration", lang, name=name), fee))
        elif "real" in conn.modes:
            line = text("q.sys_later", lang, name=name, price=money(fee, prices.currency, lang) if fee else text("q.included", lang))
        else:
            line = text("q.sys_build", lang, name=name)
        if line not in systems:                                  # OpenRouter hears and speaks: one line
            systems.append(line)
    subtotal = sum(r.amount for r in team)
    return Quote(id=quote_id or f"Q-{plan.company['id']}-{today:%Y%m%d}", customer=plan.company["name"], lang=lang,
                 currency=prices.currency, today=today, valid_until=today + timedelta(days=prices.valid_days),
                 team=team, once=once, systems=systems, discount_pct=float(discount_pct),
                 discount=round(subtotal * float(discount_pct) / 100, 2), months=max(1, int(months)), api_usd=api_usd,
                 budget_usd=float(plan.llm.get("daily_budget_usd", 0)), api_resold=prices.api_costs == "resell",
                 example=prices.example, vendor=prices.vendor, tax=prices.tax)


def render(q: Quote) -> str:
    """The quote as a Markdown document in its language (to send as is, or print to PDF)."""
    def t(key: str, **kw) -> str:
        return text(key, q.lang, **kw)

    def m(amount: float) -> str:
        return money(amount, q.currency, q.lang)

    def cell(s: str) -> str:
        return s.replace("|", "/")

    out = [f"# {t('q.title', id=q.id)}", ""]
    if q.example:
        out += [f"> {t('q.example')}", ""]
    out.append(t("q.for", customer=q.customer, date=q.today.isoformat(), until=q.valid_until.isoformat()))
    if q.vendor.name or q.vendor.contact:
        out += ["", t("q.from", vendor=q.vendor.name, contact=q.vendor.contact)]
    out += ["", f"## {t('q.h_team')}", "", f"| {t('q.col_dept')} | {t('q.col_staff')} | {t('q.col_month')} |", "|---|---|---:|"]
    for r in q.team:
        price = r.note if (r.note and not r.amount) else m(r.amount) + (f" ({r.note})" if r.note else "")
        out.append(f"| **{cell(r.label)}** | {cell(r.detail)} | {price} |")
    if q.once:
        out += ["", f"## {t('q.h_once')}", "", "| | |", "|---|---:|"]
        out += [f"| {cell(r.label)} | {m(r.amount)} |" for r in q.once]
    if q.systems:
        out += ["", f"## {t('q.h_systems')}", ""] + [f"- {s}" for s in q.systems]
    tax = t("q.tax", name=q.tax.name, rate=f"{q.tax.rate:g}")
    out += ["", f"## {t('q.h_total')}", "", "| | |", "|---|---:|"]
    if q.discount:
        out.append(f"| {t('q.discount', pct=f'{q.discount_pct:g}')} | {m(-q.discount)} |")
    out.append(f"| {t('q.monthly')} | {m(q.monthly)} |")
    if q.monthly_tax:
        out.append(f"| {tax} · {t('q.monthly')} | {m(q.monthly_tax)} |")
    if q.once:
        out.append(f"| {t('q.one_time')} | {m(q.once_total)} |")
        if q.once_tax:
            out.append(f"| {tax} · {t('q.one_time')} | {m(q.once_tax)} |")
    out.append(f"| **{t('q.first', months=q.months)}** | **{m(q.first_payment)}** |")
    if q.tax.rate and q.tax.included:
        out += ["", t("q.tax_included", name=q.tax.name, rate=f"{q.tax.rate:g}")]
    if not q.api_resold:
        out += ["", f"## {t('q.h_api')}", "", t("q.api_client", usd=f"{q.api_usd:,.0f}", budget=f"{q.budget_usd:g}")]
    out += ["", f"## {t('q.h_next')}", "", t("q.next"), ""]
    return "\n".join(out)
