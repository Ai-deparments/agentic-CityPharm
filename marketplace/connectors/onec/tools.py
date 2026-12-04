"""1C (1C:Enterprise 8.3: 1C:Бухгалтерия, Uzbek or Russian): the company's books through the platform's standard OData
interface. It answers the accounting contract (marketplace/capabilities/accounting.yaml).

ONEC_MODE=mock   the contract's demo answers, so departments work before 1C is connected.
ONEC_MODE=real   the standard OData interface (OData v3) of the published base: ONEC_ODATA_URL
                 (http://server/base/odata/standard.odata), a 1C user ONEC_USER with ONEC_PASSWORD (HTTP Basic).
                 Built from 1C's public docs on 2026-10-13 (1C:Enterprise 8.3 Developer Guide, 17.4 "Standard OData
                 interface" and the appendix "Describing entities provided via the standard OData interface" →
                 Accounting registers, Charts of accounts, Constants; 1cfresh.com/articles/data_odata). Verify with
                 ./bin/agentco check onec --real on the first company's 1C.
                 - $metadata is read first: names differ by configuration and country, so the accounting register
                   (AccountingRegister_Хозрасчетный, or the one this base has), its chart of accounts
                   (ChartOfAccounts_<the same name>), its amount (the resource Сумма), its text (Содержание) and the
                   virtual tables it offers are taken from it
                 - journal_export and expenses: the register's records (the entity set AccountingRegister_<name>_RecordType:
                   Period, Active, AccountDr_Key, AccountCr_Key, Сумма, Содержание, Recorder_Type), paged with
                   $top/$skip and $orderby; the RecordsWithExtDimensions virtual table when the records are not published
                 - profit_and_loss: the Turnovers virtual table (1C adds up), per account and corresponding account, so
                   the period-end closing entries are left out; added up here from the records when Turnovers is not
                   offered
                 - which accounts are revenue, cost of sales, expenses, closing, cash and bank: groups of account codes
                   per chart (Uzbek NSBU 4-digit, or Russian), the chart guessed from its codes; ONEC_ACCOUNTS (JSON)
                   changes any of them. Every answer says which accounts it counted.
                 - currency: ONEC_ACCOUNTS "currency", else the base's Constant_ВалютаРегламентированногоУчета when it
                   is published, else the chart's (UZS, RUB)
                 Data an access restriction hides is left out (allowedOnly=true) instead of failing the whole answer.
                 - explore (agentco/explore.py): what the questions do not reach, GET only, the catalogs, documents,
                   charts of accounts, registers and constants this base's $metadata lists (see EXPLORE below)

Only reads: every request is a GET. 1C's OData can also create, change and delete (its DELETE removes data
physically); this connector never sends anything but GET, and nothing is stored here. Money in whole units of the
books' currency (2 decimals where the books have them).
"""

from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import quote

from agentco import contracts

MODE = os.environ.get("ONEC_MODE", "mock")
ENV = ("ONEC_ODATA_URL", "ONEC_USER", "ONEC_PASSWORD")
ROOT = "/odata/standard.odata"
PAGE = 1000                # records per request
MAX_LINES = 5000           # journal entries one answer lists at most (it says so when there are more)
MAX_EXPENSES = 500         # expenses one answer lists at most
MAX_SUM = 50000            # records added up here when 1C cannot add them up itself (no Turnovers table)
MAX_KEYS = 40              # accounts named in one $filter; with more the records are filtered here
TIMEOUT = 120
SAFE_VALUE = "'/(),:$*"    # kept as they are in a query value; spaces, &, =, + and every Cyrillic letter are encoded
REGISTERS = ("Хозрасчетный", "Типовой", "Бухгалтерский", "Основной")     # the books' usual register names, in order
RESOURCES = ("Сумма", "Amount")
TEXTS = ("Содержание", "Content")
ORGS = ("Организация_Key", "Organization_Key")
GROUPS = ("closing", "revenue", "cost_of_sales", "expenses", "cash", "bank")   # a code in two groups: the first wins
CHARTS: Dict[str, Dict[str, Any]] = {
    # Uzbek NSBU No. 21 (4-digit): 90 revenue (9040, 9050 returns and discounts subtract), 91 cost of sales, 93 other
    # operating income, 94 period expenses, 95 financial income, 96 financial expenses, 97 extraordinary (9710 gains,
    # 9720 losses), 98 profit tax, 99 the final result (closing). 50 cash, 51/52/55 bank accounts.
    "uz": {"revenue": ["90", "93", "95", "9710"], "cost_of_sales": ["91"], "expenses": ["94", "96", "9720", "98"],
           "closing": ["99"], "cash": ["50"], "bank": ["51", "52", "55"], "currency": "UZS",
           "name": "Uzbek NSBU (4-digit accounts)"},
    # Russian chart (1C:Бухгалтерия 3.0): 90.01 revenue less 90.03-90.05 (VAT, excise, export duties), 90.02 cost of
    # sales, 26/44 expenses as booked and 90.07/90.08 once the month is closed (the move between them adds up to
    # nothing), 91.01/91.02 other income and expenses; 90.09, 91.09 and 99 are closing. Before profit tax (99.02).
    "ru": {"revenue": ["90.01", "90.03", "90.04", "90.05", "91.01"], "cost_of_sales": ["90.02"],
           "expenses": ["26", "44", "90.07", "90.08", "91.02"], "closing": ["90.09", "91.09", "99"],
           "cash": ["50"], "bank": ["51", "52", "55"], "currency": "RUB", "name": "Russian chart of accounts"},
}
ISO = {"860": "UZS", "643": "RUB", "840": "USD", "978": "EUR", "398": "KZT", "933": "BYN", "156": "CNY", "826": "GBP",
       "949": "TRY", "417": "KGS", "972": "TJS", "934": "TMT", "944": "AZN", "981": "GEL", "051": "AMD"}
NO_KEY = "00000000-0000-0000-0000-000000000000"
GUID = re.compile(r"^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$")


class OneCError(RuntimeError):
    def __init__(self, message: str, kind: str = "error"):
        super().__init__(message)
        self.kind = kind     # error · access (the user lacks a right) · method (1C does not offer that table or query)


_state: Dict[str, Any] = {"meta": None, "books": None, "accounts": None, "groups": None, "currency": None}
_lock = threading.RLock()


# ------------------------------------------------------------------ the API

def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _missing() -> Optional[Dict[str, Any]]:
    need = [v for v in ENV if not (os.environ.get(v) if v == "ONEC_PASSWORD" else _env(v))]
    if not need:
        return None
    return {"error": f"1C is not connected yet: {', '.join(need)} missing in .env", "needs": need}


def _token() -> str:
    pair = f"{_env('ONEC_USER')}:{os.environ.get('ONEC_PASSWORD', '')}".encode("utf-8")
    return base64.b64encode(pair).decode("ascii")


def _scrub(text: str) -> str:
    """Never the password, nor the header it travels in."""
    out = str(text or "")
    for secret in (os.environ.get("ONEC_PASSWORD", ""), _token()):
        if secret:
            out = out.replace(secret, "***")
    return out


def _base() -> str:
    """The standard OData address; the base's own address is enough too (…/odata/standard.odata is added)."""
    url = _env("ONEC_ODATA_URL").rstrip("/")
    if url.endswith("/$metadata"):
        url = url[: -len("/$metadata")]
    return url if url.endswith(ROOT) else url + ROOT


def _url(resource: str, query: Sequence[Tuple[str, Any]] = ()) -> str:
    """Names are Cyrillic and percent-encoded as UTF-8; OData's own signs ($ ' ( ) , = :) stay as they are."""
    url = _base() + "/" + quote(resource, safe="/()',=:$*")
    if query:
        url += "?" + "&".join(f"{k}={quote(str(v), safe=SAFE_VALUE)}" for k, v in query)
    return url


def _send(resource: str, query: Sequence[Tuple[str, Any]] = (), accept: str = "application/json"):
    """One GET (never anything else): a growing pause and retry when 1C is busy (429, 503)."""
    import httpx
    url, r = _url(resource, query), None
    for attempt in range(4):
        try:
            r = httpx.request("GET", url, headers={"Authorization": f"Basic {_token()}", "Accept": accept},
                              timeout=TIMEOUT, follow_redirects=False)
        except httpx.HTTPError as exc:
            raise OneCError(f"1C did not answer at {_base()} ({type(exc).__name__})") from None
        if r.status_code not in (429, 503) or attempt == 3:
            break
        time.sleep(2 ** attempt)
    return r


def _said(r) -> Tuple[str, str]:
    """1C's own error code and message: JSON (odata.error) or XML (m:error)."""
    try:
        body = r.json()
        err = (body.get("odata.error") or body.get("error") or {}) if isinstance(body, dict) else {}
        message = err.get("message")
        message = message.get("value") if isinstance(message, dict) else message
        return str(err.get("code") or "").strip(), str(message or "").strip()
    except ValueError:
        text = r.text or ""
        code = re.search(r"<(?:\w+:)?code>\s*([^<]*)<", text)
        message = re.search(r"<(?:\w+:)?message[^>]*>\s*([^<]*)<", text)
        return (code.group(1).strip() if code else ""), (message.group(1).strip() if message else "")


def _check(r, what: str) -> None:
    status = r.status_code
    if status < 300:
        return
    if status < 400:
        raise OneCError(f"1C answers at another address ({r.headers.get('location') or '?'}): put that one in ONEC_ODATA_URL")
    code, message = _said(r)
    said = _scrub(message)[:300]
    if code == "20" or status == 403:                           # 20: access rights (1C's own error codes)
        raise OneCError(said or f"HTTP {status}", "access")
    if status == 401:
        raise OneCError("1C refused the user name or password: check ONEC_USER and ONEC_PASSWORD")
    if code in ("0", "1", "2", "11", "14", "21") or status in (400, 501):   # a table or a query 1C does not take
        raise OneCError(f"1C does not take this request for {what}: {said or f'HTTP {status}'}", "method")
    if status == 404 or code in ("6", "8"):
        raise OneCError(f"{what} is not in this base's OData ({said or 'HTTP 404'}): the 1C administrator adds it in "
                        "«Настройка стандартного интерфейса OData»")
    raise OneCError(f"1C answered {status} for {what}: {said or 'no reason given'}")


def _json(resource: str, query: Sequence[Tuple[str, Any]], what: str) -> Dict[str, Any]:
    r = _send(resource, [("$format", "json")] + list(query))
    _check(r, what)
    try:
        body = r.json()
    except ValueError:
        raise OneCError(f"1C did not answer in JSON for {what}: check ONEC_ODATA_URL (…/odata/standard.odata)") from None
    if not isinstance(body, dict):
        raise OneCError(f"1C answered {what} in a shape this connector does not know")
    return body


def _rows(entity_set: str, what: str, filter: Optional[str] = None, select: Optional[List[str]] = None,
          orderby: Optional[str] = None, limit: int = MAX_LINES) -> Tuple[List[Dict[str, Any]], bool]:
    """An entity set a page at a time ($top/$skip in a fixed order), at most `limit`: (rows, whether there were more).
    allowedOnly: rows an access restriction hides are left out instead of refusing the whole list."""
    out: List[Dict[str, Any]] = []
    while True:
        size = min(PAGE, limit + 1 - len(out))
        query: List[Tuple[str, Any]] = [("$top", size), ("$skip", len(out))]
        query += [("$filter", filter)] if filter else []
        query += [("$select", ",".join(select))] if select else []
        query += [("$orderby", orderby)] if orderby else []
        page = _json(entity_set, query + [("allowedOnly", "true")], what).get("value") or []
        out += page
        if len(page) < size or len(out) > limit:
            return out[:limit], len(out) > limit


# ------------------------------------------------------------------ what this base publishes

def _bare(kind: Optional[str]) -> str:
    """'Collection(StandardODATA.X)' → 'X'."""
    text = str(kind or "")
    if text.startswith("Collection(") and text.endswith(")"):
        text = text[len("Collection("):-1]
    return text.rsplit(".", 1)[-1]


def _meta() -> Dict[str, Any]:
    """$metadata (OData CSDL): entity and complex types with their properties, entity sets, functions."""
    if _state["meta"] is None:
        r = _send("$metadata", (), accept="application/xml")
        if r.status_code == 404:
            raise OneCError(f"No standard OData interface at {_base()}: check ONEC_ODATA_URL (…/odata/standard.odata) and "
                            "that the base is published with «Публиковать стандартный интерфейс OData»")
        _check(r, "$metadata")
        raw = r.content or b""
        if b"<!DOCTYPE" in raw[:4096] or b"<!ENTITY" in raw:
            raise OneCError("1C's $metadata came with a DOCTYPE: not read")
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            raise OneCError(f"{_base()} does not answer like 1C's standard OData interface ($metadata is not XML)") from None
        local = lambda tag: str(tag).rsplit("}", 1)[-1]    # noqa: E731
        types: Dict[str, List[str]] = {}
        sets: Dict[str, str] = {}
        functions: List[Dict[str, Any]] = []
        for el in root.iter():
            kind = local(el.tag)
            if kind in ("EntityType", "ComplexType"):
                types[el.get("Name") or ""] = [p.get("Name") or "" for p in el if local(p.tag) == "Property"]
            elif kind == "EntitySet":
                sets[el.get("Name") or ""] = _bare(el.get("EntityType"))
            elif kind == "FunctionImport":
                functions.append({"name": el.get("Name") or "", "returns": _bare(el.get("ReturnType")),
                                  "params": [(p.get("Name") or "", _bare(p.get("Type"))) for p in el if local(p.tag) == "Parameter"]})
        if not sets:
            raise OneCError("This 1C publishes no objects in its standard OData interface: the 1C administrator chooses them "
                            "in «Настройка стандартного интерфейса OData» (the accounting register and its chart of accounts)")
        _state["meta"] = {"types": types, "sets": sets, "functions": functions}
    return _state["meta"]


def _function(meta: Dict[str, Any], register: str, name: str) -> Optional[Dict[str, Any]]:
    """The virtual table `name` of this register (accumulation registers have a Turnovers of their own), with the
    properties of what it returns ([] when $metadata does not describe them)."""
    entity = f"AccountingRegister_{register}"
    for f in meta["functions"]:
        if f["name"] != name and not f["name"].endswith("_" + name):
            continue
        bound = [t for _, t in f["params"]] + [f["returns"], f["name"]]
        if any(t == entity or t.startswith(entity + "_") for t in bound):
            return {"props": meta["types"].get(f["returns"], []), "params": [p for p, _ in f["params"]]}
    return None


def _settings() -> Dict[str, Any]:
    """ONEC_ACCOUNTS (JSON), over ONEC_CONFIG (a package's settings, when one ever ships this connector)."""
    out: Dict[str, Any] = {}
    for var in ("ONEC_CONFIG", "ONEC_ACCOUNTS"):
        raw = os.environ.get(var, "").strip()
        if not raw:
            continue
        try:
            value = json.loads(raw)
        except ValueError:
            raise ValueError(f'{var} is not valid JSON; for example {{"expenses": ["94", "96"], "currency": "UZS"}}') from None
        if not isinstance(value, dict):
            raise ValueError(f"{var} must be a JSON object, like {{\"expenses\": [\"94\"]}}")
        out.update(value)
    for group in GROUPS:
        if group not in out:
            continue
        codes = out[group]
        codes = [c for c in codes.split(",")] if isinstance(codes, str) else codes
        if not isinstance(codes, list) or not all(isinstance(c, (str, int)) and not isinstance(c, bool) for c in codes):
            raise ValueError(f'ONEC_ACCOUNTS "{group}": a list of account codes or their first digits, like ["94", "9620"]')
        out[group] = [str(c).strip() for c in codes if str(c).strip()]
    if out.get("chart") not in (None, "", *CHARTS):
        raise ValueError(f'ONEC_ACCOUNTS "chart" is one of: {", ".join(CHARTS)}')
    return out


def _books() -> Dict[str, Any]:
    """Which register, chart of accounts, amount, text and tables this base has."""
    if _state["books"] is not None:
        return _state["books"]
    meta, cfg = _meta(), _settings()
    sets, types = meta["sets"], meta["types"]
    registers = [s[len("AccountingRegister_"):] for s in sets
                 if s.startswith("AccountingRegister_") and not s.endswith("_RecordType")]
    if not registers:
        raise OneCError("This 1C's OData has no accounting register: the 1C administrator ticks the register Хозрасчетный "
                        "(and its chart of accounts) in «Настройка стандартного интерфейса OData»")

    def props_of(name: str) -> List[str]:
        return (types.get(sets.get(f"AccountingRegister_{name}_RecordType", "")) or types.get(f"AccountingRegister_{name}_RecordType")
                or types.get(f"AccountingRegister_{name}_RowType") or [])
    wanted = str(cfg.get("register") or "").strip()
    wanted = wanted[len("AccountingRegister_"):] if wanted.startswith("AccountingRegister_") else wanted
    if wanted and wanted not in registers:
        raise OneCError(f"ONEC_ACCOUNTS register '{wanted}' is not published; the base has: {', '.join(registers)}")
    name = wanted or next((r for r in REGISTERS if r in registers), None) \
        or next((r for r in registers if "AccountDr_Key" in props_of(r)), registers[0])
    props = props_of(name)
    if props and "AccountDr_Key" not in props:
        raise OneCError(f"The register {name} has no debit and credit accounts (a register without correspondence): set "
                        f"\"register\" in ONEC_ACCOUNTS to the books' register ({', '.join(registers)})")
    records = f"AccountingRegister_{name}_RecordType"
    with_ext = _function(meta, name, "RecordsWithExtDimensions")
    if records not in sets and not with_ext:
        raise OneCError(f"The records of the register {name} are not readable in this base's OData: the 1C administrator "
                        "publishes the register in «Настройка стандартного интерфейса OData»")
    resource = str(cfg.get("resource") or "").strip() or next((x for x in RESOURCES if x in props), None) \
        or ("Сумма" if not props else None)
    if not resource or (props and resource not in props):
        raise OneCError(f"The register {name} has no amount named {resource or ' or '.join(RESOURCES)}: set \"resource\" in "
                        f"ONEC_ACCOUNTS to one of {', '.join(p for p in props if not p.endswith(('_Key', '_Type')))}")
    chart = str(cfg.get("chart_of_accounts") or "").strip()
    charts = [s for s in sets if s.startswith("ChartOfAccounts_") and (            # the charts, not their tables
        "Code" in types.get(sets[s], []) and "LineNumber" not in types.get(sets[s], []) if types.get(sets[s]) else
        s.count("_") == 1 + name.count("_"))]
    chart = f"ChartOfAccounts_{chart}" if chart and not chart.startswith("ChartOfAccounts_") else chart
    chart = chart or (f"ChartOfAccounts_{name}" if f"ChartOfAccounts_{name}" in sets else charts[0] if len(charts) == 1 else "")
    if not chart or chart not in sets:
        raise OneCError(f"The chart of accounts of the register {name} is not in this base's OData: the 1C administrator adds "
                        f"ChartOfAccounts_{name} in «Настройка стандартного интерфейса OData» (account codes come from it)")
    _state["books"] = {
        "name": name, "props": props, "records": records if records in sets else None, "with_ext": with_ext,
        "turnovers": _function(meta, name, "Turnovers"), "resource": resource, "chart": chart,
        "text": next((x for x in ((cfg.get("text"),) + TEXTS) if x and (not props or x in props)), None),
        "org_field": next((x for x in ORGS if x in props), None),
        "org": None, "org_name": str(cfg.get("organization") or "").strip() or None}
    return _state["books"]


def _accounts() -> Dict[str, Tuple[str, str]]:
    """{key: (code, name)} of the chart of accounts."""
    if _state["accounts"] is None:
        b = _books()
        rows, _ = _rows(b["chart"], "the chart of accounts", select=["Ref_Key", "Code", "Description"], orderby="Code asc",
                        limit=MAX_SUM)
        found = {str(r.get("Ref_Key")): (str(r.get("Code") or "").strip(), str(r.get("Description") or "").strip()) for r in rows}
        if not found:
            raise OneCError(f"The chart of accounts {b['chart']} came back empty: the 1C user {_env('ONEC_USER')} may lack the "
                            "right to read it", "access")
        _state["accounts"] = found
    return _state["accounts"]


def _plan() -> Dict[str, Any]:
    """The chart (uz or ru: ONEC_ACCOUNTS "chart", else guessed from the codes) and its account groups."""
    if _state["groups"] is None:
        cfg = _settings()
        codes = [c for c, _ in _accounts().values()]
        four = sum(1 for c in codes if re.fullmatch(r"\d{4}", c))
        dotted = sum(1 for c in codes if re.fullmatch(r"\d{2}(\.\d+)+", c))
        kind = cfg.get("chart") or ("uz" if four >= max(dotted, 1) else "ru")
        groups = {g: list(cfg[g] if g in cfg else CHARTS[kind][g]) for g in GROUPS}     # [] in ONEC_ACCOUNTS: none
        _state["groups"] = {"chart": kind, "groups": groups, "own": [g for g in GROUPS if g in cfg]}
    return _state["groups"]


def _group(key: Any) -> Optional[str]:
    acc = _accounts().get(str(key))
    if not acc or not acc[0]:
        return None
    groups = _plan()["groups"]
    return next((g for g in GROUPS if any(acc[0].startswith(p) for p in groups[g])), None)


def _code(key: Any) -> str:
    if not key or str(key) == NO_KEY:
        return "—"
    acc = _accounts().get(str(key))
    return (acc[0] or acc[1]) if acc else "?"


def _label(key: Any) -> str:
    code, name = _accounts().get(str(key), ("?", ""))
    return f"{code} {name}".strip()


def _currency() -> str:
    cfg = _settings()
    if cfg.get("currency"):
        return str(cfg["currency"]).strip().upper()
    if not _state["currency"]:
        sets, found = _meta()["sets"], None
        if "Constant_ВалютаРегламентированногоУчета" in sets and "Catalog_Валюты" in sets:
            try:
                body = _json("Constant_ВалютаРегламентированногоУчета", [("allowedOnly", "true")], "the books' currency")
                rows = body["value"] if isinstance(body.get("value"), list) else [body]
                key = str(rows[0].get("Value_Key") or "") if rows and isinstance(rows[0], dict) else ""
                if GUID.match(key):
                    cur = _json(f"Catalog_Валюты(guid'{key}')", [("$select", "Code,Description")], "the books' currency")
                    code, said = str(cur.get("Code") or "").strip(), str(cur.get("Description") or "").strip()
                    found = ISO.get(code.zfill(3)) if code.isdigit() else None
                    found = found or (said.upper() if re.fullmatch(r"[A-Za-z]{3}", said) else None)
            except OneCError:
                found = None                     # the chart's currency below
        _state["currency"] = found or CHARTS[_plan()["chart"]]["currency"]
    return _state["currency"]


def _org() -> Optional[str]:
    """The organization ONEC_ACCOUNTS names ("organization": its name in 1C, or its key), when the base keeps several."""
    b = _books()
    if not b["org_name"] or b["org"]:
        return b["org"]
    if not b["org_field"]:
        raise OneCError(f"The register {b['name']} has no organization to choose: leave \"organization\" out of ONEC_ACCOUNTS")
    if GUID.match(b["org_name"]):
        b["org"] = b["org_name"]
        return b["org"]
    if "Catalog_Организации" not in _meta()["sets"]:
        raise OneCError("Catalog_Организации is not in this base's OData: put the organization's key in ONEC_ACCOUNTS "
                        "\"organization\", or the 1C administrator publishes the catalog")
    name = b["org_name"].replace("'", "''")
    rows, _ = _rows("Catalog_Организации", "the organizations", filter=f"Description eq '{name}'", select=["Ref_Key", "Description"], limit=5)
    if not rows:
        raise OneCError(f"1C has no organization named '{b['org_name']}' (ONEC_ACCOUNTS \"organization\")")
    b["org"] = str(rows[0].get("Ref_Key"))
    return b["org"]


# ------------------------------------------------------------------ values

def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _money(value: Any) -> float:
    r = round(float(value or 0), 2)
    return int(r) if r == int(r) else r


def _today() -> date:
    """The company's today (company.yaml `company.timezone`), never the server's."""
    from agentco.runtime.clock import company_date
    return company_date()


def _period(period: Optional[str]) -> Tuple[str, date, date]:
    """'2026-09' → that month; '2026-09-01..2026-09-15'; '2026-09-15' → that day; '2026' → that year; empty → this
    month by the company's clock."""
    p = str(period or "").strip()
    if not p:
        p = _today().strftime("%Y-%m")
    try:
        if ".." in p:
            a, b = p.split("..", 1)
            d_from, d_to = date.fromisoformat(a.strip()), date.fromisoformat(b.strip())
        elif re.fullmatch(r"\d{4}-\d{2}", p):
            d_from = date.fromisoformat(p + "-01")
            d_to = (d_from.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        elif re.fullmatch(r"\d{4}", p):
            d_from, d_to = date(int(p), 1, 1), date(int(p), 12, 31)
        else:
            d_from = d_to = date.fromisoformat(p)
    except ValueError:
        raise ValueError(f"period must be YYYY-MM or YYYY-MM-DD..YYYY-MM-DD, not '{period}'") from None
    if d_from > d_to:
        raise ValueError("the period starts after it ends")
    return p, d_from, d_to


def _dt(day: date, end: bool = False) -> str:
    return f"datetime'{day.isoformat()}T{'23:59:59' if end else '00:00:00'}'"


def _document(kind: Any) -> Optional[str]:
    """'StandardODATA.Document_РеализацияТоваровУслуг' → 'Реализация товаров услуг'."""
    name = str(kind or "").rsplit(".", 1)[-1]
    if not name.startswith("Document_"):
        return None
    words = re.sub(r"(?<=[a-zа-яё0-9])(?=[A-ZА-ЯЁ])", " ", name[len("Document_"):]).split()
    return " ".join([words[0]] + [w.lower() for w in words[1:]]) if words else None


def _about(row: Dict[str, Any]) -> Optional[str]:
    field = _books()["text"]
    text = str(row.get(field) or "").strip() if field else ""
    doc = _document(row.get("Recorder_Type"))
    if text and doc and text.lower() != doc.lower():
        return f"{doc}: {text}"
    return text or doc or None


# ------------------------------------------------------------------ the register's records

def _records(d_from: date, d_to: date, limit: int, newest_first: bool = False,
             debit: Optional[Iterable[str]] = None) -> Tuple[List[Dict[str, Any]], bool]:
    """The period's active records (at most `limit`), only those debiting `debit` when given."""
    b, org = _books(), _org()
    debit = [k for k in (debit or []) if GUID.match(k)]
    wanted = ["Period", "LineNumber", "Active", "Recorder", "Recorder_Type", "AccountDr_Key", "AccountCr_Key",
              b["resource"], b["text"], b["org_field"]]
    select = [f for f in wanted if f and f in b["props"]] if b["props"] else None
    if b["records"]:
        flt = [f"Period ge {_dt(d_from)}", f"Period le {_dt(d_to, end=True)}", "Active eq true"]
        flt += [f"{b['org_field']} eq guid'{org}'"] if org else []
        flt += ["(" + " or ".join(f"AccountDr_Key eq guid'{k}'" for k in debit) + ")"] if debit else []
        way = "desc" if newest_first else "asc"
        rows, more = _rows(b["records"], f"the records of the register {b['name']}", filter=" and ".join(flt), select=select,
                           orderby=f"Period {way},LineNumber {way}", limit=limit)
    else:                                              # the RecordsWithExtDimensions virtual table: one call, Top rows
        cond = [f"{b['org_field']} eq guid'{org}'"] if org else []
        cond += ["(" + " or ".join(f"AccountDr_Key eq guid'{k}'" for k in debit) + ")"] if debit else []
        names = b["with_ext"]["params"]                 # as $metadata names them: OrderBy in the docs, Order in some
        order = next((p for p in ("OrderBy", "Order") if p in names), None if names else "OrderBy")
        params = [f"StartPeriod={_dt(d_from)}", f"EndPeriod={_dt(d_to, end=True)}", f"Top={limit + 1}"]
        params += [f"{order}='Period'"] if order else []
        params += [f"Condition='{' and '.join(cond)}'"] if cond else []
        data = _json(f"AccountingRegister_{b['name']}/RecordsWithExtDimensions({','.join(params)})", [],
                     f"the records of the register {b['name']}").get("value") or []
        more = len(data) > limit
        rows = [r for r in data[:limit] if r.get("Active") is not False]
        if newest_first:
            rows.reverse()
    seen, out = set(), []
    for r in rows:                                     # a page boundary between two records of the same moment
        key = (r.get("Recorder"), r.get("LineNumber"), r.get("Period"))
        if r.get("Recorder") and key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out, more


# ------------------------------------------------------------------ the answers

def _answer(capability: str, tool: str, real: Callable[..., Any], *args: Any) -> Any:
    if MODE == "mock":
        return contracts.demo(capability, tool)
    if _missing():
        return _missing()
    try:
        with _lock:
            return real(*args)
    except OneCError as exc:
        if exc.kind == "access":
            return {"needs_access": _scrub(f"the 1C user {_env('ONEC_USER')} may not read this ({exc}): give it the role "
                                           "«Удаленный доступ OData» (УдаленныйДоступOData) and read rights to the books "
                                           "(the accounting register, the chart of accounts, organizations, currencies)")}
        return {"error": _scrub(str(exc))}
    except ValueError as exc:
        return {"error": _scrub(str(exc))}
    except (KeyError, TypeError, IndexError, AttributeError) as exc:     # an answer shaped unlike any 1C we know
        return {"error": _scrub(f"1C answered in a shape this connector does not know ({type(exc).__name__}: {exc})")[:300]}


def _counted(used: Dict[str, List[str]]) -> Dict[str, Any]:
    plan = _plan()
    return {"chart": CHARTS[plan["chart"]]["name"],
            "groups": {g: plan["groups"][g] for g in GROUPS},
            "set_in_ONEC_ACCOUNTS": plan["own"],
            "accounts": {g: sorted(set(v)) for g, v in used.items()}}


def _real_journal(period: Optional[str]) -> Dict[str, Any]:
    asked, d_from, d_to = _period(period)
    b = _books()
    rows, more = _records(d_from, d_to, MAX_LINES)
    currency = _currency()
    entries = []
    for r in rows:
        amount = _money(_num(r.get(b["resource"])))
        if not amount:
            continue                                   # quantity-only records (off-balance) carry no money
        entries.append({"date": str(r.get("Period") or "")[:10], "debit": _code(r.get("AccountDr_Key")),
                        "credit": _code(r.get("AccountCr_Key")), "amount": amount, "currency": currency,
                        "description": _about(r)})
    out: Dict[str, Any] = {"period": asked, "entries": entries,
                           "source": f"1C register {b['name']}: posted documents' entries (all accounts)"}
    if more:
        out["note"] = f"Only the first {MAX_LINES} entries of the period are here: ask for a shorter period"
    return out


def _sums_from_turnovers(d_from: date, d_to: date) -> Optional[Dict[str, List[float]]]:
    """{account key: [debit, credit]} from 1C's Turnovers table, per corresponding account so that closing entries are
    left out; None when this base does not offer it, or not in that shape (then the records are added up here)."""
    b, org = _books(), _org()
    t = b["turnovers"]
    if not t:
        return None
    acc, bal = "Account_Key", "BalancedAccount_Key"
    dr, cr = f"{b['resource']}TurnoverDr", f"{b['resource']}TurnoverCr"
    if t["props"] and not {acc, bal, dr, cr} <= set(t["props"]):
        return None
    params = [f"StartPeriod={_dt(d_from)}", f"EndPeriod={_dt(d_to, end=True)}"]
    params += [f"Condition='{b['org_field']} eq guid'{org}''"] if org else []
    try:
        data = _json(f"AccountingRegister_{b['name']}/Turnovers({','.join(params)})", [("$select", f"{acc},{bal},{dr},{cr}")],
                     "the Turnovers table").get("value") or []
    except OneCError as exc:
        if exc.kind == "method":
            return None
        raise
    sums: Dict[str, List[float]] = {}
    for row in data:
        if not isinstance(row, dict) or (row.get(bal) and _group(row.get(bal)) == "closing"):
            continue
        s = sums.setdefault(str(row.get(acc)), [0.0, 0.0])
        s[0] += _num(row.get(dr))
        s[1] += _num(row.get(cr))
    return sums


def _sums_from_records(d_from: date, d_to: date) -> Dict[str, List[float]]:
    b = _books()
    rows, more = _records(d_from, d_to, MAX_SUM)
    if more:
        raise OneCError(f"1C did not add these up (no Turnovers table in its OData) and the period has over {MAX_SUM} entries: "
                        "ask for a shorter period")
    sums: Dict[str, List[float]] = {}
    for r in rows:
        debit, credit, amount = str(r.get("AccountDr_Key")), str(r.get("AccountCr_Key")), _num(r.get(b["resource"]))
        if _group(credit) != "closing":
            sums.setdefault(debit, [0.0, 0.0])[0] += amount
        if _group(debit) != "closing":
            sums.setdefault(credit, [0.0, 0.0])[1] += amount
    return sums


def _real_pnl(period: Optional[str]) -> Dict[str, Any]:
    asked, d_from, d_to = _period(period)
    sums = _sums_from_turnovers(d_from, d_to)
    how = "1C's Turnovers table"
    if sums is None:
        sums, how = _sums_from_records(d_from, d_to), "the register's records, added up here"
    accounts = _accounts()
    revenue = cost = 0.0
    spent: Dict[str, float] = {}
    used: Dict[str, List[str]] = {"revenue": [], "cost_of_sales": [], "expenses": []}
    for key, (debit, credit) in sums.items():
        group = _group(key)
        if group == "revenue":
            value = credit - debit
            revenue += value
        elif group in ("cost_of_sales", "expenses"):
            value = debit - credit
            if group == "cost_of_sales":
                cost += value
            else:
                name = accounts[key][1] or accounts[key][0]
                spent[name] = spent.get(name, 0.0) + value
        else:
            continue
        if round(value, 2):
            used[group].append(_label(key))
    closing = ", ".join(_plan()["groups"]["closing"]) or "none"
    return {"period": asked, "currency": _currency(), "revenue": _money(revenue), "cost_of_sales": _money(cost),
            "expenses": [{"category": n, "amount": _money(v)} for n, v in sorted(spent.items(), key=lambda kv: -kv[1]) if round(v, 2)],
            "net_profit": _money(revenue - cost - sum(spent.values())),
            "counted": _counted(used),
            "note": f"From the posted entries of the 1C register {_books()['name']} ({how}); period-end closing entries "
                    f"against {closing} are left out. Revenue is credit less debit of its accounts, costs and expenses debit "
                    "less credit. Account groups can be changed in ONEC_ACCOUNTS."}


def _real_expenses(period: Optional[str], category: Optional[str]) -> Dict[str, Any]:
    asked, d_from, d_to = _period(period)
    b, accounts = _books(), _accounts()
    mine = [k for k in accounts if _group(k) == "expenses"]
    want = str(category or "").strip().lower()
    if want:                                          # a category that names expense accounts: only theirs
        named = [k for k in mine if want in accounts[k][1].lower() or accounts[k][0].startswith(want)]
        if named:
            mine, want = named, ""
    result: Dict[str, Any] = {"period": asked, "currency": _currency(), "total": 0, "expenses": []}
    if not mine:
        result["note"] = "No account of this chart is in the expenses groups: set them in ONEC_ACCOUNTS"
        result["counted"] = _counted({"expenses": []})
        return result
    keys = set(mine)
    rows, more = _records(d_from, d_to, MAX_EXPENSES if len(mine) <= MAX_KEYS else MAX_SUM, newest_first=True,
                          debit=mine if len(mine) <= MAX_KEYS else None)
    out, used = [], []
    for r in rows:
        debit, credit = str(r.get("AccountDr_Key")), str(r.get("AccountCr_Key"))
        if debit not in keys or _group(credit) in ("expenses", "closing"):      # a move between expense accounts, a closing
            continue
        amount = _money(_num(r.get(b["resource"])))
        about, what = _about(r), accounts[debit][1] or accounts[debit][0]
        if not amount or (want and want not in what.lower() and want not in (about or "").lower()):
            continue
        out.append({"date": str(r.get("Period") or "")[:10], "category": what, "amount": amount, "description": about,
                    "employee": None, "status": "paid" if _group(credit) in ("cash", "bank") else "accrued",
                    "account": accounts[debit][0], "credit": _code(credit)})
        used.append(_label(debit))
    more = more or len(out) > MAX_EXPENSES
    result.update({"total": _money(sum(x["amount"] for x in out[:MAX_EXPENSES])), "expenses": out[:MAX_EXPENSES],
                   "counted": _counted({"expenses": used})})
    result["note"] = ("Debits of the expense accounts, from the 1C register's posted entries; status paid = paid straight "
                      "from cash or bank, accrued = owed (suppliers, salaries…). Who spent it is not in the books (null).")
    if more:
        result["note"] += f" Only {MAX_EXPENSES} of the period's expenses are here: ask for a shorter period."
    return result


def journal_export(period):
    """Journal entries for a period (debit, credit, amount, description)."""
    return _answer("accounting", "journal_export", _real_journal, period)


def profit_and_loss(period):
    """Profit and loss for a period: revenue, cost of sales, expenses by category, net profit."""
    return _answer("accounting", "profit_and_loss", _real_pnl, period)


def expenses(period, category=None):
    """Expenses recorded for a period, one by one."""
    return _answer("accounting", "expenses", _real_expenses, period, category)


# ------------------------------------------------------------------ explore

# What an agent may read when the questions above do not reach it (agentco/explore.py): the same standard OData
# interface, GET only — the names this base publishes ($metadata), one entity set or one of a register's virtual tables
# with OData's query options, one object by its key. Only catalogs, documents, charts of accounts, registers and
# constants that $metadata lists (checked here: their names differ by base, so no fixed list can hold them). Never read
# here, whatever is asked: names with a password, token or secret in them, the safe storage (БезопасноеХранилищеДанных)
# and people's identity documents (ДокументыФизическихЛиц, passports); bank account numbers (НомерСчета) show only
# their first and last digits and are not searched. Virtual table arguments never hold a "/" (no other path).
KINDS = ("Catalog_", "Document_", "ChartOfAccounts_", "AccumulationRegister_", "AccountingRegister_",
         "InformationRegister_", "Constant_")
TABLES = {"AccumulationRegister_": ("Balance", "Turnovers", "BalanceAndTurnovers"),
          "AccountingRegister_": ("Balance", "Turnovers", "BalanceAndTurnovers"),
          "InformationRegister_": ("SliceLast", "SliceFirst")}
TABLE_ARGS = ("Period", "StartPeriod", "EndPeriod", "Condition", "Dimensions", "AccountCondition",
              "BalancedAccountCondition", "ExtraDimensions", "BalancedExtraDimensions")
OPTIONS = ("$filter", "$select", "$orderby", "$expand", "$top", "$skip")
HIDDEN = re.compile(r"пароль|password|токен|token|секрет|secret|безопасноехранилище|safestorage|документыфизическихлиц|"
                    r"паспорт|passport|удостоверяющ|"
                    # people's personal data, never (the owner's rule, 2026-10-14): individuals' records and the
                    # fields that identify or describe a person (an organisation's ИНН stays: it is the company's)
                    r"физическиелица|физическихлиц|персональн|датарождения|месторождения|пинфл|pinfl|снилс|инпс|"
                    r"(?<![а-яё])пол(?![а-яё])|семейноеположение|гражданств|адреспроживания|адресрегистрации|"
                    r"домашнийтелефон|личныйтелефон|личнаяпочта|зарплат|оклад|больничн|инвалидн|"
                    r"birth|gender|marital|salary|wage", re.I)
BANK = re.compile(r"НомерСчета(?!Фактур)|AccountNumber", re.I)               # not an invoice's number (СчетФактура)
EXPLORE_TOP = 100
EXPLORE = [
    {"id": "entities", "method": "GET", "path": "/$metadata",
     "about": "what this base publishes: catalogs, documents (and their lines), charts of accounts, registers and their "
              "virtual tables, constants; with name: that one's fields",
     "params": {"kind": "Catalog | Document | ChartOfAccounts | AccumulationRegister | AccountingRegister | "
                        "InformationRegister | Constant", "search": "part of a name, e.g. Контрагент",
                "name": "one name from the list: its fields and virtual tables", "$skip": "0, 50 …"}},
    {"id": "read", "method": "GET", "path": "/read",
     "about": "rows of one entity set (catalog items, documents, a document's lines, register records, a constant) or "
              "of a register's virtual table (Balance, Turnovers, BalanceAndTurnovers; information registers: "
              "SliceLast, SliceFirst)",
     "params": {"entity": "a name from entities, e.g. Document_РеализацияТоваровУслуг",
                "table": "a register's virtual table: Balance | Turnovers | BalanceAndTurnovers | SliceLast | SliceFirst",
                "Period": "Balance/SliceLast: YYYY-MM-DD", "StartPeriod": "YYYY-MM-DD", "EndPeriod": "YYYY-MM-DD",
                "Condition": "a virtual table's filter by keys, e.g. Склад_Key eq guid'…'",
                "Dimensions": "a virtual table's dimensions, e.g. Номенклатура",
                "$filter": "e.g. Date ge datetime'2026-10-01T00:00:00' and Posted eq true",
                "$select": "Ref_Key,Number,Date,СуммаДокумента", "$orderby": "Date desc", "$expand": "Контрагент",
                "$top": "≤ 100 (default 20)", "$skip": "0, 20 …"}},
    {"id": "one", "method": "GET", "path": "/one", "about": "one catalog item, document or account by its key (Ref_Key)",
     "params": {"entity": "Catalog_…, Document_… or ChartOfAccounts_…", "key": "its Ref_Key (a GUID)",
                "$select": "fields", "$expand": "links to read with it"}},
]


def _x_mask(value: Any) -> Any:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if not digits:
        return value
    return f"{digits[:4]} {digits[4:8]} **** {digits[-4:]}" if len(digits) >= 8 else "****"


def _x_clean(value: Any) -> Any:
    """1C's answer without OData's own links, hidden fields left out, bank account numbers masked."""
    if isinstance(value, dict):
        out: Dict[str, Any] = {}
        for k, v in value.items():
            k = str(k)
            if k.startswith("odata.") or "@" in k or HIDDEN.search(k):
                continue
            out[k] = _x_mask(v) if BANK.search(k) and isinstance(v, (str, int)) else _x_clean(v)
        return out
    if isinstance(value, list):
        return [_x_clean(v) for v in value]
    return value


def _x_allowed(name: str) -> bool:
    return name.startswith(KINDS) and not HIDDEN.search(name)


def _x_entity(name: Any) -> str:
    """An entity set this base publishes, of an allowed kind."""
    entity = str(name or "").strip()
    if not entity:
        raise ValueError("entity: a name from explore entities, e.g. Catalog_Контрагенты")
    if not _x_allowed(entity):
        raise ValueError(f"{entity[:120]} is not read here: only catalogs, documents, charts of accounts, registers and "
                         "constants, never passwords, tokens or identity documents")
    if entity not in _meta()["sets"]:
        raise ValueError(f"{entity[:120]} is not in this base's OData: explore entities lists what is")
    return entity


def _x_kind(entity: str) -> str:
    return next(k for k in KINDS if entity.startswith(k))


def _x_tables(entity: str) -> List[str]:
    """The virtual tables $metadata lists for this register (the ones read here)."""
    meta, kind = _meta(), _x_kind(entity)
    found = []
    for t in TABLES.get(kind, ()):
        for f in meta["functions"]:
            if f["name"] != t and not f["name"].endswith("_" + t):
                continue
            bound = [x for _, x in f["params"]] + [f["returns"], f["name"]]
            if any(x == entity or x.startswith(entity + "_") for x in bound):
                found.append(t)
                break
    return found


def _x_params(params: Dict[str, Any]) -> Dict[str, Any]:
    """Parameter names as 1C writes them, whatever their case; $filter or filter alike."""
    names = {n.lower(): n for n in ("entity", "table", "kind", "search", "name", "key") + TABLE_ARGS}
    names.update({o: o for o in OPTIONS})
    names.update({o[1:]: o for o in OPTIONS})
    names["ref_key"] = "key"
    out: Dict[str, Any] = {}
    for k, v in (params or {}).items():
        canon = names.get(str(k).strip().lower())
        if canon is None:
            raise ValueError(f"unknown parameter {str(k)[:40]}: explore lists each endpoint's parameters")
        out[canon] = v
    return out


def _x_int(value: Any, name: str, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} is a whole number") from None
    if number < low:
        raise ValueError(f"{name} is at least {low}")
    return min(number, high)


def _x_options(p: Dict[str, Any], allowed: Sequence[str]) -> List[Tuple[str, Any]]:
    """OData's query options, checked: nothing hidden named, no search by a bank account number."""
    query: List[Tuple[str, Any]] = []
    for opt in ("$filter", "$select", "$orderby", "$expand"):
        value = p.pop(opt, None)
        if value in (None, "", []):
            continue
        if opt not in allowed:
            raise ValueError(f"{opt} is not taken here")
        text = ",".join(map(str, value)) if isinstance(value, list) else str(value)
        if len(text) > 2000:
            raise ValueError(f"{opt} is too long")
        if HIDDEN.search(text):
            raise ValueError(f"{opt} names what is not read here (passwords, tokens, identity documents)")
        if opt in ("$filter", "$orderby") and BANK.search(text):
            raise ValueError(f"{opt}: bank account numbers are not searched here")
        query.append((opt, text))
    return query


def _x_arg(name: str, value: Any) -> str:
    """One argument of a virtual table, as 1C's OData writes it."""
    text = str(value if value is not None else "").strip()
    if name in ("Period", "StartPeriod", "EndPeriod"):
        m = re.fullmatch(r"datetime'(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})'", text) or \
            re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:T(\d{2}:\d{2}:\d{2}))?", text)
        if not m:
            raise ValueError(f"{name}: a date, YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS")
        return f"datetime'{m.group(1)}T{m.group(2) or ('23:59:59' if name == 'EndPeriod' else '00:00:00')}'"
    if not text or "/" in text or "\\" in text or len(text) > 1000:
        raise ValueError(f"{name}: a condition or names, without '/'")
    if HIDDEN.search(text) or BANK.search(text):
        raise ValueError(f"{name} names what is not read or searched here")
    return text if len(text) >= 2 and text[0] == text[-1] == "'" else f"'{text}'"


def _x_entities(p: Dict[str, Any]) -> Dict[str, Any]:
    meta = _meta()
    name = p.pop("name", None)
    if name not in (None, ""):
        if p:
            raise ValueError("entities with name takes nothing else")
        entity = _x_entity(name)
        out: Dict[str, Any] = {"entity": entity,
                               "fields": [x for x in meta["types"].get(meta["sets"][entity], []) if not HIDDEN.search(x)]}
        if _x_kind(entity) in TABLES:
            listed = _x_tables(entity)
            out["tables"] = listed or list(TABLES[_x_kind(entity)])
            if not listed:
                out["tables_note"] = "this base's $metadata does not list them: 1C answers whether it offers them"
        return out
    kind = str(p.pop("kind", "") or "").strip().rstrip("_")
    if kind and f"{kind}_" not in KINDS:
        raise ValueError(f"kind is one of: {', '.join(k.rstrip('_') for k in KINDS)}")
    want = str(p.pop("search", "") or "").strip().lower()
    skip = _x_int(p.pop("$skip", 0), "$skip", 0, 10 ** 6)
    if p:
        raise ValueError(f"unknown parameter {', '.join(p)}: entities takes kind, search, name, $skip")
    from agentco.explore import MAX_ITEMS
    names = sorted(s for s in meta["sets"] if _x_allowed(s) and s.startswith(f"{kind}_" if kind else KINDS) and want in s.lower())
    page = names[skip:skip + MAX_ITEMS]
    out = {"entities": page, "total": len(names), "skip": skip}
    tables = {n: t for n in page if _x_kind(n) in TABLES for t in [_x_tables(n)] if t}
    if tables:
        out["tables"] = tables
    if skip + len(page) < len(names):
        out["next"] = f"$skip {skip + len(page)}, or kind and search for fewer"
    return out


def _x_read(p: Dict[str, Any]) -> Dict[str, Any]:
    raw, table = str(p.pop("entity", "") or ""), p.pop("table", None)
    if "/" in raw:
        raw, table = raw.split("/", 1)
    entity = _x_entity(raw)
    if table not in (None, ""):
        kind = _x_kind(entity)
        if str(table) not in TABLES.get(kind, ()):
            choices = ", ".join(TABLES.get(kind, ())) or "none (only registers have them)"
            raise ValueError(f"table of {entity}: one of {choices}")
        table = str(table)
    args = [f"{a}={_x_arg(a, p.pop(a))}" for a in TABLE_ARGS if a in p]
    if args and not table:
        raise ValueError(f"{', '.join(a.split('=')[0] for a in args)}: only for a register's virtual table (table)")
    constant = entity.startswith("Constant_")
    top = _x_int(p.pop("$top", 20), "$top", 1, EXPLORE_TOP)
    skip = _x_int(p.pop("$skip", 0), "$skip", 0, 10 ** 9)
    query = [] if constant else [("$top", top)] + ([("$skip", skip)] if skip else [])
    query += _x_options(p, OPTIONS)
    if p:
        raise ValueError(f"unknown parameter {', '.join(p)} for read")
    resource = f"{entity}/{table}({','.join(args)})" if table else entity
    query += [] if table else [("allowedOnly", "true")]           # only entity sets take it, not virtual tables
    body = _json(resource, query, entity + (f"/{table}" if table else ""))
    rows = body["value"] if isinstance(body.get("value"), list) else [body]
    out: Dict[str, Any] = {"entity": entity + (f"/{table}" if table else ""), "rows": _x_clean(rows), "returned": len(rows)}
    if not constant:
        out.update({"top": top, "skip": skip})
    return out


def _x_one(p: Dict[str, Any]) -> Dict[str, Any]:
    entity = _x_entity(p.pop("entity", None))
    if not entity.startswith(("Catalog_", "Document_", "ChartOfAccounts_")):
        raise ValueError("one reads a catalog item, a document or an account by its key; registers and constants: read")
    key = str(p.pop("key", "") or "").strip()
    key = key[len("guid'"):-1] if key.startswith("guid'") and key.endswith("'") else key
    if not GUID.match(key):
        raise ValueError("key: the object's Ref_Key, a GUID like 3f2b…-…")
    query = _x_options(p, ("$select", "$expand"))
    if p:
        raise ValueError(f"unknown parameter {', '.join(p)}: one takes entity, key, $select, $expand")
    return {"entity": entity, "object": _x_clean(_json(f"{entity}(guid'{key}')", query, entity))}


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    """One explore call as 1C's OData: a GET (never anything else) of a checked name with checked options."""
    if method != "GET":
        raise ValueError("1C is only read here (GET)")
    call = {"/$metadata": _x_entities, "/read": _x_read, "/one": _x_one}.get(path)
    if call is None:
        raise ValueError(f"no such read in 1C: {path}")
    return call(_x_params(params))


def explore(endpoint=None, params=None):
    """Read what the questions above do not give, from EXPLORE only (agentco/explore.py)."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    try:
        with _lock:
            return ex.run("1C", EXPLORE, _explore_fetch, endpoint, params, MODE)
    except OneCError as exc:
        if exc.kind == "access":
            return {"needs_access": _scrub(f"the 1C user {_env('ONEC_USER')} may not read this ({exc}): give it read "
                                           "rights to it in 1C")}
        return {"error": _scrub(str(exc))}
    except ValueError as exc:
        return {"error": _scrub(str(exc))}
    except (KeyError, TypeError, IndexError, AttributeError) as exc:     # an answer shaped unlike any 1C we know
        return {"error": _scrub(f"1C answered in a shape this connector does not know ({type(exc).__name__}: {exc})")[:300]}


TOOLS = {"journal_export": journal_export, "profit_and_loss": profit_and_loss, "expenses": expenses, "explore": explore}
