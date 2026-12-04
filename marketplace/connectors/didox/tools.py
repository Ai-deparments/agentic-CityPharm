"""Didox (e-invoices): it answers the einvoice contract (marketplace/capabilities/einvoice.yaml).

DIDOX_MODE=mock   the contract's demo answers, marked "demo": true, so departments work before Didox is connected.
DIDOX_MODE=real   Didox's partner API, built from its docs (https://api-docs.didox.uz/ru/home, /ru/integrators-documents,
                  /ru/integrators-catalogs; read 13.10.2026); verify with ./bin/agentco check didox --real before relying on it.
                  - every call carries Partner-Authorization: DIDOX_PARTNER_TOKEN (from Didox's account manager)
                  - sign-in: POST /v1/auth/{COMPANY_TIN}/password/ru {"password": DIDOX_PASSWORD} → a user token (a UUID,
                    valid 360 minutes), sent as the user-key header; kept 350 minutes, and a 401 signs in once more.
                    Didox locks the account after wrong passwords (3 a minute: 10 minutes; 10: a day; 25: for good), so a
                    sign-in is never retried: a refused one is not tried again until COMPANY_TIN, DIDOX_PASSWORD or the
                    partner token change (or the runtime restarts), and one Didox did not answer waits 10 minutes.
                  - invoices: GET /v2/documents with owner (0 incoming, 1 outgoing), doctype (002 invoice, 008 pharmaceutical
                    invoice, 023 hybrid invoice), docDateFromCreated/docDateToCreated (the document's date), page and limit
                    (at most 100). Without status Didox lists 1, 2, 3, 4, 6, 8 and 40, not drafts or deleted ones.
                  - DIDOX_API_URL: another address (the test server https://testapi3.didox.uz); production by default.

Only reads: nothing is created, signed, sent, rejected or deleted in Didox, and nothing is stored. Money in whole sums.
"""

from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from agentco import contracts

MODE = os.environ.get("DIDOX_MODE", "mock")
PRODUCTION = "https://api-partners.didox.uz"
ENV = ("DIDOX_PARTNER_TOKEN", "COMPANY_TIN", "DIDOX_PASSWORD")
SECRET = ("DIDOX_PARTNER_TOKEN", "DIDOX_PASSWORD")
PAGE = 100                    # Didox's largest page
MAX_PAGES = 20                # per direction and kind of invoice: 2,000 invoices (an answer says when there were more)
TOKEN_LIFE = 350 * 60         # Didox's user token lives 360 minutes
SILENT_WAIT = 600             # a sign-in Didox did not answer: the next one not before 10 minutes
RESIGN_AFTER = 300            # a 401 signs in again only with a token older than this (never in a loop)
INVOICE_TYPES = ("002", "008", "023")      # invoice, pharmaceutical invoice, hybrid invoice (/ru/integrators-documents)
STATUS = {                    # invoice statuses (/ru/integrators-catalogs, "6. Статусы документов", СФ)
    0: ("draft", "draft"),
    1: ("sent", "waiting for the partner's signature"),
    2: ("sent", "waiting for your signature"),
    3: ("signed", "signed"),
    4: ("rejected", "rejected"),
    5: ("cancelled", "deleted"),
    6: ("sent", "waiting for the agent's signature"),
    8: ("signed", "signed by the agent"),
    40: ("cancelled", "invalid"),
    50: ("cancelled", "annulled by the tax committee"),
    55: ("cancelled", "draft deleted"),
    60: ("sent", "waiting for the agent's signature"),
    210: ("sent", "sent"),                                 # the hybrid invoice's own (same page, its tab)
    240: ("accepted by the responsible person", "accepted by the responsible person"),
    250: ("goods returned", "goods returned"),
    260: ("delivered to the recipient", "delivered to the recipient"),
}


class DidoxError(RuntimeError):
    pass


_session: Dict[str, Any] = {"token": None, "until": 0.0, "since": 0.0, "key": None}
_refused: Dict[str, str] = {}                              # keys Didox refused → why (never tried again)
_silent: Dict[str, Any] = {"key": None, "until": 0.0}      # a sign-in Didox did not answer
_lock = threading.Lock()


def _today() -> date:
    """The company's today (company.yaml `company.timezone`), never the server's or UTC."""
    from agentco.runtime.clock import company_date
    return company_date()


def _base() -> str:
    return (os.environ.get("DIDOX_API_URL") or PRODUCTION).strip().rstrip("/")


def _missing() -> Optional[Dict[str, Any]]:
    needs = [k for k in ENV if not os.environ.get(k, "").strip()]
    if not needs:
        return None
    return {"error": f"Didox is not connected yet: {', '.join(needs)} missing in .env", "needs": needs}


def _clean(text: str) -> str:
    """Never a key or the password in what anyone reads."""
    for name in SECRET:
        value = os.environ.get(name, "")
        if len(value) >= 3:
            text = text.replace(value, "***")
    return text


def _key() -> str:
    """Which keys a sign-in uses, as a hash kept only in memory: a refused password is known again without keeping it."""
    raw = "\0".join([_base()] + [os.environ.get(k, "").strip() for k in ENV])
    return hashlib.sha256(raw.encode()).hexdigest()


def _body(r) -> Dict[str, Any]:
    try:
        data = r.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {"data": data}


def _why(r) -> str:
    data = _body(r)
    inner = data.get("data") if isinstance(data.get("data"), dict) else {}
    said = data.get("message") or data.get("error") or inner.get("message") or (r.text or "").strip() or f"HTTP {r.status_code}"
    return _clean(str(said))[:200]


def _refusal(r, tin: str) -> str:
    why, code = _why(r), r.status_code
    again = "It is not tried again until it is changed (or the runtime restarts): Didox locks the account after repeated wrong passwords."
    if code == 422 and "regist" in why.lower():
        return f"Didox does not know the TIN {tin} ({why}): check COMPANY_TIN. {again}"
    if code == 422:
        return f"Didox refused the password for TIN {tin} ({why}): check DIDOX_PASSWORD in Didox and save the right one. {again}"
    if code == 423:
        return f"Didox has locked this account ({why}): Didox support unlocks it (t.me/Didox_account). No sign-in is tried until DIDOX_PASSWORD changes or the runtime restarts."
    if code == 429:
        return f"Didox says there were too many sign-ins ({why}): wait, then check DIDOX_PASSWORD. No sign-in is tried until it changes or the runtime restarts."
    if code in (401, 403):
        return f"Didox refused the sign-in ({code}: {why}): check DIDOX_PARTNER_TOKEN and DIDOX_PASSWORD. {again}"
    return f"Didox refused the sign-in ({code}: {why}): check COMPANY_TIN, DIDOX_PASSWORD and DIDOX_PARTNER_TOKEN. {again}"


def _sign_in() -> None:
    """One sign-in with the company's password, never repeated by itself (the caller holds _lock)."""
    import httpx
    key, now = _key(), time.time()
    if key in _refused:
        raise DidoxError(_refused[key])
    if _silent["key"] == key and now < _silent["until"]:
        raise DidoxError(f"Didox did not answer the last sign-in: the next one is tried in {int(_silent['until'] - now) // 60 + 1} min")
    tin = os.environ.get("COMPANY_TIN", "").strip()
    if not re.fullmatch(r"\d{9}|\d{14}", tin):
        raise DidoxError("COMPANY_TIN must be the company's 9-digit TIN (a sole trader: the 14-digit PINFL): fix it in .env (no sign-in was tried)")
    headers = {"Partner-Authorization": os.environ.get("DIDOX_PARTNER_TOKEN", "").strip(), "Accept": "application/json"}
    try:
        r = httpx.request("POST", f"{_base()}/v1/auth/{tin}/password/ru", json={"password": os.environ.get("DIDOX_PASSWORD", "")},
                          headers=headers, timeout=30)
    except httpx.HTTPError as exc:
        _silent.update(key=key, until=now + SILENT_WAIT)
        raise DidoxError(f"Didox did not answer the sign-in ({type(exc).__name__}): the next one is tried in 10 minutes at the earliest") from None
    if r.status_code >= 500:
        _silent.update(key=key, until=now + SILENT_WAIT)
        raise DidoxError(f"Didox could not sign in just now ({r.status_code}: {_why(r)}): the next one is tried in 10 minutes at the earliest")
    token = _body(r).get("token") if r.status_code < 400 else None
    if not token:
        _refused[key] = _refusal(r, tin) if r.status_code >= 400 else "Didox answered the sign-in without a token: check COMPANY_TIN and DIDOX_PASSWORD (not tried again until they change)"
        raise DidoxError(_refused[key])
    _session.update(token=str(token), until=now + TOKEN_LIFE, since=now, key=key)


def _send(path: str, params: Dict[str, Any]):
    import httpx
    headers = {"Partner-Authorization": os.environ.get("DIDOX_PARTNER_TOKEN", "").strip(), "user-key": _session["token"],
               "Accept": "application/json"}
    params = {k: v for k, v in params.items() if v not in (None, "")}
    r = None
    for attempt in range(4):
        try:
            r = httpx.request("GET", _base() + path, params=params, headers=headers, timeout=60)
        except httpx.HTTPError as exc:
            raise DidoxError(f"Didox did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)                         # a growing pause after a 429 (reading only; never a sign-in)
    return r


def _get(path: str, params: Dict[str, Any]) -> Dict[str, Any]:
    with _lock:
        if not _session["token"] or time.time() > _session["until"] or _session["key"] != _key():
            _session.update(token=None)
            _sign_in()
        r = _send(path, params)
        if r.status_code == 401 and time.time() - _session["since"] > RESIGN_AFTER:     # the token ran out early: once
            _session.update(token=None)
            _sign_in()
            r = _send(path, params)
    if r.status_code >= 400:
        raise DidoxError(f"Didox answered {r.status_code}: {_why(r)}")
    return _body(r)


def _documents(params: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], bool]:
    """Every page of GET /v2/documents (at most MAX_PAGES), and whether that was all of it."""
    out: List[Dict[str, Any]] = []
    for page in range(1, MAX_PAGES + 1):
        data = _get("/v2/documents", dict(params, page=page, limit=PAGE))
        rows = [r for r in (data.get("data") or []) if isinstance(r, dict)]
        out += rows
        total = data.get("total")
        if len(rows) < PAGE or (isinstance(total, int) and len(out) >= total):
            return out, True
    return out, False


def _sum(value: Any) -> Optional[int]:
    """A sum in whole soums ("4 424,50" and 4424.5 → 4425), or None."""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).replace(" ", "").replace(" ", "").replace(",", ".")
    try:
        return int(Decimal(text).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError):
        return None


def _dates(date_from: Optional[str], date_to: Optional[str]) -> Tuple[date, date]:
    d_to = date.fromisoformat(date_to) if date_to else _today()
    d_from = date.fromisoformat(date_from) if date_from else d_to - timedelta(days=29)     # the last 30 days
    if d_from > d_to:
        raise ValueError("date_from is after date_to")
    return d_from, d_to


def _invoice(row: Dict[str, Any], direction: str) -> Dict[str, Any]:
    code = row.get("doc_status")
    try:
        code = int(code)
    except (TypeError, ValueError):
        pass
    status, detail = STATUS.get(code, (f"status {code}", f"Didox status {code}"))
    amount = _sum(row.get("total_delivery_sum_with_vat"))
    if amount is None:
        amount = (_sum(row.get("total_delivery_sum")) or 0) + (_sum(row.get("total_vat_sum")) or 0)
    return {"id": str(row.get("doc_id") or row.get("_id") or row.get("id") or ""),
            "number": str(row["name"]) if row.get("name") not in (None, "") else None,
            "date": str(row.get("doc_date") or row.get("created") or "")[:10],
            "direction": direction,
            "counterparty": row.get("partnerCompany") or None,
            "tin": str(row["partnerTin"]) if row.get("partnerTin") else None,
            "amount": amount, "vat": _sum(row.get("total_vat_sum")), "status": status, "status_detail": detail}


def _summary(invoices: List[Dict[str, Any]], d_from: date, d_to: date, directions: List[str], complete: bool) -> Dict[str, Any]:
    """The answer: newest first, with the totals per direction and status counted here (never added up by the AI)."""
    invoices.sort(key=lambda i: (i["date"], i["number"] or "", i["id"]), reverse=True)
    totals: Dict[str, Dict[str, Dict[str, Any]]] = {d: {} for d in directions}
    for inv in invoices:
        t = totals.setdefault(inv["direction"], {}).setdefault(inv["status"], {"count": 0, "amount": 0, "vat": 0})
        t["count"] += 1
        t["amount"] += inv["amount"]
        t["vat"] += inv["vat"] or 0
    out = {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "invoices": invoices, "totals": totals, "complete": complete}
    if not complete:
        out["note"] = f"more invoices than one answer reads ({PAGE * MAX_PAGES} per direction and kind): ask for a shorter period"
    return out


def _real_list_invoices(direction=None, date_from=None, date_to=None) -> Dict[str, Any]:
    if direction not in (None, "", "incoming", "outgoing"):
        return {"error": "direction is incoming or outgoing"}
    d_from, d_to = _dates(date_from, date_to)
    directions = [direction] if direction else ["incoming", "outgoing"]
    found: Dict[str, Dict[str, Any]] = {}
    complete = True
    for way in directions:
        for doctype in INVOICE_TYPES:
            rows, whole = _documents({"owner": 1 if way == "outgoing" else 0, "doctype": doctype,
                                      "docDateFromCreated": d_from.isoformat(), "docDateToCreated": d_to.isoformat()})
            complete = complete and whole
            for row in rows:
                if str(row.get("doctype") or doctype) != doctype:          # only what was asked for, whatever the filter did
                    continue
                inv = _invoice(row, way)
                if inv["id"] and d_from.isoformat() <= inv["date"] <= d_to.isoformat():
                    found[f"{way}:{inv['id']}"] = inv
    return _summary(list(found.values()), d_from, d_to, directions, complete)


def _real(fn, *args) -> Dict[str, Any]:
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        return fn(*args)
    except DidoxError as exc:
        return {"error": str(exc)}
    except ValueError as exc:
        return {"error": f"Didox: {exc} (dates are YYYY-MM-DD)"}


def list_invoices(direction=None, date_from=None, date_to=None):
    """Invoices for a date range (default the last 30 days): incoming or outgoing, counterparty, amount, VAT, status."""
    if MODE == "mock":
        return contracts.demo("einvoice", "list_invoices")
    return _real(_real_list_invoices, direction, date_from, date_to)


# What an agent may read when list_invoices does not reach it (agentco/explore.py): Didox's partner API read endpoints
# (https://api-docs.didox.uz/ru/integrators-documents, -profile, -utils, -catalogs; read 14.10.2026), GET only. Nothing
# that creates, edits, signs, sends, rejects, returns or deletes is listed. Every read goes through _get: the same user
# token, and a refused password is never tried again (Didox locks the account), from here as from list_invoices.
LANG = ["ru", "uz"]
EXPLORE = [
    {"id": "documents", "method": "GET", "path": "/v2/documents",
     "about": "the company's documents of every kind: number (name), date, status, partner, sums, doc_id",
     "params": {"owner": "0 incoming, 1 outgoing (the default)", "status": "codes, comma-separated: 0 draft, 1 waiting for the partner, "
                "2 waiting for you, 3 signed, 4 rejected, 5 deleted, 40 invalid, 60 waiting for the agent",
                "doctype": "002 invoice, 008 pharmaceutical invoice, 023 hybrid invoice, 041 waybill (TTN), 005 act of work done, "
                "006/062 power of attorney, 007 contract, 000 free-form, 052 reconciliation act, 054 handover act",
                "partner": "the partner's TIN", "name": "document number", "sum": "amount",
                "docDateFromCreated": "YYYY-MM-DD (the document's date)", "docDateToCreated": "YYYY-MM-DD",
                "dateFromUpdated": "YYYY-MM-DD", "dateToUpdated": "YYYY-MM-DD", "signDateFrom": "YYYY-MM-DD", "signDateTo": "YYYY-MM-DD",
                "contractName": "contract number", "contractDate": "YYYY-MM-DD", "page": "1, 2 …", "limit": "≤ 100 (default 20)"}},
    {"id": "document_counts", "method": "GET", "path": "/v2/documents/statistics/all",
     "about": "how many documents are in each status (status code → count); the same filters as documents",
     "params": {"owner": "0 incoming, 1 outgoing", "doctype": "as in documents", "partner": "TIN", "docDateFromCreated": "YYYY-MM-DD",
                "docDateToCreated": "YYYY-MM-DD"}},
    {"id": "document", "method": "GET", "path": "/v1/documents/{id}",
     "about": "one document in full: its content (json: lines, products, sums), status, dates, signatures, related documents",
     "params": {"id": "doc_id (32 characters)", "owner": "0 as incoming, 1 as outgoing"}},
    {"id": "document_benefits", "method": "GET", "path": "/v1/documents/{id}/privileges/{lang}", "about": "tax benefits (lgotas) used in one document",
     "choices": {"lang": LANG}, "params": {"id": "doc_id", "lang": "ru|uz"}},
    {"id": "contract", "method": "GET", "path": "/v1/documents/contract/{contract_id}/info/{lang}",
     "about": "a registered contract: sides, products, total, dates", "choices": {"lang": LANG},
     "params": {"contract_id": "the contract's number id", "lang": "ru|uz"}},
    {"id": "profile", "method": "GET", "path": "/v1/profile", "about": "the company's own profile in Didox: names, address, bank, VAT status",
     "params": {"isSeller": "true: as a seller (VAT fields change)"}},
    {"id": "company", "method": "GET", "path": "/v1/utils/info/{tin}", "about": "a company or person by TIN/PINFL: name, address, director",
     "params": {"tin": "a TIN (9 digits) or PINFL (14)"}},
    {"id": "vat_status", "method": "GET", "path": "/v1/profile/vatRegStatus/{tin}",
     "about": "a TIN's VAT registration: code and certificate status (20 active, 21 inactive, 22 suspended)",
     "params": {"tin": "a TIN or PINFL", "document_date": "YYYY-MM-DD", "isSeller": "true for a supplier"}},
    {"id": "taxpayer_type", "method": "GET", "path": "/v1/profile/taxpayerType/{tin}/{lang}", "about": "a TIN's taxpayer type",
     "choices": {"lang": LANG}, "params": {"tin": "a TIN or PINFL", "lang": "ru|uz", "date": "YYYY-MM-DD"}},
    {"id": "branches", "method": "GET", "path": "/v1/profile/branches", "about": "a company's branches", "params": {"tin": "a TIN"}},
    {"id": "warehouses", "method": "GET", "path": "/v1/profile/warehouses/{tin}", "about": "a company's warehouses",
     "params": {"tin": "a TIN or PINFL (the company's own for its own)"}},
    {"id": "product_codes", "method": "GET", "path": "/v1/profile/productClassCodes", "about": "the product codes (IKPU) tied to the company",
     "params": {"search": "text", "page": "1 …"}},
    {"id": "measures", "method": "GET", "path": "/v1/measures/all", "about": "units of measure (ids used in documents)"},
]


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    query = dict(params)
    if path == "/v2/documents":                          # Didox needs page and limit here
        query.setdefault("page", 1)
        query.setdefault("limit", 20)
    return _get(path, query)


def explore(endpoint=None, params=None):
    """Read what list_invoices does not give, from EXPLORE only (agentco/explore.py)."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    try:
        return ex.run("Didox", EXPLORE, _explore_fetch, endpoint, params, MODE)
    except DidoxError as exc:
        return {"error": str(exc)}


TOOLS = {"list_invoices": list_invoices, "explore": explore}
