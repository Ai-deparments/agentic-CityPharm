"""Google Sheets as a source of the `sheets` connector's tables, next to the files in <company>/sheets/ (decisions/012:
"a source next to the uploaded file, same mapping"). The company's own spreadsheet is read through the official Sheets
API v4 with a Google service account that the company shares the sheet with as Viewer: never a public link, never a
browser, never a copy kept.

    company.yaml  packages: spreadsheets: config: tables:
                    sales: {source: {google: <the sheet's address or id>, range: "Sotuv!A1:F"}, columns: {...}}
    .env          GOOGLE_SERVICE_ACCOUNT_JSON=<the service account's JSON key: its content on one line, or base64>

Both are set on the monitor's pages: the key on Connections (Spreadsheets → Google key: pasted or its .json file,
checked by `clean_key` and saved on one line), the sheet on Spreadsheets (its address and range, previewed and checked
before it is saved; agentco/apps/pages/services/sheets.py loads this file through `agentco.sheets.google`).

How (developers.google.com/workspace: create-credentials, sheets/api/reference/rest/v4, sheets/api/limits):
- a token: a JWT signed RS256 with the key (`cryptography`), scope spreadsheets.readonly, exchanged at
  oauth2.googleapis.com/token (grant jwt-bearer); kept until five minutes before it ends.
- the spreadsheet's title and sheets: GET spreadsheets/{id}?fields=…, kept ten minutes (read again at once when a sheet
  that is asked for is not in it).
- the rows: GET spreadsheets/{id}/values/{range}?valueRenderOption=UNFORMATTED_VALUE&dateTimeRenderOption=SERIAL_NUMBER:
  numbers as numbers, and dates as day numbers (Google's day 0 is Excel's, 1899-12-30), which `sheets.day` reads
  whatever the sheet's locale shows: a sheet in the US locale writes 6 October as 10/6/2026, which a day-first reading
  (as in Uzbekistan) would take for 10 June. Rows are kept 60 seconds: the API allows 60 reads a minute per account.
- 429 and 5xx: wait (Retry-After, else 1, 2, 4 s and a random part) and ask again; still refused → the copy read
  before, when there is one (its source says when it was read), else a clear error.

The key is never logged, printed, put in an answer or an error: only the service account's e-mail is, which a person
needs to share the sheet with.
"""

from __future__ import annotations

import base64
import hashlib
import itertools
import json
import os
import random
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from agentco import sheets
from agentco.catalog import DEFAULT_MARKETPLACE
from agentco.files import MAX_ROWS

KEY_ENV = "GOOGLE_SERVICE_ACCOUNT_JSON"
SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"
GRANT = "urn:ietf:params:oauth:grant-type:jwt-bearer"
TOKEN_URL = "https://oauth2.googleapis.com/token"          # the JWT's audience too; never taken from the key file
API = "https://sheets.googleapis.com/v4/spreadsheets"
ROWS_SECONDS = 60                                          # rows kept read (quota: 60 reads a minute per account)
META_SECONDS = 600                                         # a spreadsheet's title and sheets kept read
TRIES = 4                                                  # one ask and three more after a 429 or 5xx
WAIT_MAX = 10.0                                            # one wait at most: an agent is waiting for the answer
TIMEOUT = 30
AGAIN = {429, 500, 502, 503, 504}
PASSING = ("busy", "down", "unreachable")                  # Google busy or away: the copy read before still answers

TEXT: Dict[str, Tuple[str, str]] = {
    "no_key": (
        "Google Sheets is not connected: add the company's Google service account key (its JSON file) on the monitor → "
        "Data → Connections → Spreadsheets → Google key, then share the sheet with that account's e-mail as Viewer.",
        "Google Sheets ulanmagan: kompaniyaning Google service account kalitini (JSON faylini) monitoring → Ma'lumotlar → "
        "Ulanishlar → Jadvallar → Google kaliti orqali qo'shing, so'ng jadvalni shu akkaunt e-pochtasiga Viewer "
        "(ko'ruvchi) qilib ulashing."),
    "bad_key": (
        "GOOGLE_SERVICE_ACCOUNT_JSON is not a Google service account's JSON key ({why}): make a new JSON key (Google "
        "Cloud → IAM & Admin → Service accounts → Keys → Add key → JSON) and add it on the monitor → Data → Connections.",
        "GOOGLE_SERVICE_ACCOUNT_JSON Google service account'ning JSON kaliti emas ({why}): yangi JSON kalit yarating "
        "(Google Cloud → IAM & Admin → Service accounts → Keys → Add key → JSON) va uni monitoring → Ma'lumotlar → "
        "Ulanishlar sahifasida qo'shing."),
    "refused_key": (
        "Google refused the service account's key ({why}): it may have been deleted in Google Cloud, or this server's "
        "clock is wrong. Make a new JSON key for {email} and add it on the monitor → Data → Connections.",
        "Google service account kalitini qabul qilmadi ({why}): u Google Cloud'da o'chirilgan yoki bu serverning soati "
        "noto'g'ri bo'lishi mumkin. {email} uchun yangi JSON kalit yarating va uni monitoring → Ma'lumotlar → Ulanishlar "
        "sahifasida qo'shing."),
    "not_shared": (
        "The Google sheet {sheet_id} is not shared with the service account: open the sheet → Share → add {email} as "
        "Viewer.",
        "{sheet_id} Google jadvali service account bilan ulashilmagan: jadvalni oching → Share (Ulashish) → {email} ni "
        "Viewer (ko'ruvchi) qilib qo'shing."),
    "not_found": (
        "The service account sees no Google sheet {sheet_id}: check the sheet's address, and share the sheet with {email} "
        "as Viewer.",
        "Service account {sheet_id} Google jadvalini ko'rmayapti: jadval manzilini tekshiring va jadvalni {email} ga "
        "Viewer (ko'ruvchi) qilib ulashing."),
    "api_off": (
        "The Google Sheets API is not turned on in the service account's Google Cloud project ({project}): Google Cloud "
        "→ APIs & Services → Library → Google Sheets API → Enable, then ask again in a few minutes.",
        "Service account'ning Google Cloud loyihasida ({project}) Google Sheets API yoqilmagan: Google Cloud → APIs & "
        "Services → Library → Google Sheets API → Enable, so'ng bir necha daqiqadan keyin qayta so'rang."),
    "not_native": (
        "The Google sheet {sheet_id} is an Excel file kept in Google Drive, which the Sheets API does not read: open it → "
        "File → Save as Google Sheets, share the new sheet with {email} and use its address.",
        "{sheet_id} — Google Drive'da saqlangan Excel fayli, Sheets API uni o'qimaydi: uni oching → File → Save as "
        "Google Sheets, yangi jadvalni {email} ga ulashing va uning manzilidan foydalaning."),
    "bad_range": (
        "The Google sheet {title} has no range {range} ({why}). Its sheets: {sheets}.",
        "{title} Google jadvalida {range} oralig'i yo'q ({why}). Undagi varaqlar: {sheets}."),
    "busy": (
        "Google Sheets allows no more reads just now (60 a minute): ask again in a minute.",
        "Google Sheets hozir boshqa o'qishga ruxsat bermayapti (daqiqasiga 60 ta): bir daqiqadan keyin qayta so'rang."),
    "down": (
        "Google Sheets did not answer (HTTP {status}): ask again in a few minutes.",
        "Google Sheets javob bermadi (HTTP {status}): bir necha daqiqadan keyin qayta so'rang."),
    "unreachable": (
        "Google cannot be reached ({why}): check this server's internet connection, then ask again.",
        "Google'ga ulanib bo'lmadi ({why}): serverning internet aloqasini tekshiring va qayta so'rang."),
    "failed": (
        "Google Sheets answered HTTP {status}: {why}",
        "Google Sheets HTTP {status} javob berdi: {why}"),
    "too_big": (
        "The Google sheet {title} has more than {n} rows: set a smaller range.",
        "{title} Google jadvalida {n} tadan ko'p qator bor: kichikroq oraliq belgilang."),
    "bad_source": (
        "A table's Google sheet is set as {source}: write source: {{google: <the sheet's address or id>, range: "
        "\"Sheet1!A1:Z\"}} (the range is optional).",
        "Jadvalning Google manbai {source} deb yozilgan: source: {{google: <jadval manzili yoki id si>, range: "
        "\"Sheet1!A1:Z\"}} deb yozing (range shart emas)."),
}


class GoogleError(ValueError):
    """A Google sheet that cannot be read now. `code` is a key of TEXT, `values` fill it in (never the key)."""

    def __init__(self, code: str, **values: Any):
        super().__init__(code)
        self.code, self.values = code, values

    def say(self, lang: str = "en") -> str:
        en, uz = TEXT[self.code]
        return (uz if lang == "uz" else en).format(**self.values)


def answer(exc: GoogleError, lang: str = "en") -> Dict[str, Any]:
    """The tool's answer for an error: what is wrong and what to do, with the e-mail to share the sheet with."""
    out: Dict[str, Any] = {"error": exc.say(lang)}
    if exc.code in ("no_key", "bad_key", "refused_key"):
        out["needs"] = [KEY_ENV]
    if exc.code in ("not_shared", "not_found", "not_native") and exc.values.get("email"):
        out["share_with"] = exc.values["email"]
    return out


# ------------------------------------------------------------------ where a table's rows are
@dataclass(frozen=True)
class Source:
    sheet_id: str
    range: str = ""                                   # as set: "Sotuv!A1:F", "A1:F", "Sotuv" or "" (a whole sheet)
    gid: Optional[int] = None                         # the sheet the address pointed at (…#gid=123)

    @property
    def url(self) -> str:
        return f"https://docs.google.com/spreadsheets/d/{self.sheet_id}"


_ID = re.compile(r"[A-Za-z0-9_-]{20,128}")
_ADDRESS = re.compile(r"docs\.google\.com/spreadsheets/(?:u/\d+/)?d/([A-Za-z0-9_-]+)")
_GID = re.compile(r"[#?&]gid=(\d+)")
_CELLS = re.compile(r"\$?[A-Za-z]{0,3}\$?\d*(?::\$?[A-Za-z]{0,3}\$?\d*)?")


def source(table: Dict[str, Any]) -> Optional[Source]:
    """A table's Google sheet ({source: {google: <address or id>, range: …}}), or None for a file in sheets/ (`file:`,
    as before)."""
    src = table.get("source")
    if src is None:
        return None
    given = str(src.get("google") or "").strip() if isinstance(src, dict) else ""
    found = _ADDRESS.search(given)
    sheet_id = found.group(1) if found else given
    if not _ID.fullmatch(sheet_id):
        raise GoogleError("bad_source", source=json.dumps(src, ensure_ascii=False, default=str)[:160])
    gid = _GID.search(given) if found else None
    return Source(sheet_id, str(src.get("range") or "").strip(), int(gid.group(1)) if gid else None)


def split_range(text: str) -> Tuple[Optional[str], str]:
    """A1 notation → (sheet, cells): "Sotuv!A1:F" → ("Sotuv", "A1:F"); "'Sotuv 2026'!A:F" → ("Sotuv 2026", "A:F");
    "A1:F" → (None, "A1:F"); "Sotuv" → ("Sotuv", "")."""
    text = str(text or "").strip()
    if not text:
        return None, ""
    if "!" in text:
        name, _, cells = text.rpartition("!")
    elif _CELLS.fullmatch(text):
        return None, text
    else:
        name, cells = text, ""
    if len(name) >= 2 and name[0] == name[-1] == "'":
        name = name[1:-1].replace("''", "'")
    return name or None, cells


def _a1(sheet: str, cells: str) -> str:
    quoted = "'" + sheet.replace("'", "''") + "'"
    return f"{quoted}!{cells}" if cells else quoted


def _first_row(cells: str) -> int:
    m = re.match(r"\$?[A-Za-z]*\$?(\d+)", cells or "")
    return int(m.group(1)) if m else 1


# ------------------------------------------------------------------ the key and the token
@dataclass(frozen=True)
class Account:
    email: str
    key_id: str
    project: str
    fingerprint: str                                  # which token is whose: a SHA-256 of the key's text, never the key
    pem: str = field(repr=False)


KEY_MAX = 8192                                        # a service account's JSON key is about 2.4 KB


def parse_key(raw: str) -> Dict[str, Any]:
    """A service account's JSON key as given: the file's content (on one line or as the file has it), or that JSON in
    base64. GoogleError("bad_key") when it is not one; `reason` says which check failed (json, type, fields), never
    anything of the key."""
    text = (raw or "").strip().lstrip("﻿")
    if not text.startswith("{"):
        try:
            text = base64.b64decode(text + "=" * (-len(text) % 4)).decode("utf-8").strip().lstrip("﻿")
        except (ValueError, UnicodeDecodeError):
            raise GoogleError("bad_key", why="not JSON", reason="json") from None
    try:
        data = json.loads(text)
    except ValueError:
        raise GoogleError("bad_key", why="not JSON", reason="json") from None
    if not isinstance(data, dict) or data.get("type") != "service_account":
        raise GoogleError("bad_key", why="its type is not service_account", reason="type")
    email, pem = str(data.get("client_email") or ""), str(data.get("private_key") or "")
    if not email or "PRIVATE KEY" not in pem:
        raise GoogleError("bad_key", why="client_email or private_key is missing", reason="fields")
    return data


def clean_key(raw: str) -> Tuple[str, str]:
    """A key pasted or uploaded on the web page, checked before it is saved: (its JSON on one line, the service account's
    e-mail). One line, so .env keeps it as one value (no `'` in it either: written as \\u0027, still the same JSON).
    GoogleError("bad_key") when it is not a service account's key whose private_key is an RSA key."""
    if len(raw or "") > KEY_MAX:
        raise GoogleError("bad_key", why="too long", reason="size")
    data = parse_key(raw)
    _private(str(data["private_key"]).replace("\\n", "\n"))
    line = json.dumps(data, separators=(",", ":")).replace("'", "\\u0027")
    return line, str(data["client_email"])


def email_of(raw: str) -> str:
    """The service account's e-mail of a key (the person shares sheets with it); GoogleError when it is not a key."""
    return str(parse_key(raw)["client_email"])


def account(raw: Optional[str] = None) -> Account:
    """The service account from GOOGLE_SERVICE_ACCOUNT_JSON (its JSON, or that JSON in base64), or from `raw` when given
    (the web pages: the key in the company's .env, which is not in their own environment)."""
    raw = ((os.environ.get(KEY_ENV) if raw is None else raw) or "").strip()
    if not raw:
        raise GoogleError("no_key")
    data = parse_key(raw)
    return Account(str(data["client_email"]), str(data.get("private_key_id") or ""), str(data.get("project_id") or "?"),
                   hashlib.sha256(raw.encode("utf-8")).hexdigest(), str(data["private_key"]).replace("\\n", "\n"))


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _compact(value: Dict[str, Any]) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


def _private(pem: str) -> Any:
    """The key's RSA private key; GoogleError("bad_key") when it cannot be read or is not RSA."""
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    try:
        key = serialization.load_pem_private_key(pem.encode("utf-8"), password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        raise GoogleError("bad_key", why="its private_key cannot be read", reason="private") from None
    if not isinstance(key, rsa.RSAPrivateKey):
        raise GoogleError("bad_key", why="its private_key is not an RSA key", reason="private")
    return key


def assertion(acc: Account, now: float) -> str:
    """The signed JWT Google exchanges for a token: RS256, for spreadsheets.readonly, valid one hour."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    key = _private(acc.pem)
    header = {"alg": "RS256", "typ": "JWT", **({"kid": acc.key_id} if acc.key_id else {})}
    claims = {"iss": acc.email, "scope": SCOPE, "aud": TOKEN_URL, "iat": int(now), "exp": int(now) + 3600}
    signing = f"{_b64(_compact(header))}.{_b64(_compact(claims))}"
    return f"{signing}.{_b64(key.sign(signing.encode('ascii'), padding.PKCS1v15(), hashes.SHA256()))}"


# ------------------------------------------------------------------ asking Google
_lock = threading.RLock()
_tokens: Dict[str, Tuple[str, float]] = {}            # fingerprint → (access token, until)
_meta: Dict[str, "Meta"] = {}                         # spreadsheet id → its title and sheets
_rows: "OrderedDict[tuple, Fetched]" = OrderedDict()  # (id, range) → the rows read last
_versions = itertools.count(1)


def forget() -> None:
    """Drop every token, title and row kept (tests; a key replaced)."""
    with _lock:
        _tokens.clear()
        _meta.clear()
        _rows.clear()


def _now() -> float:
    return time.monotonic()


def _pause(seconds: float) -> None:
    time.sleep(seconds)


def _wait(r: Any, attempt: int) -> float:
    """How long to wait before asking again: Google's Retry-After, else 1, 2, 4 s and a random part."""
    try:
        seconds = float(r.headers.get("Retry-After") or "")
    except ValueError:
        seconds = 2 ** attempt + random.random()
    return min(max(seconds, 0.0), WAIT_MAX)


def _send(method: str, url: str, **kw: Any) -> Any:
    """One request; a 429 or 5xx is asked again after a growing pause, up to TRIES times."""
    import httpx
    for attempt in range(TRIES):
        try:
            r = httpx.request(method, url, timeout=TIMEOUT, **kw)
        except httpx.HTTPError as exc:
            raise GoogleError("unreachable", why=type(exc).__name__) from None
        if r.status_code not in AGAIN or attempt == TRIES - 1:
            return r
        _pause(_wait(r, attempt))
    return r


def _body(r: Any) -> Dict[str, Any]:
    try:
        data = r.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _token(acc: Account) -> str:
    hit = _tokens.get(acc.fingerprint)
    if hit and time.time() < hit[1]:
        return hit[0]
    now = time.time()
    r = _send("POST", TOKEN_URL, data={"grant_type": GRANT, "assertion": assertion(acc, now)},
              headers={"Accept": "application/json"})
    body = _body(r)
    if r.status_code == 429:
        raise GoogleError("busy")
    if r.status_code >= 500:
        raise GoogleError("down", status=r.status_code)
    if r.status_code >= 400 or not body.get("access_token"):
        why = body.get("error_description") or body.get("error") or f"HTTP {r.status_code}"
        raise GoogleError("refused_key", why=str(why)[:200], email=acc.email)
    _tokens[acc.fingerprint] = (str(body["access_token"]), now + int(body.get("expires_in") or 3600) - 300)
    return _tokens[acc.fingerprint][0]


def _get(acc: Account, url: str, params: Dict[str, str]) -> Any:
    """A GET with the token; a token Google no longer takes (401) is replaced once."""
    for again in (True, False):
        r = _send("GET", url, params=params, headers={"Authorization": f"Bearer {_token(acc)}", "Accept": "application/json"})
        if r.status_code != 401 or not again:
            return r
        _tokens.pop(acc.fingerprint, None)
    return r


def _refusal(r: Any, acc: Account, src: Source, title: str = "", want: str = "", names: str = "") -> GoogleError:
    """Google's error → what the person should do."""
    err = _body(r).get("error")
    err = err if isinstance(err, dict) else {"message": str(err or "")}
    status, why = str(err.get("status") or ""), str(err.get("message") or "")[:200]
    reasons = {str(d.get("reason")) for d in err.get("details") or [] if isinstance(d, dict)}
    if r.status_code == 429:
        return GoogleError("busy")
    if r.status_code >= 500:
        return GoogleError("down", status=r.status_code)
    if r.status_code == 401:
        return GoogleError("refused_key", why=why or "HTTP 401", email=acc.email)
    if r.status_code == 403 and ({"SERVICE_DISABLED", "accessNotConfigured"} & reasons
                                 or "has not been used" in why or "is disabled" in why):
        return GoogleError("api_off", project=acc.project)
    if r.status_code == 403:
        return GoogleError("not_shared", sheet_id=src.sheet_id, email=acc.email)
    if r.status_code == 404:
        return GoogleError("not_found", sheet_id=src.sheet_id, email=acc.email)
    if r.status_code == 400 and (status == "FAILED_PRECONDITION" or "not supported for this document" in why):
        return GoogleError("not_native", sheet_id=src.sheet_id, email=acc.email)
    if r.status_code == 400 and want:
        return GoogleError("bad_range", title=title or src.sheet_id, range=want, why=why, sheets=names)
    return GoogleError("failed", status=r.status_code, why=why or status)


@dataclass
class Meta:
    title: str
    sheets: List[Tuple[int, str, bool]]               # (sheetId, title, hidden), in the spreadsheet's order
    at: float


def _spreadsheet(acc: Account, src: Source, fresh: bool = False) -> Meta:
    hit = _meta.get(src.sheet_id)
    if hit and not fresh and _now() - hit.at < META_SECONDS:
        return hit
    r = _get(acc, f"{API}/{quote(src.sheet_id, safe='')}",
             {"fields": "properties.title,sheets.properties(sheetId,title,index,hidden)"})
    if r.status_code >= 400:
        raise _refusal(r, acc, src)
    body = _body(r)
    tabs = [s.get("properties") or {} for s in body.get("sheets") or [] if isinstance(s, dict)]
    tabs.sort(key=lambda p: int(p.get("index") or 0))
    meta = Meta(str((body.get("properties") or {}).get("title") or src.sheet_id),
                [(int(p.get("sheetId") or 0), str(p.get("title") or ""), bool(p.get("hidden"))) for p in tabs], _now())
    _meta[src.sheet_id] = meta
    return meta


def _pick(meta: Meta, name: Optional[str], gid: Optional[int]) -> Tuple[int, str]:
    """The sheet asked for by name (case aside), else the one the address pointed at, else the first visible one."""
    if name:
        found = next((s for s in meta.sheets if s[1] == name), None) or \
            next((s for s in meta.sheets if s[1].casefold() == name.casefold()), None)
        if found is None:
            raise sheets.SheetError("sheet.no_sheet", file=meta.title, sheet=name, sheets=", ".join(s[1] for s in meta.sheets))
        return found[0], found[1]
    found = next((s for s in meta.sheets if gid is not None and s[0] == gid), None) or \
        next((s for s in meta.sheets if not s[2]), None) or (meta.sheets[0] if meta.sheets else (0, "", False))
    return found[0], found[1]


@dataclass
class Fetched:
    """One read of a Google sheet: its rows as the API gave them, and where they came from."""
    rows: List[List[Any]]
    title: str                                        # the spreadsheet's name
    sheet: str                                        # the sheet (tab) read
    sheets: List[str]                                 # every sheet of the spreadsheet
    range: str                                        # as Google names it: Sotuv!A1:F1000
    first_row: int                                    # the sheet's number of rows[0]
    read: float                                       # when it was read (seconds since the epoch)
    url: str                                          # the sheet's address, for a person to open it
    version: int                                      # this read, for sheets.typed to keep its typed rows
    at: float = 0.0                                   # when it was read (monotonic): kept ROWS_SECONDS


def rows(src: Source, sheet: Optional[str] = None, key: Optional[str] = None) -> Fetched:
    """The rows of a Google sheet: the range's own sheet, else `sheet`, else the one its address pointed at, else the
    first visible one. Kept ROWS_SECONDS; when Google is busy or away, the copy read before answers. `key`: the service
    account's key when it is not in this process's environment (the web pages read it from the company's .env)."""
    acc = account(key)
    named, cells = split_range(src.range)
    with _lock:
        kept = _meta.get(src.sheet_id)
        meta = _spreadsheet(acc, src)
        try:
            sid, title = _pick(meta, named or sheet, src.gid)
        except sheets.SheetError:
            if meta is not kept:                       # just read: the sheet is really not there
                raise
            meta = _spreadsheet(acc, src, fresh=True)  # a sheet added since the title and sheets were read
            sid, title = _pick(meta, named or sheet, src.gid)
        want = _a1(title, cells)
        k = (src.sheet_id, want)
        hit = _rows.get(k)
        if hit and _now() - hit.at < ROWS_SECONDS:
            _rows.move_to_end(k)
            return hit
        try:
            got = _values(acc, src, meta, sid, title, want)
        except GoogleError as exc:
            if hit and exc.code in PASSING:
                return hit
            raise
        _rows[k] = got
        _rows.move_to_end(k)
        while len(_rows) > sheets.KEEP:
            _rows.popitem(last=False)
        return got


def _values(acc: Account, src: Source, meta: Meta, sid: int, title: str, want: str) -> Fetched:
    r = _get(acc, f"{API}/{quote(src.sheet_id, safe='')}/values/{quote(want, safe='')}",
             {"majorDimension": "ROWS", "valueRenderOption": "UNFORMATTED_VALUE", "dateTimeRenderOption": "SERIAL_NUMBER"})
    if r.status_code >= 400:
        raise _refusal(r, acc, src, meta.title, want, ", ".join(s[1] for s in meta.sheets))
    body = _body(r)
    values = [list(row) if isinstance(row, list) else [] for row in body.get("values") or []]
    if len(values) > MAX_ROWS:
        raise GoogleError("too_big", title=meta.title, n=MAX_ROWS)
    got = str(body.get("range") or want)
    return Fetched(values, meta.title, title, [s[1] for s in meta.sheets], got, _first_row(split_range(got)[1]), time.time(),
                   f"{src.url}/edit#gid={sid}", next(_versions), _now())


def load(table: Dict[str, Any], kind: str, marketplace: str = str(DEFAULT_MARKETPLACE), key: Optional[str] = None) -> sheets.Loaded:
    """A table whose source is a Google sheet, typed exactly as a file's would be (agentco/sheets.py)."""
    src = source(table)
    if src is None:
        raise GoogleError("bad_source", source="{}")
    got = rows(src, table.get("sheet"), key)
    origin = {"google": got.title, "url": got.url, "sheet": got.sheet, "range": got.range}
    return sheets.typed(kind, table, got.rows, file=got.title, sheet=got.sheet, updated=got.read,
                        version=(src.sheet_id, got.range, got.version), first_row=got.first_row, origin=origin,
                        marketplace=marketplace)
