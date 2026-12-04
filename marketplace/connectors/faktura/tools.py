"""Faktura.uz (e-invoices): it answers the einvoice contract (marketplace/capabilities/einvoice.yaml).

FAKTURA_MODE=mock   the contract's demo answers, marked "demo": true, so departments work before Faktura.uz is connected.
FAKTURA_MODE=real   Faktura.uz's API, built from its Swagger file (https://api.faktura.uz/swagger/docs/V1, read 13.10.2026);
                    verify with ./bin/agentco check faktura --real before relying on it.
                    - sign-in: POST https://account.faktura.uz/token (OAuth2 password grant: FAKTURA_LOGIN, FAKTURA_PASSWORD
                      and the client id and secret from the account's API tab) → a Bearer token for 168 hours, kept until 5
                      minutes before it ends; a 401 signs in once more (as the docs say). A refused sign-in is not tried
                      again for 10 minutes.
                    - invoices: GET /Api/Document/GetDocuments?companyInn=COMPANY_TIN with isInbox (true: sent to the company,
                      false: sent by it), types (the type whose code is "Invoice", from GET /Api/Document/GetDocumentTypes),
                      invoiceDateFrom/invoiceDateTo (milliseconds, GMT+05:00 as the docs say), limit (500, the docs' most)
                      and skip. Statuses: their names from GET /Api/Document/GetDocumentStatuses.
                    - the list has no number, invoice date or VAT: they are read from the documents' content, POST
                      /Api/Document/GetDocumentsContent?isDeserialized=true (a read, by the documents' ids), where it is
                      JSON with Faktura's invoice fields (document.document_number, document_date,
                      column_summary_values.column_vat_value…); the docs do not show that content, so where it is not
                      found the list's own values stay (the creation date, totalPrice) and number and VAT are null.

Only reads: nothing is created, signed, sent, rejected or deleted in Faktura.uz, and nothing is stored. Money in whole sums.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Dict, Iterable, List, Optional, Tuple

from agentco import contracts

MODE = os.environ.get("FAKTURA_MODE", "mock")
API = "https://api.faktura.uz"
TOKEN_URL = "https://account.faktura.uz/token"
ENV = ("FAKTURA_LOGIN", "FAKTURA_PASSWORD", "FAKTURA_CLIENT_ID", "FAKTURA_CLIENT_SECRET", "COMPANY_TIN")
SECRET = ("FAKTURA_PASSWORD", "FAKTURA_CLIENT_SECRET")
UZT = timezone(timedelta(hours=5))   # Faktura.uz's dates: "Time zone GMT+0500 (Uzbekistan Standard Time)"
PAGE = 500                    # the docs: not more than 500 a page
MAX_PAGES = 10                # per direction: 5,000 invoices (an answer says when there were more)
CONTENT_BATCH = 50            # documents whose content one request reads
MAX_CONTENT = 500             # invoices whose number and VAT one answer reads from their content
REFUSED_WAIT = 600            # a refused sign-in: the next one not before 10 minutes
RESIGN_AFTER = 300            # a 401 signs in again only with a token older than this (never in a loop)
INVOICE_CODE = "Invoice"      # GetDocumentTypes: Счёт-фактура is {"id": 2, "code": "Invoice"} in the docs
INVOICE_ID = 2
STATUS_WORDS = (              # status names are not listed in the docs: matched in this order on the code, then the name
    ("draft", ("draft", "черновик")),
    ("rejected", ("reject", "declin", "отклон", "отказ")),
    ("cancelled", ("cancel", "revok", "delet", "annul", "отмен", "удал", "аннул")),
    ("sent", ("wait", "pending", "sent", "send", "ожида", "отправ")),
    ("signed", ("sign", "accept", "подпис", "принят")),
)


class FakturaError(RuntimeError):
    pass


_session: Dict[str, Any] = {"token": None, "until": 0.0, "since": 0.0, "key": None}
_refused: Dict[str, Any] = {"key": None, "until": 0.0, "why": ""}
_known: Dict[str, Any] = {"type": None, "statuses": None}
_lock = threading.Lock()


def _today() -> date:
    """The company's today (company.yaml `company.timezone`), never the server's or UTC."""
    from agentco.runtime.clock import company_date
    return company_date()


def _missing() -> Optional[Dict[str, Any]]:
    needs = [k for k in ENV if not os.environ.get(k, "").strip()]
    if not needs:
        return None
    return {"error": f"Faktura.uz is not connected yet: {', '.join(needs)} missing in .env", "needs": needs}


def _clean(text: str) -> str:
    """Never a password or the client secret in what anyone reads."""
    for name in SECRET:
        value = os.environ.get(name, "")
        if len(value) >= 3:
            text = text.replace(value, "***")
    return text


def _key() -> str:
    raw = "\0".join(os.environ.get(k, "").strip() for k in ENV)
    return hashlib.sha256(raw.encode()).hexdigest()


def _tin() -> str:
    return os.environ.get("COMPANY_TIN", "").strip()


def _body(r) -> Any:
    try:
        return r.json()
    except ValueError:
        return {}


def _pick(data: Any, *names: str) -> Any:
    """A field by its name in any letter case (the docs write uniqueId in one answer and UniqueId in another)."""
    if not isinstance(data, dict):
        return None
    for name in names:
        if name in data:
            return data[name]
    lower = {str(k).lower(): v for k, v in data.items()}
    for name in names:
        if name.lower() in lower:
            return lower[name.lower()]
    return None


def _why(r) -> str:
    data = _body(r)
    said = (_pick(data, "error_description", "Message", "message", "error") if isinstance(data, dict) else None) \
        or (r.text or "").strip() or f"HTTP {r.status_code}"
    return _clean(str(said))[:200]


def _sign_in() -> None:
    """A token with the account's login and API keys (the caller holds _lock)."""
    import httpx
    key, now = _key(), time.time()
    if _refused["key"] == key and now < _refused["until"]:
        raise FakturaError(_refused["why"])
    form = {"grant_type": "password", "username": os.environ.get("FAKTURA_LOGIN", "").strip(),
            "password": os.environ.get("FAKTURA_PASSWORD", ""), "client_id": os.environ.get("FAKTURA_CLIENT_ID", "").strip(),
            "client_secret": os.environ.get("FAKTURA_CLIENT_SECRET", "").strip()}
    try:
        r = httpx.request("POST", TOKEN_URL, data=form, headers={"Accept": "application/json"}, timeout=30)
    except httpx.HTTPError as exc:
        raise FakturaError(f"Faktura.uz did not answer the sign-in ({type(exc).__name__})") from None
    data = _body(r)
    token = data.get("access_token") if r.status_code < 400 and isinstance(data, dict) else None
    if r.status_code >= 500:
        raise FakturaError(f"Faktura.uz could not sign in just now ({r.status_code}: {_why(r)})")
    if not token:
        why = (f"Faktura.uz refused the sign-in ({r.status_code}: {_why(r)}): check FAKTURA_LOGIN, FAKTURA_PASSWORD, "
               "FAKTURA_CLIENT_ID and FAKTURA_CLIENT_SECRET (Faktura.uz → account settings → API tab). Not tried again for 10 minutes "
               "with the same keys.")
        _refused.update(key=key, until=now + REFUSED_WAIT, why=why)
        raise FakturaError(why)
    life = int(data.get("expires_in") or 604800)
    _session.update(token=str(token), until=now + max(life - 300, 60), since=now, key=key)


def _send(method: str, path: str, params: Dict[str, Any], body: Any = None):
    import httpx
    headers = {"Authorization": f"Bearer {_session['token']}", "Accept": "application/json"}
    params = {k: v for k, v in params.items() if v not in (None, "")}
    r = None
    for attempt in range(4):
        try:
            r = httpx.request(method, API + path, params=params, json=body, headers=headers, timeout=60)
        except httpx.HTTPError as exc:
            raise FakturaError(f"Faktura.uz did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)                         # a growing pause after a 429 (reading only)
    return r


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    params = params or {}
    with _lock:
        if not _session["token"] or time.time() > _session["until"] or _session["key"] != _key():
            _session.update(token=None)
            _sign_in()
        r = _send(method, path, params, body)
        if r.status_code == 401 and time.time() - _session["since"] > RESIGN_AFTER:     # the token ran out: once
            _session.update(token=None)
            _sign_in()
            r = _send(method, path, params, body)
    if r.status_code == 401:
        raise FakturaError(f"Faktura.uz answered 401 ({_why(r)}): the user of FAKTURA_LOGIN must belong to the company "
                           "of COMPANY_TIN")
    if r.status_code >= 400:
        raise FakturaError(f"Faktura.uz answered {r.status_code}: {_why(r)}")
    return _body(r)


def _invoice_type() -> int:
    """The id of the invoice type (GetDocumentTypes; read once)."""
    if _known["type"] is None:
        types = _call("GET", "/Api/Document/GetDocumentTypes")
        found = next((_pick(t, "id") for t in (types if isinstance(types, list) else [])
                      if str(_pick(t, "code") or "").lower() == INVOICE_CODE.lower()), None)
        _known["type"] = int(found) if found is not None else INVOICE_ID
    return _known["type"]


def _statuses() -> Dict[int, Tuple[str, str]]:
    """Status id → (the contract's word, Faktura's own name) from GetDocumentStatuses (read once)."""
    if _known["statuses"] is None:
        try:
            rows = _call("GET", "/Api/Document/GetDocumentStatuses")
        except FakturaError:
            return {}
        known: Dict[int, Tuple[str, str]] = {}
        for row in rows if isinstance(rows, list) else []:
            code, name = str(_pick(row, "code") or ""), str(_pick(row, "description") or "")
            try:
                known[int(_pick(row, "id"))] = (_status_word(code, name), name or code)
            except (TypeError, ValueError):
                continue
        _known["statuses"] = known
    return _known["statuses"]


def _status_word(code: str, name: str) -> str:
    for text in (code.lower(), name.lower()):
        for word, stems in STATUS_WORDS:
            if text and any(s in text for s in stems):
                return word
    return (name or code or "unknown").lower()


def _sum(value: Any) -> Optional[int]:
    """A sum in whole soums ("18 600 000,50" → 18600001), or None."""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).replace(" ", "").replace(" ", "").replace(",", ".")
    if not text:
        return None
    try:
        return int(Decimal(text).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError):
        return None


def _day(value: Any) -> Optional[str]:
    """A date as YYYY-MM-DD from "2026-09-30…", "30.09.2026…" or a timestamp (seconds or milliseconds) in the company's
    time."""
    if value in (None, "") or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) or str(value).isdigit():
        from agentco.runtime.clock import local
        n = float(value)
        if n <= 0:
            return None
        return local(datetime.fromtimestamp(n / 1000 if n > 1e11 else n, timezone.utc)).date().isoformat()
    text = str(value).strip()
    for fmt, size in (("%Y-%m-%d", 10), ("%d.%m.%Y", 10)):
        try:
            return datetime.strptime(text[:size], fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _ms(day: date, end: bool = False) -> int:
    """A day's start (or last millisecond) as Faktura.uz's timestamp: milliseconds, GMT+05:00."""
    moment = datetime(day.year, day.month, day.day, tzinfo=UZT) + (timedelta(days=1) if end else timedelta(0))
    return int(moment.timestamp() * 1000) - (1 if end else 0)


def _dates(date_from: Optional[str], date_to: Optional[str]) -> Tuple[date, date]:
    d_to = date.fromisoformat(date_to) if date_to else _today()
    d_from = date.fromisoformat(date_from) if date_from else d_to - timedelta(days=29)     # the last 30 days
    if d_from > d_to:
        raise ValueError("date_from is after date_to")
    return d_from, d_to


def _documents(params: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], bool]:
    """Every page of GetDocuments (at most MAX_PAGES), and whether that was all of it. The answer has no total: a short
    page is the last."""
    out: List[Dict[str, Any]] = []
    for page in range(MAX_PAGES):
        data = _call("GET", "/Api/Document/GetDocuments", dict(params, limit=PAGE, skip=page * PAGE))
        rows = [r for r in (_pick(data, "documents") or [] if isinstance(data, dict) else data or []) if isinstance(r, dict)]
        out += rows
        if len(rows) < PAGE:
            return out, True
    return out, False


def _find(data: Any, key: str, depth: int = 0) -> Optional[Dict[str, Any]]:
    """The first object (depth first) that has `key`."""
    if depth > 6:
        return None
    if isinstance(data, dict):
        if _pick(data, key) is not None:
            return data
        children: Iterable[Any] = data.values()
    elif isinstance(data, list):
        children = data
    else:
        return None
    for child in children:
        hit = _find(child, key, depth + 1)
        if hit is not None:
            return hit
    return None


def _first_sum(sums: Any, *names: str) -> Optional[int]:
    """The first of these sums that is not zero (the *_uzs one may be empty or 0 on an invoice in soums), else 0 or None."""
    values = [v for v in (_sum(_pick(sums, n)) for n in names) if v is not None]
    return next((v for v in values if v), values[0] if values else None)


def _content(uids: List[str]) -> Dict[str, Dict[str, Any]]:
    """Number, date, total and VAT of each invoice from its content, where Faktura.uz gives it as JSON with its invoice
    fields; nothing for the rest."""
    found: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(uids), CONTENT_BATCH):
        data = _call("POST", "/Api/Document/GetDocumentsContent", {"companyInn": _tin(), "isDeserialized": "true"},
                     {"DocumentUniqueIds": uids[i:i + CONTENT_BATCH]})
        for item in _pick(data, "Documents") or [] if isinstance(data, dict) else []:
            content = _pick(item, "Content")
            if isinstance(content, str):
                try:
                    content = json.loads(content)
                except ValueError:
                    continue
            doc = _find(content, "document_number")
            if not doc:
                continue
            sums = _pick(doc, "column_summary_values") or {}
            found[str(_pick(item, "UniqueId"))] = {
                "number": str(_pick(doc, "document_number") or "").strip() or None,
                "date": _day(_pick(doc, "document_date")),
                "amount": _first_sum(sums, "column_subtotal_with_taxes_total_uzs", "column_subtotal_with_taxes_total"),
                "vat": _first_sum(sums, "column_vat_value_uzs", "column_vat_value")}
    return found


def _other_side(doc: Dict[str, Any], direction: str) -> Dict[str, Any]:
    """The counterparty: whichever side of the document is not the company."""
    order = ("ownerMember", "contractor", "contractorMember") if direction == "incoming" else ("contractorMember", "contractor", "ownerMember")
    for name in order:
        side = _pick(doc, name)
        if isinstance(side, dict) and _pick(side, "inn") and str(_pick(side, "inn")).strip() != _tin():
            return side
    return {}


def _invoice(doc: Dict[str, Any], direction: str, statuses: Dict[int, Tuple[str, str]]) -> Dict[str, Any]:
    side = _other_side(doc, direction)
    code = _pick(doc, "status")
    try:
        status, detail = statuses.get(int(code), (f"status {code}", f"Faktura.uz status {code}"))
    except (TypeError, ValueError):
        status, detail = "unknown", "Faktura.uz gave no status"
    return {"id": str(_pick(doc, "uniqueId") or ""), "number": None, "date": _day(_pick(doc, "createdDateTime")) or "",
            "direction": direction, "counterparty": _pick(side, "name") or None,
            "tin": str(_pick(side, "inn")).strip() if _pick(side, "inn") else None,
            "amount": _sum(_pick(doc, "totalPrice")) or 0, "vat": None, "status": status, "status_detail": detail,
            "title": _pick(doc, "title") or None}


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
        out["note"] = f"more invoices than one answer reads ({PAGE * MAX_PAGES} per direction): ask for a shorter period"
    return out


def _real_list_invoices(direction=None, date_from=None, date_to=None) -> Dict[str, Any]:
    if direction not in (None, "", "incoming", "outgoing"):
        return {"error": "direction is incoming or outgoing"}
    d_from, d_to = _dates(date_from, date_to)
    directions = [direction] if direction else ["incoming", "outgoing"]
    kind, statuses = _invoice_type(), _statuses()
    invoices: List[Dict[str, Any]] = []
    complete = True
    for way in directions:
        rows, whole = _documents({"companyInn": _tin(), "isInbox": "true" if way == "incoming" else "false", "types": kind,
                                  "invoiceDateFrom": _ms(d_from), "invoiceDateTo": _ms(d_to, end=True)})
        complete = complete and whole
        invoices += [inv for inv in (_invoice(r, way, statuses) for r in rows) if inv["id"]]
    unread = len(invoices) > MAX_CONTENT
    try:
        details = _content([inv["id"] for inv in invoices[:MAX_CONTENT]]) if invoices else {}
    except FakturaError:                                 # the list still answers without them
        details = {}
    for inv in invoices:
        more = details.get(inv["id"]) or {}
        inv.update({k: v for k, v in more.items() if v is not None})
    answer = _summary(invoices, d_from, d_to, directions, complete)
    if unread or (invoices and not details):
        answer["number_and_vat"] = ("read for the first %d invoices only" % MAX_CONTENT) if unread and details else \
            "not given by Faktura.uz in this answer: number and VAT are null, the date is when the invoice was made"
    return answer


def _real(fn, *args) -> Dict[str, Any]:
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        return fn(*args)
    except FakturaError as exc:
        return {"error": str(exc)}
    except ValueError as exc:
        return {"error": f"Faktura.uz: {exc} (dates are YYYY-MM-DD)"}


def list_invoices(direction=None, date_from=None, date_to=None):
    """Invoices for a date range (default the last 30 days): incoming or outgoing, counterparty, amount, VAT, status."""
    if MODE == "mock":
        return contracts.demo("einvoice", "list_invoices")
    return _real(_real_list_invoices, direction, date_from, date_to)


# What an agent may read when list_invoices does not reach it (agentco/explore.py): Faktura.uz API V1's read endpoints
# (its Swagger file https://api.faktura.uz/swagger/docs/V1, read 14.10.2026): GET, and two POSTs the file documents as
# reads (documents' content, their status). Nothing that creates, edits, signs, sends, rejects or deletes is listed (nor
# GET /Api/ChequePayment/Delete, a delete despite its GET). The company's own documents are read with its own TIN only.
# E-Aktiv's warehouses and transactions need a separate signed E-Aktiv token: only the two reads without one are listed.
EXPLORE = [
    {"id": "documents", "method": "GET", "path": "/Api/Document/GetDocuments",
     "about": "the company's documents of every kind (invoices, acts, contracts, waybills, powers of attorney …): sides, "
              "status, totalPrice, uniqueId",
     "params": {"isInbox": "true: sent to the company, false: sent by it", "types": "type ids (document_types), comma-separated",
                "statuses": "status ids (document_statuses), comma-separated", "contractorInn": "the other side's TIN",
                "invoiceDateFrom": "YYYY-MM-DD", "invoiceDateTo": "YYYY-MM-DD", "createdFrom": "YYYY-MM-DD", "createdTo": "YYYY-MM-DD",
                "updatedFrom": "YYYY-MM-DD", "updatedTo": "YYYY-MM-DD", "contractDateFrom": "YYYY-MM-DD", "contractDateTo": "YYYY-MM-DD",
                "invoiceNumber": "number", "contractNumber": "number", "labels": "label ids (labels)", "unitId": "department id (units)",
                "limit": "≤ 500 (default 20)", "skip": "0, 20 …"}},
    {"id": "document", "method": "GET", "path": "/Api/Document/GetDetails/{id}", "about": "one document in detail",
     "params": {"id": "the document's uniqueId"}},
    {"id": "document_history", "method": "GET", "path": "/Api/Document/GetDocumentHistory/{id}",
     "about": "what happened to one document: made, sent, signed, rejected — who and when", "params": {"id": "the document's uniqueId"}},
    {"id": "documents_content", "method": "POST", "path": "/Api/Document/GetDocumentsContent",
     "about": "what documents say: number, date, lines (products, quantities, prices, VAT), totals",
     "params": {"ids": "up to 20 uniqueIds: a list or comma-separated"}},
    {"id": "documents_status", "method": "POST", "path": "/Api/GetDocumentStatus", "about": "documents' current status",
     "params": {"ids": "up to 20 uniqueIds: a list or comma-separated"}},
    {"id": "document_types", "method": "GET", "path": "/Api/Document/GetDocumentTypes", "about": "kinds of documents: ids and codes"},
    {"id": "document_statuses", "method": "GET", "path": "/Api/Document/GetDocumentStatuses", "about": "document statuses: ids and names"},
    {"id": "company", "method": "GET", "path": "/Api/Company/GetCompanyBasicDetails",
     "about": "a company by its TIN: name, address, director, accountant, bank account, VAT", "params": {"companyInn": "a TIN (empty: this company)"}},
    {"id": "vat_payer", "method": "GET", "path": "/Api/Company/IsNdsPayer/{tin}", "about": "whether a TIN is a VAT payer", "params": {"tin": "a TIN"}},
    {"id": "tax_gap", "method": "GET", "path": "/Api/Company/TaxGap",
     "about": "a company's VAT gap coefficient along its whole chain (the tax office's figure)",
     "params": {"companyInn": "a TIN (empty: this company)", "date": "YYYY-MM-DD", "lang": "ru|uz"}},
    {"id": "branches", "method": "GET", "path": "/Api/Company/GetCompanyBranchs/{tin}", "about": "a company's branches registered with the tax office",
     "params": {"tin": "a TIN"}},
    {"id": "benefits", "method": "GET", "path": "/Api/Company/Lgotas", "about": "the company's tax benefits (lgotas)", "params": {"lang": "ru|uz"}},
    {"id": "labels", "method": "GET", "path": "/Api/Company/GetCompanyLabels", "about": "the company's document labels (ids for documents)"},
    {"id": "units", "method": "GET", "path": "/Api/Unit/GetCompanyUnits", "about": "the company's departments (ids for documents)"},
    {"id": "product_codes", "method": "GET", "path": "/Api/Company/ProductCatalogs", "about": "the company's product codes (IKPU) and names",
     "params": {"searchText": "text", "lang": "ru|uz"}},
    {"id": "product_code", "method": "GET", "path": "/Api/Company/ProductCatalogs/GetInfo", "about": "one product code (IKPU): its name and units",
     "params": {"code": "the IKPU code"}},
    {"id": "watched_contracts", "method": "GET", "path": "/Api/ContractMonitor/GetAll", "about": "contracts the company follows (contract monitoring)",
     "params": {"limit": "≤ 500 (default 20)", "skip": "0, 20 …"}},
    {"id": "contract_documents", "method": "GET", "path": "/Api/ContractMonitor/GetDocuments", "about": "the documents under one followed contract",
     "params": {"contractMonitorId": "its id (watched_contracts)", "limit": "≤ 500", "skip": "0 …"}},
    {"id": "eaktiv_stock", "method": "GET", "path": "/Api/EAktiv/TransactionProducts/GetCommonProducts",
     "about": "E-Aktiv (electronic warehouse): what is in stock per product",
     "params": {"filter.warehouseId": "warehouse id", "filter.catalogCode": "IKPU code", "filter.searchText": "text",
                "filter.pageNumber": "1 …", "filter.pageSize": "rows"}},
    {"id": "eaktiv_moves", "method": "GET", "path": "/Api/EAktiv/TransactionProducts/GetAll", "about": "E-Aktiv: products coming in and going out",
     "params": {"filter.warehouseId": "warehouse id", "filter.catalogCode": "IKPU code", "filter.type": "transaction type",
                "filter.documentDateFrom": "date", "filter.documentDateTo": "date", "filter.searchText": "text",
                "filter.pageNumber": "1 …", "filter.pageSize": "rows"}},
]
EXPLORE_IDS = 20                  # documents one content or status read asks for
EXPLORE_OWN = ("/Api/Document/", "/Api/GetDocumentStatus", "/Api/Company/Lgotas", "/Api/Company/GetCompanyLabels", "/Api/Unit/",
               "/Api/Company/ProductCatalogs", "/Api/ContractMonitor/")          # the company's own: always its own TIN
EXPLORE_LOOKUP = ("/Api/Company/GetCompanyBasicDetails", "/Api/Company/TaxGap")     # any company's: this one when none is given
EXPLORE_MS = {"createdFrom", "createdTo", "updatedFrom", "updatedTo", "invoiceDateFrom", "invoiceDateTo", "contractDateFrom",
              "contractDateTo"}                                                  # Faktura.uz wants milliseconds, GMT+05:00


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    """One explore read through the connector's own sign-in (_call: the token kept, a refused sign-in not tried again for
    10 minutes, a 401 signs in once)."""
    query = dict(params)
    if path.startswith(EXPLORE_OWN):
        query["companyInn"] = _tin()
    elif path.startswith(EXPLORE_LOOKUP):
        query["companyInn"] = str(query.get("companyInn") or "").strip() or _tin()
    for name in EXPLORE_MS & set(query):
        value = str(query[name]).strip()
        if len(value) == 10 and value[4] == "-":                       # a day: its start, or for a *To its last millisecond
            query[name] = _ms(date.fromisoformat(value), end=name.endswith("To"))
    if method != "POST":
        return _call(method, path, query)
    ids = query.pop("ids", None) or query.pop("DocumentUniqueIds", None)
    if isinstance(ids, str):
        ids = [i.strip() for i in ids.split(",") if i.strip()]
    if not isinstance(ids, list) or not ids:
        raise ValueError("ids: the documents' uniqueIds (from documents)")
    if len(ids) > EXPLORE_IDS:
        raise ValueError(f"at most {EXPLORE_IDS} ids at once")
    if path.endswith("GetDocumentsContent"):
        query.setdefault("isDeserialized", "true")
    data = _call("POST", path, query, {"DocumentUniqueIds": [str(i) for i in ids]})
    for item in _pick(data, "Documents") or [] if isinstance(data, dict) else []:     # content as JSON, not one long text
        key = next((k for k in item if str(k).lower() == "content"), None) if isinstance(item, dict) else None
        if key and isinstance(item[key], str) and item[key].lstrip()[:1] in ("{", "["):
            try:
                item[key] = json.loads(item[key])
            except ValueError:
                pass
    return data


def explore(endpoint=None, params=None):
    """Read what list_invoices does not give, from EXPLORE only (agentco/explore.py)."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    try:
        return ex.run("Faktura.uz", EXPLORE, _explore_fetch, endpoint, params, MODE)
    except FakturaError as exc:
        return {"error": str(exc)}
    except ValueError as exc:
        return {"error": f"Faktura.uz: {exc}"}


TOOLS = {"list_invoices": list_invoices, "explore": explore}
