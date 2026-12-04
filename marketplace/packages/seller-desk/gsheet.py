"""The seller's leads, also as rows of the company's own Google Sheet (docs/seller-desk.md → Leads in a Google Sheet),
so the company's people see them where they already work; with `sheet.messages_tab`, every message of every channel
too (append_rows, MESSAGE_COLUMNS). Google's official Sheets API with the company's service account (its JSON key, in
the company's .env as GOOGLE_SHEETS_KEY, else the Google key saved on the Connections page: the JSON itself, or its
base64), never a browser or a person's sign-in. The spreadsheet is the package's `sheet.spreadsheet` setting (its id, its address, or its name:
then found among the files shared with the service account), the tab `sheet.tab` ("lidlar"). The spreadsheet must be
shared with the service account's e-mail (Editor).

Each lead is one appended row; the first row is the columns' names when the tab is empty. What comes back is the
row's own address (…/edit#gid=<tab>&range=A<row>), which the lead keeps and the managers' message links to.
The key is signed here (RS256, the `cryptography` the platform already has): no Google library. Nothing of the key is
ever logged or returned; an error says what to fix in words.
"""

from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import httpx

SCOPES = "https://www.googleapis.com/auth/spreadsheets https://www.googleapis.com/auth/drive.metadata.readonly"
SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
DRIVE = "https://www.googleapis.com/drive/v3/files"
TOKEN_URI = "https://oauth2.googleapis.com/token"
SHEET_ID = re.compile(r"(?:/spreadsheets/d/)?([A-Za-z0-9_-]{25,80})(?:[/?#].*)?$")
COLUMNS = ["Sana", "Kanal", "Username", "Ism familiya", "Telefon", "Nima olmoqchi", "Nima so'radi", "Summa (so'm)",
           "Chat", "Lid #"]
MESSAGE_COLUMNS = ["Sana", "Kanal", "Brend", "Mijoz", "Username", "Kim yozdi", "Xabar", "Holat", "Chat", "Mijoz #",
                   "Xabar #"]

_lock = threading.Lock()
_token: Dict[str, Any] = {}                 # the access token and when it ends, per service account
_found: Dict[str, Tuple[str, int]] = {}     # (spreadsheet setting, tab) → (spreadsheet id, tab's gid)


class SheetError(RuntimeError):
    pass


KEYS = ("GOOGLE_SHEETS_KEY", "GOOGLE_SERVICE_ACCOUNT_JSON")   # this package's own, else the one saved on Connections


def has_key(env: Optional[Dict[str, str]] = None) -> bool:
    env = env if env is not None else os.environ
    return any(str(env.get(k) or "").strip() for k in KEYS)


def key(env: Optional[Dict[str, str]] = None) -> Optional[Dict[str, Any]]:
    """The service account's key from GOOGLE_SHEETS_KEY, else GOOGLE_SERVICE_ACCOUNT_JSON (the Google key saved on
    the Connections page for the spreadsheet system) — JSON, or base64 of it; None when neither is set."""
    env = env if env is not None else os.environ
    raw = next((str(env.get(k) or "").strip() for k in KEYS if str(env.get(k) or "").strip()), "")
    if not raw:
        return None
    try:
        data = json.loads(raw if raw.startswith("{") else base64.b64decode(raw).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise SheetError("GOOGLE_SHEETS_KEY is not a service account's JSON key") from None
    if not isinstance(data, dict) or not data.get("client_email") or not data.get("private_key"):
        raise SheetError("GOOGLE_SHEETS_KEY is not a service account's JSON key (no client_email or private_key)")
    return data


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _access(k: Dict[str, Any]) -> str:
    """A short-lived access token for the service account (Google's JWT bearer grant), kept until a minute before it
    ends."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    email = str(k["client_email"])
    with _lock:
        hit = _token.get(email)
        if hit and hit[1] - 60 > time.time():
            return hit[0]
    now = int(time.time())
    header = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = _b64(json.dumps({"iss": email, "scope": SCOPES, "aud": k.get("token_uri") or TOKEN_URI,
                              "iat": now, "exp": now + 3600}).encode())
    try:
        private = serialization.load_pem_private_key(str(k["private_key"]).encode(), password=None)
        signature = private.sign(f"{header}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
    except (ValueError, TypeError):
        raise SheetError("the service account's private key could not be read") from None
    try:
        r = httpx.post(k.get("token_uri") or TOKEN_URI, timeout=20,
                       data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                             "assertion": f"{header}.{claims}.{_b64(signature)}"})
    except httpx.HTTPError as exc:
        raise SheetError(f"Google could not be reached ({type(exc).__name__})") from None
    if r.status_code != 200:
        raise SheetError(f"Google refused the service account ({r.status_code}): is the key still active?")
    token = str(r.json().get("access_token") or "")
    with _lock:
        _token[email] = (token, now + int(r.json().get("expires_in") or 3600))
    return token


def _call(token: str, method: str, url: str, **kw: Any) -> Dict[str, Any]:
    try:
        r = httpx.request(method, url, headers={"Authorization": f"Bearer {token}"}, timeout=30, **kw)
    except httpx.HTTPError as exc:
        raise SheetError(f"Google could not be reached ({type(exc).__name__})") from None
    if r.status_code == 403:
        try:
            said = str((r.json().get("error") or {}).get("message") or "")
        except ValueError:
            said = ""
        if re.search(r"has not been used|is disabled|API has not been", said):
            api = "Google Drive API" if "drive" in url else "Google Sheets API"
            raise SheetError(f"the {api} is off in the key's Google Cloud project: turn it on (APIs & Services → "
                             f"Library → {api} → Enable), or give the spreadsheet by its address")
        raise SheetError("the spreadsheet is not shared with the service account (share it with its e-mail, Editor)")
    if r.status_code == 404:
        raise SheetError("the spreadsheet or its tab was not found")
    if r.status_code >= 400:
        try:
            said = str((r.json().get("error") or {}).get("message") or "")[:200]
        except ValueError:
            said = ""
        raise SheetError(f"Google answered {r.status_code}{': ' + said if said else ''}")
    return r.json() if r.content else {}


def _where(token: str, spreadsheet: str, tab: str) -> Tuple[str, int]:
    """(spreadsheet id, the tab's gid): the setting as an id or an address, else a name among the shared files. A tab
    the spreadsheet does not have yet is added (the owner, 2026-11-21: «xabarlar» beside «Lidlar»)."""
    hit = _found.get(f"{spreadsheet}\n{tab}")
    if hit:
        return hit
    m = SHEET_ID.search(spreadsheet.strip())           # an id, or the address the browser shows
    sid = m.group(1) if m and not re.search(r"\s", spreadsheet.strip()) and len(spreadsheet.strip()) >= 25 else ""
    if not sid:
        name = spreadsheet.replace("\\", "\\\\").replace("'", "\\'")
        files = _call(token, "GET", DRIVE, params={
            "q": f"name = '{name}' and mimeType = 'application/vnd.google-apps.spreadsheet' and trashed = false",
            "fields": "files(id,name)", "pageSize": 5, "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"})
        found = files.get("files") or []
        if not found:
            raise SheetError(f"no spreadsheet named «{spreadsheet}» is shared with the service account")
        sid = str(found[0]["id"])
    meta = _call(token, "GET", f"{SHEETS}/{sid}", params={"fields": "sheets.properties(sheetId,title)"})
    tabs = {str(s["properties"]["title"]).strip().lower(): int(s["properties"]["sheetId"]) for s in meta.get("sheets") or []}
    if tab.strip().lower() not in tabs:
        made = _call(token, "POST", f"{SHEETS}/{sid}:batchUpdate",
                     json={"requests": [{"addSheet": {"properties": {"title": tab.strip()}}}]})
        props = ((made.get("replies") or [{}])[0].get("addSheet") or {}).get("properties") or {}
        if "sheetId" not in props:
            raise SheetError(f"the spreadsheet has no tab «{tab}» and it could not be added")
        tabs[tab.strip().lower()] = int(props["sheetId"])
    where = (sid, tabs[tab.strip().lower()])
    _found[f"{spreadsheet}\n{tab}"] = where
    return where


def append(env: Dict[str, str], spreadsheet: str, tab: str, row: List[Any]) -> str:
    """Appends one lead's row (the columns' names first, when the tab is empty); the row's own address."""
    return append_rows(env, spreadsheet, tab, [row], COLUMNS)


def append_rows(env: Dict[str, str], spreadsheet: str, tab: str, rows: List[List[Any]], columns: List[str]) -> str:
    """Appends rows in one call (`columns` first, when the tab is empty); the first row's own address."""
    k = key(env)
    if k is None:
        raise SheetError("no Google key: GOOGLE_SHEETS_KEY, or the Google key on Connections (spreadsheets)")
    if not spreadsheet:
        raise SheetError("the seller-desk package's sheet.spreadsheet is not set")
    token = _access(k)
    sid, gid = _where(token, spreadsheet, tab)
    rng = quote(f"'{tab}'!A1:Z1", safe="")
    first = _call(token, "GET", f"{SHEETS}/{sid}/values/{rng}").get("values") or []
    if not first or not any(str(c).strip() for c in first[0]):
        _call(token, "PUT", f"{SHEETS}/{sid}/values/{rng}", params={"valueInputOption": "RAW"},
              json={"values": [columns]})
    target = quote(f"'{tab}'!A1", safe="")                  # quoted: a tab named with spaces is read as one
    done = _call(token, "POST", f"{SHEETS}/{sid}/values/{target}:append",
                 params={"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"},
                 json={"values": [[_cell(v) for v in row] for row in rows]})
    updated = str((done.get("updates") or {}).get("updatedRange") or "")
    at = re.search(r"![A-Z]+(\d+)", updated)
    return f"https://docs.google.com/spreadsheets/d/{sid}/edit#gid={gid}" + (f"&range=A{at.group(1)}" if at else "")


def _cell(value: Any) -> Any:
    """A cell as typed: numbers stay numbers; a text that Sheets would read as a formula or a number (=…, +998…) is
    kept as the text it is."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    text = str(value if value is not None else "")
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text
