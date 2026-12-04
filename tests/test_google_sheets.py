"""Google Sheets as a spreadsheet source (the spreadsheets package's connector `sheets`, its gsheets.py): a company's
Google sheet, shared with its service account, answers the agents' sales and stock questions exactly like the same
table in a file would. Google is faked here: its token endpoint checks the signed JWT, its Sheets API answers rows."""

from __future__ import annotations

import base64
import json
import sys
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urlsplit

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from agentco import contracts, sheets
from agentco.runtime.connectors import load_python_tools
from test_data import xlsx

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
PACKAGE = MARKET / "packages" / "spreadsheets"
SHEET_ID = "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms"
EMAIL = "agentco-reader@demo-project.iam.gserviceaccount.com"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://sheets.googleapis.com/v4/spreadsheets"


def serial(d: date) -> int:
    """A date as the Sheets API gives it with dateTimeRenderOption=SERIAL_NUMBER (day 0 = 1899-12-30, as Excel)."""
    return (d - date(1899, 12, 30)).days


SALES = [["Sotuv hisoboti — oktabr 2026"], [],
         ["Sana", "Filial", "Mahsulot", "Soni", "Summa", "Chek"],
         [serial(date(2026, 10, 1)), "Chilonzor", "Lavash", 2, "64 000", "C1"],
         [serial(date(2026, 10, 1)), "Chilonzor", "Burger", 1, 30000, "C1"],
         [serial(date(2026, 10, 1)), "Yunusobod", "Lavash", 3, 96000, "C2"],
         [serial(date(2026, 10, 2)), "Chilonzor", "Lavash", 1, 32000, "C3"],
         [serial(date(2026, 10, 2)), "Yunusobod", "Shaurma", 2, "56 000,00", "C4"],
         [],
         ["Jami", "", "", 9, 278000]]
STOCK = [["Товар", "Остаток", "Склад", "Артикул"], ["Lavash", 120, "Chilonzor", "LV-1"], ["Burger", 5, "Chilonzor", "BG-1"],
         ["Shaurma", 40, "Yunusobod", "SH-1"], ["Sous", 46, "Chilonzor", "SO-1"], ["Итого", 211]]
SALES_COLUMNS = {"date": "Sana", "branch": "Filial", "product": "Mahsulot", "quantity": "Soni", "revenue": "Summa", "receipt": "Chek"}
STOCK_COLUMNS = {"product": "Товар", "quantity": "Остаток", "branch": "Склад", "sku": "Артикул"}


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def service_key(private_key) -> dict:
    """A service account's JSON key as Google Cloud gives it (a test key, made here)."""
    pem = private_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return {"type": "service_account", "project_id": "demo-project", "private_key_id": "k1d", "private_key": pem.decode(),
            "client_email": EMAIL, "client_id": "1234567890", "token_uri": TOKEN_URL}


@pytest.fixture(scope="module")
def rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeGoogle:
    """oauth2.googleapis.com/token (checks the JWT's signature and claims) and the Sheets API v4 (title, sheets, values)."""

    def __init__(self, public_key):
        self.public_key = public_key
        self.calls = []                       # (kind, detail)
        self.claims = []
        self.tokens = set()
        self.shared = {SHEET_ID}
        self.api_on = True
        self.answers = []                     # forced statuses for the next values reads: (status, headers)
        self.spreadsheet = {"title": "Savdo 2026", "sheets": [(0, "Sotuv", SALES), (777, "Qoldiq", STOCK), (5, "Eski", [["x"]])]}

    def request(self, method, url, params=None, data=None, headers=None, timeout=None, **kw):
        assert timeout, "every call to Google has a timeout"
        req = httpx.Request(method, url)
        if url == TOKEN_URL:
            return self._token(data, req)
        assert url.startswith(API + "/") and method == "GET"
        if (headers or {}).get("Authorization", "")[len("Bearer "):] not in self.tokens:
            self.calls.append(("401", url))
            return httpx.Response(401, json={"error": {"code": 401, "message": "Request had invalid authentication credentials.",
                                                       "status": "UNAUTHENTICATED"}}, request=req)
        path = urlsplit(url).path[len("/v4/spreadsheets/"):]
        sheet_id, _, rest = path.partition("/")
        if not self.api_on:
            return httpx.Response(403, json={"error": {
                "code": 403, "status": "PERMISSION_DENIED",
                "message": "Google Sheets API has not been used in project 123 before or it is disabled.",
                "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "SERVICE_DISABLED"}]}}, request=req)
        if sheet_id not in self.shared:
            code, status = (403, "PERMISSION_DENIED") if sheet_id.startswith("1Bxi") else (404, "NOT_FOUND")
            return httpx.Response(code, json={"error": {"code": code, "message": "The caller does not have permission",
                                                        "status": status}}, request=req)
        if not rest:
            assert params["fields"] == "properties.title,sheets.properties(sheetId,title,index,hidden)"
            self.calls.append(("meta", sheet_id))
            return httpx.Response(200, json={"spreadsheetId": sheet_id, "properties": {"title": self.spreadsheet["title"]}, "sheets": [
                {"properties": {"sheetId": sid, "title": title, "index": i}} for i, (sid, title, _) in enumerate(self.spreadsheet["sheets"])]},
                request=req)
        assert rest.startswith("values/")
        assert params == {"majorDimension": "ROWS", "valueRenderOption": "UNFORMATTED_VALUE", "dateTimeRenderOption": "SERIAL_NUMBER"}
        wanted = unquote(rest[len("values/"):])
        self.calls.append(("values", wanted))
        if self.answers:
            status, extra = self.answers.pop(0)
            return httpx.Response(status, json={"error": {"code": status, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}},
                                  headers=extra, request=req)
        name, _, cells = wanted.rpartition("!") if "!" in wanted else (wanted, "", "")
        name = name[1:-1].replace("''", "'") if name.startswith("'") else name
        rows = next((r for _, title, r in self.spreadsheet["sheets"] if title == name), None)
        if rows is None:
            return httpx.Response(400, json={"error": {"code": 400, "message": f"Unable to parse range: {wanted}",
                                                       "status": "INVALID_ARGUMENT"}}, request=req)
        start = int("".join(ch for ch in cells.split(":")[0] if ch.isdigit()) or 1)
        shown = f"'{name}'" if " " in name else name
        return httpx.Response(200, json={"range": f"{shown}!A{start}:Z1000", "majorDimension": "ROWS", "values": rows[start - 1:]},
                              request=req)

    def _token(self, data, req):
        assert data["grant_type"] == "urn:ietf:params:oauth:grant-type:jwt-bearer"
        head, body, sig = data["assertion"].split(".")
        try:
            self.public_key.verify(unb64(sig), f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
        except Exception:  # noqa: BLE001 — any bad signature is Google's invalid_grant
            self.calls.append(("token-refused", None))
            return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Invalid JWT Signature."}, request=req)
        header, claims = json.loads(unb64(head)), json.loads(unb64(body))
        assert header == {"alg": "RS256", "typ": "JWT", "kid": "k1d"}
        self.claims.append(claims)
        token = f"ya29.test-{len(self.claims)}"
        self.tokens.add(token)
        self.calls.append(("token", None))
        return httpx.Response(200, json={"access_token": token, "expires_in": 3599, "token_type": "Bearer"}, request=req)

    def count(self, kind):
        return sum(1 for k, _ in self.calls if k == kind)


def google_module():
    """gsheets.py as the connector loaded it (once per process, shared by the pos and stock copies)."""
    load_python_tools("sheets", "tools.py", "mock", MARKET, base=PACKAGE)
    return next(m for n, m in sys.modules.items() if n.startswith("agentco_sheets_google_"))


@pytest.fixture()
def google(tmp_path, monkeypatch, rsa_key):
    folder = tmp_path / "client-demo"
    (folder / "sheets").mkdir(parents=True)
    for k, v in {"COMPANY_DIR": str(folder), "COMPANY_TIMEZONE": "Asia/Tashkent", "COMPANY_LANGUAGE": "en", "COMPANY_CURRENCY": "UZS",
                 "GOOGLE_SERVICE_ACCOUNT_JSON": json.dumps(service_key(rsa_key))}.items():
        monkeypatch.setenv(k, v)
    gs = google_module()
    gs.forget()
    fake = FakeGoogle(rsa_key.public_key())
    monkeypatch.setattr(httpx, "request", fake.request)
    waits = []
    monkeypatch.setattr(gs, "_pause", waits.append)
    fake.module, fake.waits, fake.folder = gs, waits, folder
    yield fake
    gs.forget()


def connector(tables, mode="real"):
    return load_python_tools("sheets", "tools.py", mode, MARKET, base=PACKAGE, config={"tables": tables})


def google_table(columns, range_="", address=SHEET_ID, **more):
    src = {"google": address, **({"range": range_} if range_ else {})}
    return {"source": src, "columns": columns, **more}


# ------------------------------------------------------------------ the same answers as a file
def test_a_google_sheet_is_typed_and_answers_exactly_like_the_same_file(google):
    (google.folder / "sheets" / "savdo.xlsx").write_bytes(
        xlsx({"Sotuv": [[None if c == "" else c for c in r] for r in SALES]}, date_cells={("Sotuv", r, 0) for r in range(3, 8)}))
    from_file = {"file": "savdo.xlsx", "sheet": "Sotuv", "columns": SALES_COLUMNS}
    from_google = google_table(SALES_COLUMNS, "Sotuv")
    file_rows = sheets.load(google.folder, from_file, "sales")
    google_rows = google.module.load(from_google, "sales")
    assert google_rows.rows == file_rows.rows and len(google_rows.rows) == 5                  # dates, "64 000", "56 000,00"
    assert (google_rows.skipped, google_rows.bad, google_rows.first_bad) == (file_rows.skipped, file_rows.bad, file_rows.first_bad) \
        == (1, {"date": 1}, {"date": 10})                                                   # the "Jami" line, numbered as in the sheet

    by_file, by_google = connector({"sales": from_file}), connector({"sales": from_google})
    f, g = by_file["sales_summary"]("2026-10-01", "2026-10-02"), by_google["sales_summary"]("2026-10-01", "2026-10-02")
    assert contracts.check_answer("pos", "sales_summary", g) == [] and "demo" not in g
    assert {k: v for k, v in g.items() if k != "source"} == {k: v for k, v in f.items() if k != "source"}
    assert g["branches"][0]["revenue"] == {"UZS": 126000}
    assert g["source"] == {"google": "Savdo 2026", "url": f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit#gid=0",
                           "sheet": "Sotuv", "range": "Sotuv!A1:Z1000", "updated": g["source"]["updated"], "rows": 5}
    assert by_google["list_branches"]() == by_file["list_branches"]()
    assert by_google["product_search"]("lav")["products"] == by_file["product_search"]("lav")["products"]
    assert google.count("token") == 1 and google.count("meta") == 1 and google.count("values") == 1   # kept a minute

    # stock from the second sheet, picked by the address's #gid; slow movers join it with the sales sheet
    stock = google_table(STOCK_COLUMNS, address=f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit#gid=777")
    both = connector({"sales": from_google, "stock": stock})
    levels = both["stock_levels"](query="shaurma")
    assert contracts.check_answer("stock", "stock_levels", levels) == [] and levels["source"]["sheet"] == "Qoldiq"
    assert levels["rows"] == [{"branch_id": "Yunusobod", "branch": "Yunusobod", "product": "Shaurma", "product_id": "SH-1",
                               "sellable": 40, "reserved": None, "in_transit": None}]
    assert len(both["stock_levels"]()["rows"]) == 4                                          # "Итого" is not a product
    slow = both["slow_movers"](days=30)
    assert slow["slow_movers"][0]["product"] == "Sous" and slow["sales_source"]["google"] == "Savdo 2026"
    mixed = connector({"sales": from_file, "stock": stock})                                   # a file and a Google sheet together
    assert mixed["product_search"]("burger")["products"][0]["stock"] == 5


def test_a_range_names_its_sheet_and_rows_keep_the_sheets_numbers(google):
    gs = google.module
    assert gs.split_range("Sotuv!A3:F") == ("Sotuv", "A3:F")
    assert gs.split_range("'Sotuv 2026'!A:F") == ("Sotuv 2026", "A:F")
    assert gs.split_range("'It''s'!B2") == ("It's", "B2")
    assert gs.split_range("A1:F") == (None, "A1:F") and gs.split_range("Qoldiq") == ("Qoldiq", "")
    assert gs.source({"file": "savdo.xlsx"}) is None                                         # a file, as before
    url = f"https://docs.google.com/spreadsheets/u/0/d/{SHEET_ID}/edit?gid=777#gid=777"
    assert gs.source({"source": {"google": url, "range": "A1:D"}}) == gs.Source(SHEET_ID, "A1:D", 777)
    loaded = gs.load(google_table(SALES_COLUMNS, "Sotuv!A3:F"), "sales")                      # the range starts at the header
    assert len(loaded.rows) == 5 and loaded.first_bad == {"date": 10} and loaded.origin["range"] == "Sotuv!A3:Z1000"
    assert ("values", "'Sotuv'!A3:F") in google.calls
    named = gs.load(google_table(STOCK_COLUMNS, "A1:D", sheet="qoldiq"), "stock")              # `sheet` as for a file, case aside
    assert named.sheet == "Qoldiq" and len(named.rows) == 4
    tools = connector({"sales": google_table(SALES_COLUMNS, "Hisobot!A:F")})
    assert tools["sales_summary"]()["error"] == "Savdo 2026 has no sheet 'Hisobot'. Its sheets: Sotuv, Qoldiq, Eski."
    renamed = connector({"sales": google_table(dict(SALES_COLUMNS, revenue="Tushum"), "Sotuv")})
    assert "Savdo 2026 has no column 'Tushum'" in renamed["sales_summary"]()["error"]
    for wrong in ({"google": "not an id"}, "savdo.xlsx", {"google": "https://docs.google.com/spreadsheets/d/e/2PACX/pubhtml"}):
        answer = connector({"sales": {"source": wrong, "columns": SALES_COLUMNS}})["sales_summary"]()
        assert "write source: {google: <the sheet's address or id>" in answer["error"]


# ------------------------------------------------------------------ the key, the token, the quota
def test_the_token_is_a_jwt_signed_with_the_service_accounts_key_and_kept(google, rsa_key, monkeypatch):
    gs = google.module
    tools = connector({"sales": google_table(SALES_COLUMNS, "Sotuv")})
    assert tools["sales_summary"]("2026-10-01", "2026-10-01")["branches"]
    claims = google.claims[0]
    assert (claims["iss"], claims["scope"], claims["aud"]) == (EMAIL, "https://www.googleapis.com/auth/spreadsheets.readonly", TOKEN_URL)
    assert claims["exp"] - claims["iat"] == 3600
    monkeypatch.setattr(gs, "ROWS_SECONDS", 0)                                               # the next question reads again
    google.tokens.clear()                                                                      # Google no longer takes the token
    assert tools["sales_summary"]("2026-10-02", "2026-10-02")["branches"]
    assert google.count("401") == 1 and google.count("token") == 2                           # replaced once, then read
    acc = gs.account()
    assert "PRIVATE KEY" not in repr(acc) and acc.email == EMAIL                               # the key never shows
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", base64.b64encode(json.dumps(service_key(rsa_key)).encode()).decode())
    assert gs.account().email == EMAIL                                                         # the JSON in base64 works too


def test_a_429_waits_and_asks_again_and_a_busy_google_answers_from_the_copy_read_before(google, monkeypatch):
    gs = google.module
    monkeypatch.setattr(gs.random, "random", lambda: 0.5)
    tools = connector({"sales": google_table(SALES_COLUMNS, "Sotuv")})
    google.answers = [(429, {"Retry-After": "3"}), (503, {})]
    first = tools["sales_summary"]("2026-10-01", "2026-10-02")
    assert first["branches"] and google.waits == [3.0, 2.5] and google.count("values") == 3   # Retry-After, then 2 s + random
    monkeypatch.setattr(gs, "ROWS_SECONDS", 0)
    google.answers = [(429, {})] * 4                                                          # still refused after four asks
    again = tools["sales_summary"]("2026-10-01", "2026-10-02")
    assert again == first and google.waits[2:] == [1.5, 2.5, 4.5]                            # the copy read before answers
    gs.forget()
    google.answers = [(429, {})] * 4                                                          # and with no copy: say so
    busy = tools["sales_summary"]("2026-10-01", "2026-10-02")
    assert busy["error"] == "Google Sheets allows no more reads just now (60 a minute): ask again in a minute."
    assert "unavailable" not in busy


# ------------------------------------------------------------------ what the person must do
def test_a_sheet_not_shared_says_whom_to_share_it_with_and_keys_are_named_never_shown(google, monkeypatch, rsa_key):
    private = service_key(rsa_key)["private_key"]
    google.shared.clear()
    tools = connector({"sales": google_table(SALES_COLUMNS)})
    answer = tools["sales_summary"]()
    assert answer["error"] == (f"The Google sheet {SHEET_ID} is not shared with the service account: open the sheet → Share → "
                               f"add {EMAIL} as Viewer.")
    assert answer["share_with"] == EMAIL and "unavailable" not in answer
    other = connector({"sales": google_table(SALES_COLUMNS, address="9" * 44)})["sales_summary"]()
    assert other["error"].startswith(f"The service account sees no Google sheet {'9' * 44}") and EMAIL in other["error"]
    google.shared.add(SHEET_ID)
    google.api_on = False
    assert "Google Sheets API is not turned on" in tools["list_branches"]()["error"] and "demo-project" in tools["list_branches"]()["error"]
    google.api_on = True

    monkeypatch.setenv("COMPANY_LANGUAGE", "uz")
    google.shared.clear()
    uz = connector({"sales": google_table(SALES_COLUMNS)})["sales_summary"]()
    assert "ulashilmagan" in uz["error"] and EMAIL in uz["error"]
    monkeypatch.setenv("COMPANY_LANGUAGE", "en")
    google.shared.add(SHEET_ID)

    answers = []
    monkeypatch.delenv("GOOGLE_SERVICE_ACCOUNT_JSON")
    answers.append(connector({"sales": google_table(SALES_COLUMNS)})["sales_summary"]())
    assert answers[-1]["needs"] == ["GOOGLE_SERVICE_ACCOUNT_JSON"] and "Google Sheets is not connected" in answers[-1]["error"]
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", "{not json")
    answers.append(tools["sales_summary"]())
    assert "is not a Google service account's JSON key (not JSON)" in answers[-1]["error"]
    wrong = rsa.generate_private_key(public_exponent=65537, key_size=2048)                    # a key Google does not know
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", json.dumps(service_key(wrong)))
    answers.append(tools["sales_summary"]())
    assert answers[-1]["error"].startswith("Google refused the service account's key (Invalid JWT Signature.)")
    assert answers[-1]["needs"] == ["GOOGLE_SERVICE_ACCOUNT_JSON"] and google.count("token-refused") == 1
    assert all(private[40:80] not in json.dumps(a) and "PRIVATE KEY" not in json.dumps(a) for a in answers)
    assert connector({}, mode="mock")["sales_summary"]()["demo"] is True                     # demo mode never asks Google


# ------------------------------------------------------------------ on the web pages: the key, then the sheet
def pages_company(tmp_path, monkeypatch, run=None):
    """A company for the pages (its .env holds the key once saved: the pages never read it from their own environment)."""
    from test_permissions import company as make_company
    from agentco.apps.pages.services.data import Data
    from agentco.apps.pages.services.sheets import Sheets
    monkeypatch.delenv("GOOGLE_SERVICE_ACCOUNT_JSON", raising=False)
    api, engine, _ = make_company(tmp_path)
    folder = tmp_path / "client-demo"
    restarts = []
    data = Data(folder, MARKET, restart=lambda f: restarts.append(f) or True, **({"run": run} if run else {}))
    page = Sheets(folder, MARKET, run=data.run, restart=data.restart)
    return folder, data, page, restarts, engine


def test_the_google_key_is_checked_kept_on_one_line_and_only_its_email_is_ever_shown(google, tmp_path, monkeypatch, rsa_key):
    from agentco.apps.pages.services.data import GOOGLE_KEY, DataError, clean_value
    from agentco.envfile import read_env, write_env
    folder, data, _, restarts, _ = pages_company(tmp_path, monkeypatch)
    key = service_key(rsa_key)
    secret = key["private_key"][40:120]
    pretty = json.dumps(key, indent=2)                                    # as the .json file has it: several lines

    sheets_card = next(s for s in data.connections("en")["systems"] if s["id"] == "sheets")
    assert sheets_card["state"] == "unused" and sheets_card["capabilities"] == [] and sheets_card["sheets"]   # listed before use
    assert [(k["var"], k["set"], k["file"]) for k in sheets_card["keys"]] == [(GOOGLE_KEY, False, ".json")]

    line = clean_value(GOOGLE_KEY, "﻿" + pretty + "\n", "en")          # a BOM and the file's own line breaks
    assert "\n" not in line and "'" not in line and json.loads(line) == key and line == clean_value(GOOGLE_KEY, line, "en")
    with_quote = clean_value(GOOGLE_KEY, json.dumps(dict(key, project_id="o'zbek")), "en")
    assert "'" not in with_quote and json.loads(with_quote)["project_id"] == "o'zbek"   # ': .env can quote it
    assert clean_value(GOOGLE_KEY, base64.b64encode(pretty.encode()).decode(), "en") == line   # base64 too
    assert clean_value(GOOGLE_KEY, "  ", "en") == ""
    wrong = {"{not json": "it is not JSON", json.dumps(dict(key, type="authorized_user")): "its type is not service_account",
             json.dumps({k: v for k, v in key.items() if k != "private_key"}): "client_email or private_key is missing",
             json.dumps(dict(key, private_key="-----BEGIN PRIVATE KEY-----\\nAAAA\\n-----END PRIVATE KEY-----\\n")):
                 "its private_key cannot be read",
             json.dumps(dict(key, note="x" * 8192)): "longer than a key can be"}
    for value, why in wrong.items():
        with pytest.raises(DataError) as refused:
            clean_value(GOOGLE_KEY, value, "en")
        assert refused.value.code == "data.google_key" and why in str(refused.value) and "IAM & Admin" in str(refused.value)
        assert secret not in str(refused.value) and "AAAA" not in str(refused.value)
    with pytest.raises(DataError) as uz:
        clean_value(GOOGLE_KEY, "{not json", "uz")
    assert "JSON kaliti emas" in str(uz.value)
    with pytest.raises(DataError) as other:                               # every other key: still one line, as before
        clean_value("BILLZ_SECRET_TOKEN", "a\nb", "en")
    assert other.value.code == "data.value_bad"

    with pytest.raises(DataError) as nothing:
        data.save_keys("sheets", {GOOGLE_KEY: " "}, "en")
    assert nothing.value.code == "data.keys_missing"
    with pytest.raises(DataError) as stranger:
        data.save_keys("sheets", {"BILLZ_SECRET_TOKEN": "x"}, "en")
    assert stranger.value.code == "data.no_key"
    with pytest.raises(DataError) as unused:                               # only the spreadsheet system before it is used
        data.save_keys("billz", {"BILLZ_SECRET_TOKEN": "x"}, "en")
    assert unused.value.code == "data.no_system"
    done = data.save_keys("sheets", {GOOGLE_KEY: pretty}, "en")
    assert done == {"message": f"The Google key is saved. Share each Google sheet with {EMAIL} as Viewer, then choose it on the "
                               "Spreadsheets page.", "restarted": False, "account": EMAIL}
    assert restarts == []                                                  # nothing uses it yet: nothing to restart
    assert read_env(folder / ".env")[GOOGLE_KEY] == line
    assert sum(raw.startswith(GOOGLE_KEY + "=") for raw in (folder / ".env").read_text().splitlines()) == 1
    assert secret not in json.dumps(done)

    page = data.connections("en")
    [saved] = next(s for s in page["systems"] if s["id"] == "sheets")["keys"]
    assert saved["set"] is True and saved["account"] == EMAIL and "problem" not in saved
    assert secret not in json.dumps(page) and "PRIVATE KEY" not in json.dumps(page)

    write_env(folder / ".env", {GOOGLE_KEY: "{not json"})                  # put there by hand, wrongly
    [broken] = next(s for s in data.connections("en")["systems"] if s["id"] == "sheets")["keys"]
    assert broken["set"] is True and "account" not in broken and "it is not JSON" in broken["problem"]


def test_agentco_check_takes_the_google_key_on_its_standard_input(google, tmp_path, monkeypatch, rsa_key, capsys):
    """What the Connections page's Check runs (`agentco check sheets --json --env-stdin`): the typed key reaches the
    connector through standard input only, and the sheet is read with it."""
    import io
    import os
    from agentco.cli import main
    from agentco.switch import read_company, write_company
    folder, _, _, _, _ = pages_company(tmp_path, monkeypatch)
    header, cfg = read_company(folder / "company.yaml")
    cfg.setdefault("packages", {})["spreadsheets"] = {"config": {"tables": {"sales": google_table(SALES_COLUMNS, "Sotuv")}}}
    cfg["connectors"]["pos"] = {"use": "sheets", "mode": "real"}
    write_company(folder / "company.yaml", header, cfg)
    argv = ["--marketplace", str(MARKET), "check", "sheets", "--json", "--real", "--company", str(folder), "--capability", "pos",
            "--env-stdin"]
    before = dict(os.environ)
    try:
        reports = []
        for given in ({}, {"GOOGLE_SERVICE_ACCOUNT_JSON": json.dumps(service_key(rsa_key))}):
            os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON", None)
            monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(given)))
            main(argv)
            reports.append(json.loads(capsys.readouterr().out.strip().splitlines()[-1]))
    finally:
        os.environ.clear()
        os.environ.update(before)
    without, with_key = reports
    said = json.dumps(without, ensure_ascii=False)                          # in the company's language (Uzbek here)
    assert without["ok"] is False and ("Google Sheets is not connected" in said or "Google Sheets ulanmagan" in said)
    tools = {t["tool"]: t for t in with_key["tools"]}
    assert with_key["ok"] is True and tools["sales_summary"]["ok"] and tools["list_branches"]["rows"] == 2
    assert google.count("token") == 1 and "PRIVATE KEY" not in json.dumps(with_key)


def test_the_spreadsheets_page_previews_checks_and_saves_a_google_sheet(google, tmp_path, monkeypatch, rsa_key):
    import subprocess
    from agentco.apps.pages.services.data import DataError
    from agentco.switch import read_company
    asked = []

    def run(cmd, input=None, **kw):                                         # the separate check process, as it answers
        asked.append((cmd, input))
        report = {"connector": "sheets", "mode": "real", "ok": True,
                  "tools": [{"capability": "pos", "tool": "sales_summary", "ok": True, "rows": 2, "seconds": 0.3}]}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(report) + "\n", "")
    folder, data, page, restarts, _ = pages_company(tmp_path, monkeypatch, run=run)
    secret = service_key(rsa_key)["private_key"][40:120]
    address = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit#gid=0"

    assert page.overview("en")["google"] == {"set": False, "account": None, "problem": None}
    with pytest.raises(DataError) as no_key:                               # the key first, on the Connections page
        page.preview_google({"google": address}, None, None, "sales", "en")
    assert no_key.value.code == "google.no_key" and "Connections page" in str(no_key.value)
    assert google.calls == []                                              # Google was not asked
    data.save_keys("sheets", {"GOOGLE_SERVICE_ACCOUNT_JSON": json.dumps(service_key(rsa_key), indent=1)}, "en")
    assert page.overview("en")["google"] == {"set": True, "account": EMAIL, "problem": None}

    seen = page.preview_google({"google": address}, None, None, "sales", "en")
    assert (seen["sheets"], seen["sheet"], seen["header_row"], seen["total"]) == (["Sotuv", "Qoldiq", "Eski"], "Sotuv", 3, 6)
    assert seen["headers"] == ["Sana", "Filial", "Mahsulot", "Soni", "Summa", "Chek"] and seen["guess"] == SALES_COLUMNS
    assert seen["rows"][0] == ["2026-10-01", "Chilonzor", "Lavash", 2, "64 000", "C1"]          # Google's day numbers as dates
    assert seen["samples"]["Sana"] == ["2026-10-01", "2026-10-02", "Jami"] and seen["samples"]["Soni"] == [2, 1, 3]
    assert seen["dates"] == {}                                             # no other column holds only dates
    google.spreadsheet["sheets"].append((9, "Kunlar", [["Kun", "Pul"], [serial(date(2026, 10, 5)), 100], [serial(date(2026, 10, 6)), 200]]))
    gs_days = page.preview_google({"google": SHEET_ID, "range": "Kunlar"}, None, None, None, "en")
    assert gs_days["samples"]["Kun"] == [46300, 46301]                     # not guessed as a date: as Google gave it,
    assert gs_days["dates"] == {"Kun": ["2026-10-05", "2026-10-06"]}       # and as dates, for a date field given it
    assert seen["google"]["title"] == "Savdo 2026" and seen["google"]["google"] == address and seen["file"] == ""
    stock = page.preview_google({"google": SHEET_ID, "range": "Qoldiq!A1:D"}, None, None, "stock", "en")
    assert stock["sheets"] == ["Qoldiq"] and stock["guess"] == STOCK_COLUMNS                     # the range names its sheet
    lower = page.preview_google({"google": SHEET_ID, "range": "Sotuv!A3:F"}, None, 3, "sales", "en")
    assert lower["header_row"] == 3 and lower["headers"][0] == "Sana"                            # numbered as in the sheet
    other = page.preview_google({"google": SHEET_ID}, "Qoldiq", None, None, "en")
    assert other["sheet"] == "Qoldiq" and "guess" not in other

    table = {"source": {"google": address}, "sheet": "Sotuv", "columns": SALES_COLUMNS}
    checked = page.check("sales", table, "en")
    assert (checked["summary"]["rows"], checked["summary"]["skipped"], checked["summary"]["file"]) == (5, 1, "Savdo 2026")
    assert checked["summary"]["source"]["sheet"] == "Sotuv" and checked["report"]["ok"]
    cmd, given = asked[-1]
    assert "--config-stdin" in cmd and json.loads(given)["tables"]["sales"] == {"source": {"google": address}, "sheet": "Sotuv",
                                                                                  "columns": SALES_COLUMNS}
    assert secret not in given and secret not in " ".join(cmd)                    # the key stays in .env: never sent on
    done = page.save("sales", table, "en")
    assert done == {"message": "Sales now come from Savdo 2026: the agents use it from their next question.", "restarted": True,
                    "google": SHEET_ID}
    cfg = read_company(folder / "company.yaml")[1]
    assert cfg["packages"]["spreadsheets"]["config"]["tables"]["sales"] == {"source": {"google": address}, "sheet": "Sotuv",
                                                                              "columns": SALES_COLUMNS}
    assert cfg["connectors"]["pos"] == {"use": "sheets", "mode": "real"} and restarts == [folder]
    kinds = {k["id"]: k for k in page.overview("en")["kinds"]}
    assert kinds["sales"]["active"] and kinds["sales"]["summary"]["rows"] == 5 and "problem" not in kinds["sales"]
    assert kinds["sales"]["summary"]["source"]["url"].endswith("#gid=0")
    with pytest.raises(DataError) as newer:                                 # a Google sheet changes in Google
        page.replace("sales", "x.xlsx", b"x", "en")
    assert newer.value.code == "sheet.g_newer"
    with pytest.raises(DataError) as bad_address:
        page.save("sales", {"source": {"google": "https://example.com/sheet"}, "columns": SALES_COLUMNS}, "en")
    assert bad_address.value.code == "google.bad_source" and "docs.google.com/spreadsheets/d/" in str(bad_address.value)
    with pytest.raises(DataError) as no_column:
        page.check("sales", dict(table, columns=dict(SALES_COLUMNS, revenue="Tushum")), "en")
    assert no_column.value.code == "sheet.no_column"

    # what goes wrong in Google, in the page's words and language
    gs = google.module
    gs.forget()
    google.shared.clear()
    with pytest.raises(DataError) as not_shared:
        page.preview_google({"google": address}, None, None, "sales", "en")
    assert not_shared.value.code == "google.not_shared" and f"add {EMAIL} as Viewer" in str(not_shared.value)
    with pytest.raises(DataError) as uz:
        page.preview_google({"google": address}, None, None, "sales", "uz")
    assert "ulashilmagan" in str(uz.value) and EMAIL in str(uz.value)
    problem = next(k for k in page.overview("en")["kinds"] if k["id"] == "sales")
    assert problem["code"] == "google.not_shared" and EMAIL in problem["problem"] and "summary" not in problem
    with pytest.raises(DataError) as missing:
        page.preview_google({"google": "9" * 44}, None, None, "sales", "en")
    assert missing.value.code == "google.not_found"
    google.shared.add(SHEET_ID)
    google.api_on = False
    with pytest.raises(DataError) as api_off:
        page.preview_google({"google": address}, None, None, "sales", "en")
    assert api_off.value.code == "google.api_off" and "Google Sheets API → Enable" in str(api_off.value)
    google.api_on = True
    with pytest.raises(DataError) as no_sheet:
        page.preview_google({"google": SHEET_ID, "range": "Hisobot!A:F"}, None, None, "sales", "en")
    assert "has no sheet 'Hisobot'" in str(no_sheet.value)
    stranger = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    data.save_keys("sheets", {"GOOGLE_SERVICE_ACCOUNT_JSON": json.dumps(service_key(stranger))}, "en")
    with pytest.raises(DataError) as refused:
        page.preview_google({"google": address}, None, None, "sales", "en")
    assert refused.value.code == "google.refused_key" and "Connections page" in str(refused.value) and EMAIL in str(refused.value)
    for told in (no_key, not_shared, missing, api_off, refused):
        assert secret not in str(told.value) and "PRIVATE KEY" not in str(told.value)


def test_the_pages_save_the_key_and_a_google_sheet_for_settings_only_audited_by_name(google, tmp_path, monkeypatch, rsa_key):
    import threading
    from agentco.apps.accounts.services import Auth
    from agentco.config.server import UIServer
    from test_auth import GOOD, Browser
    folder, data, _, _, engine = pages_company(tmp_path, monkeypatch)
    auth = Auth(engine.store)
    auth.accounts.create("egasi", GOOD, roles=["owner"])
    auth.accounts.create("korish", GOOD + "v", roles=["viewer"])
    server = UIServer(folder, 0, token="k" * 20, auth=auth, data=data)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    key = json.dumps(service_key(rsa_key), indent=2)
    secret = service_key(rsa_key)["private_key"][40:120]
    try:
        viewer, owner = Browser(server), Browser(server)
        viewer.call("POST", "/api/auth/login", {"login": "korish", "password": GOOD + "v"})
        owner.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD})
        values = {"connector": "sheets", "values": {"GOOGLE_SERVICE_ACCOUNT_JSON": key}}
        assert viewer.call("POST", "/api/data/connections/keys", values)[1]["code"] == "auth.forbidden"
        assert owner.call("POST", "/api/data/connections/keys", values, csrf=False)[0] == 403            # the CSRF header
        assert owner.call("GET", "/api/data/connections/keys")[0] == 404                         # a change: POST only
        status, saved, _ = owner.call("POST", "/api/data/connections/keys", values)
        assert status == 200 and saved["account"] == EMAIL and secret not in json.dumps(saved)
        status, page, _ = owner.call("GET", "/api/data/connections")
        sheets_card = next(s for s in page["systems"] if s["id"] == "sheets")
        assert sheets_card["keys"][0]["account"] == EMAIL and secret not in json.dumps(page)
        status, overview, _ = owner.call("GET", "/api/data/sheets")
        assert status == 200 and overview["google"]["account"] == EMAIL
        status, seen, _ = owner.call("POST", "/api/data/sheets/preview", {"google": SHEET_ID, "range": "Sotuv", "kind": "sales"})
        assert status == 200 and seen["guess"] == SALES_COLUMNS and seen["google"]["title"] == "Savdo 2026"
        table = {"source": {"google": SHEET_ID, "range": "Sotuv"}, "sheet": "Sotuv", "columns": SALES_COLUMNS}
        status, done, _ = owner.call("POST", "/api/data/sheets/save", {"kind": "sales", "table": table})
        assert status == 200 and done["message"].startswith("Sales now come from Savdo 2026")
        google.shared.clear()
        google.module.forget()
        status, refused, _ = owner.call("POST", "/api/data/sheets/preview?lang=uz", {"google": SHEET_ID, "kind": "sales"})
        assert status == 400 and refused["code"] == "google.not_shared" and "ulashilmagan" in refused["error"]
        rows = engine.store.query("SELECT kind, detail FROM audit WHERE agent='web' AND kind IN ('data.keys_saved', "
                                  "'data.sheet_saved') ORDER BY id")
        assert [(r["kind"], {k: v for k, v in json.loads(r["detail"]).items() if k != "ip"}) for r in rows] == [
            ("data.keys_saved", {"connector": "sheets", "keys": ["GOOGLE_SERVICE_ACCOUNT_JSON"], "user": "egasi"}),
            ("data.sheet_saved", {"kind": "sales", "sheet": "Sotuv", "google": SHEET_ID, "user": "egasi"})]
        every = json.dumps([dict(r) for r in engine.store.query("SELECT * FROM audit")], default=str)
        assert secret not in every and "PRIVATE KEY" not in every
    finally:
        server.shutdown()
        server.server_close()
