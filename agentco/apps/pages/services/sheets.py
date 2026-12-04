"""The Spreadsheets page (docs/data.md): a company's own Excel or CSV files, or its Google sheets, answer the agents'
questions instead of demo data, with no system and no API.

A file goes to the company's sheets/ folder; a Google sheet stays in Google, read through the Sheets API with the
service account whose key is saved on the Connections page (the package's gsheets.py, `sheets.google`), and is saved
as the table's `source: {google: <address>, range: …}`. Either way its columns are guessed from their names and a
person confirms them.
"Check" runs the `sheets` connector on that mapping before anything is saved (`agentco check sheets --config-stdin`,
in a separate process, the way the agents will ask). Saving writes company.yaml under its lock — the spreadsheets
package's settings, and for a main table (sales, stock) its capability's system — once the plan accepts it, and
restarts a running company so it applies at once. A newer copy of a file replaces it in place: the agents read it from
their next question, without a restart, as long as its columns are still there.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from agentco import sheets
from agentco.catalog import DEFAULT_MARKETPLACE, load_catalog
from agentco.envfile import read_env
from agentco.files import FileError, Table, read_tables
from agentco.switch import add, locked, read_company, write_company
from agentco.resolver import resolve
from agentco.schema import CompanyConfig
from agentco.setup_text import capability, text
from .data import CHECK_SECONDS, GOOGLE_KEY, Data, DataError, key_problem

PACKAGE, CONNECTOR = "spreadsheets", "sheets"
SHEET_MB = 20
GOOGLE_AWAY = ("busy", "down", "unreachable", "failed")       # Google, not the person, is the problem: 502


class Sheets:
    def __init__(self, company_dir: Path, marketplace: Path = DEFAULT_MARKETPLACE,
                 run: Callable[..., Any] = subprocess.run, restart: Optional[Callable[[Path], bool]] = None):
        self.company_dir = Path(company_dir)
        self.marketplace = Path(marketplace)
        self.run = run                                       # subprocess.run; the tests give their own
        self.restart = restart or Data._restart

    # ---------------------------------------------------------------- helpers
    def _company(self) -> Dict[str, Any]:
        return read_company(self.company_dir / "company.yaml")[1]

    @staticmethod
    def tables(data: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        entry = (data.get("packages") or {}).get(PACKAGE)
        return sheets.tables_of(entry.get("config") if isinstance(entry, dict) else {})

    def _kinds(self) -> Dict[str, Dict[str, Any]]:
        return sheets.kinds(str(self.marketplace))

    def _kind(self, kind: str, lang: str) -> Dict[str, Any]:
        spec = self._kinds().get(str(kind or ""))
        if spec is None:
            raise DataError(text("sheet.kind", lang, kind=kind), 404, "sheet.kind")
        return spec

    def _label(self, kind: str, lang: str) -> str:
        return sheets.label(self._kinds().get(kind, {}).get("label"), lang) or kind

    def main_of(self, kind: str) -> Optional[str]:
        """The main table an extra one adds to (products → sales, purchases → stock); None for a main table."""
        spec = self._kinds().get(kind) or {}
        if spec.get("main"):
            return None
        return next((k for k, s in self._kinds().items() if s.get("main") and s.get("capability") == spec.get("capability")), None)

    def _error(self, exc: sheets.SheetError, lang: str, status: int = 400) -> DataError:
        return DataError(sheets.message(exc, lang, str(self.marketplace)), status, exc.code)

    # ---------------------------------------------------------------- Google sheets
    def _google(self):
        return sheets.google(str(self.marketplace))

    def _key(self) -> str:
        """The service account's key as the company saved it (its .env: the pages' own environment does not have it)."""
        return read_env(self.company_dir / ".env").get(GOOGLE_KEY, "")

    @staticmethod
    def is_google(table: Any) -> bool:
        return isinstance(table, dict) and table.get("source") is not None

    def google_state(self, lang: str) -> Dict[str, Any]:
        """Whether the Google key is saved, and whom to share sheets with — never the key."""
        raw = self._key()
        if not raw:
            return {"set": False, "account": None, "problem": None}
        gs = self._google()
        try:
            return {"set": True, "account": gs.email_of(raw), "problem": None}
        except gs.GoogleError as exc:
            return {"set": True, "account": None, "problem": text("sheet.g_bad_key", lang, why=self._why(exc, lang))}

    @staticmethod
    def _why(exc: Any, lang: str) -> str:
        return text("data.google_key." + str(exc.values.get("reason") or "json"), lang, n=8192)

    def _gerror(self, exc: Any, lang: str) -> DataError:
        """A Google sheet that cannot be read, in the page's words: a key missing or not working sends the person to the
        Connections page (code google.no_key / google.bad_key / google.refused_key: the page links it); the rest is
        what to do in Google (share the sheet with the e-mail, enable the API, the address)."""
        code = exc.code
        if code == "no_key":
            return DataError(text("sheet.g_no_key", lang), 409, "google.no_key")
        if code == "bad_key":
            return DataError(text("sheet.g_bad_key", lang, why=self._why(exc, lang)), 409, "google.bad_key")
        if code == "refused_key":
            return DataError(text("sheet.g_refused", lang, why=exc.values.get("why", ""), email=exc.values.get("email", "")), 409,
                             "google.refused_key")
        if code == "bad_source":
            return DataError(text("sheet.g_address", lang), 400, "google.bad_source")
        return DataError(exc.say(lang), 502 if code in GOOGLE_AWAY else 400, "google." + code)

    def _source(self, src: Any, lang: str) -> Dict[str, str]:
        """A Google sheet as the page sent it ({google: address or id, range}), checked: an address of a Google sheet
        (gsheets.source), one line each."""
        src = src if isinstance(src, dict) else {}
        address, cells = str(src.get("google") or "").strip(), str(src.get("range") or "").strip()
        if len(address) > 500 or len(cells) > 200 or re.search(r"[\x00-\x1f\x7f]", address + cells):
            raise DataError(text("sheet.g_address", lang), 400, "google.bad_source")
        gs = self._google()
        try:
            gs.source({"source": {"google": address, "range": cells}})
        except gs.GoogleError as exc:
            raise self._gerror(exc, lang) from None
        return {"google": address, **({"range": cells} if cells else {})}

    def _load(self, kind: str, table: Dict[str, Any], lang: str) -> sheets.Loaded:
        """A table read and typed as the agents will read it: a file in sheets/, or a Google sheet with the saved key."""
        try:
            if self.is_google(table):
                gs = self._google()
                try:
                    return gs.load(table, kind, str(self.marketplace), key=self._key())
                except gs.GoogleError as exc:
                    raise self._gerror(exc, lang) from None
            return sheets.load(self.company_dir, table, kind, str(self.marketplace))
        except sheets.SheetError as exc:
            raise self._error(exc, lang) from None

    def _parse(self, body: bytes, name: str, lang: str) -> List[Table]:
        try:
            return read_tables(body, name)
        except FileError as exc:
            raise DataError(text(exc.code, lang), 400, exc.code) from None

    def _fits(self, kind: str, table: Dict[str, Any], parsed: List[Table], lang: str) -> None:
        """A newer file must still have the columns a table uses."""
        try:
            sheet = sheets.pick(parsed, table.get("sheet"), str(table.get("file") or ""))
        except sheets.SheetError as exc:
            raise self._error(exc, lang) from None
        at = int(table["header_row"]) - 1 if table.get("header_row") else sheets.header_row(sheet.rows)
        names = sheets.headers(sheet.rows, at)
        missing = [c for c in (table.get("columns") or {}).values() if c and c not in names]
        if missing:
            raise DataError(text("sheet.misses", lang, columns=", ".join(f"'{c}'" for c in missing)), 400, "sheet.misses")

    @staticmethod
    def _write(path: Path, body: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.upload")
        tmp.write_bytes(body)
        os.replace(tmp, path)                                   # the agents never read half a file

    def _clean(self, kind: str, table: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """A table as the page sent it, reduced to what company.yaml keeps: the file (or the Google sheet: its address
        and range), the sheet, the header row when it is not the one found by itself, and the columns of known fields."""
        spec = self._kind(kind, lang)
        table = table if isinstance(table, dict) else {}
        out: Dict[str, Any]
        if self.is_google(table):
            out = {"source": self._source(table["source"], lang)}
        else:
            try:
                sheets.path_of(self.company_dir, table.get("file"))
            except sheets.SheetError as exc:
                raise self._error(exc, lang) from None
            out = {"file": str(table["file"])}
        if table.get("sheet"):
            out["sheet"] = str(table["sheet"])[:200]
        if table.get("header_row"):
            try:
                out["header_row"] = max(1, min(int(table["header_row"]), sheets.HEADER_SCAN))
            except (TypeError, ValueError):
                raise DataError("header_row: a row number", 400) from None
        out["columns"] = {f: str(c)[:200] for f, c in (table.get("columns") or {}).items() if c and f in spec["fields"]}
        return out

    # ---------------------------------------------------------------- the page
    def overview(self, lang: str) -> Dict[str, Any]:
        """Each kind of table: what it holds, the columns it needs, the file it comes from (with what was read) and the
        system its questions go to now; and the files in sheets/ with what uses them."""
        data = self._company()
        tables = self.tables(data)
        chosen = data.get("connectors") or {}
        cat = load_catalog(self.marketplace, company_dir=self.company_dir)
        kinds = []
        for kid, spec in self._kinds().items():
            cap = spec.get("capability")
            choice = chosen.get(cap) or {}
            system = cat.connectors.get(str(choice.get("use") or ""))
            entry: Dict[str, Any] = {
                "id": kid, "label": sheets.label(spec.get("label"), lang), "hint": sheets.label(spec.get("hint"), lang),
                "capability": cap, "capability_name": capability(cap, lang), "main": bool(spec.get("main")), "main_kind": self.main_of(kid),
                "fields": [{"id": f, "label": sheets.label(d.get("label"), lang), "type": d.get("type") or "text",
                            "required": bool(d.get("required"))} for f, d in (spec.get("fields") or {}).items()],
                "system": {"id": system.id, "name": system.name, "mode": choice.get("mode") or "mock"} if system else None,
                "table": tables.get(kid),
                "active": bool(tables.get(kid)) and choice.get("use") == CONNECTOR and choice.get("mode") == "real"}
            if tables.get(kid):
                try:
                    entry["summary"] = sheets.summary(self._load(kid, tables[kid], lang))
                except DataError as exc:
                    entry["problem"] = str(exc)
                    entry["code"] = exc.code
            kinds.append(entry)
        files = [dict(f, used_by=[k for k, t in tables.items() if t.get("file") == f["name"]]) for f in sheets.files(self.company_dir)]
        return {"kinds": kinds, "files": files, "max_mb": SHEET_MB, "google": self.google_state(lang)}

    def preview(self, file: str, sheet: Optional[str], header_row: Optional[int], kind: Optional[str], lang: str) -> Dict[str, Any]:
        """A file's sheets, header, first rows and a few values per column; with `kind`, the columns guessed for it."""
        try:
            header = max(1, min(int(header_row), sheets.HEADER_SCAN)) if header_row else None
            seen = sheets.preview(self.company_dir, file, sheet or None, header)
        except sheets.SheetError as exc:
            raise self._error(exc, lang) from None
        except (TypeError, ValueError):
            raise DataError("header_row: a row number", 400) from None
        if kind:
            seen["guess"] = sheets.guess(self._kind(kind, lang), seen["headers"])
        return seen

    def preview_google(self, src: Dict[str, Any], sheet: Optional[str], header_row: Optional[int], kind: Optional[str],
                       lang: str) -> Dict[str, Any]:
        """A Google sheet as a file's preview (its sheets, header, first rows, a few values per column, the columns
        guessed), read with the saved key. Google gives dates as day numbers: the columns guessed as dates show them as
        dates (`sheets.day`), and `dates` has each column's values read as dates when they all are, for a date field
        given another column."""
        spec = self._kind(kind, lang) if kind else {}
        clean = self._source(src, lang)
        gs = self._google()
        try:
            header = max(1, min(int(header_row), sheets.HEADER_SCAN)) if header_row else None
        except (TypeError, ValueError):
            raise DataError("header_row: a row number", 400) from None
        try:
            got = gs.rows(gs.source({"source": clean}), sheet or None, key=self._key())
        except gs.GoogleError as exc:
            raise self._gerror(exc, lang) from None
        except sheets.SheetError as exc:
            raise self._error(exc, lang) from None
        seen = sheets.preview_rows(got.rows, header, first_row=got.first_row)
        fixed = gs.split_range(clean.get("range", ""))[0] is not None          # the range names its sheet
        seen.update({"file": "", "sheets": [got.sheet] if fixed else got.sheets, "sheet": got.sheet,
                     "google": dict(clean, title=got.title, url=got.url, range_read=got.range)})
        guess = sheets.guess(spec, seen["headers"]) if kind else {}
        if kind:
            seen["guess"] = guess
        dated = {guess[f] for f, d in (spec.get("fields") or {}).items() if d.get("type") == "date" and f in guess}

        def as_day(v: Any) -> Any:
            d = sheets.day(v)
            return d.isoformat() if d else v
        for row in seen["rows"]:
            for i, h in enumerate(seen["headers"]):
                if h in dated and i < len(row):
                    row[i] = as_day(row[i])
        dates = {h: [d.isoformat() for d in (sheets.day(v) for v in vals)] for h, vals in seen["samples"].items()
                 if vals and all(sheets.day(v) for v in vals)}
        seen["samples"] = {h: [as_day(v) for v in vals] if h in dated else vals for h, vals in seen["samples"].items()}
        seen["dates"] = dates
        return seen

    def upload(self, name: str, body: bytes, kind: Optional[str], lang: str) -> Dict[str, Any]:
        """A file into sheets/. One of the same name is replaced only if the tables that use it still find their columns."""
        name = (name or "").strip()
        try:
            path = sheets.path_of(self.company_dir, name)
        except sheets.SheetError as exc:
            raise self._error(exc, lang) from None
        if len(body) > SHEET_MB * 2 ** 20:
            raise DataError(text("sheet.too_big", lang, mb=SHEET_MB), 413, "sheet.too_big")
        parsed = self._parse(body, name, lang)
        for k, t in self.tables(self._company()).items():
            if t.get("file") == name:
                self._fits(k, t, parsed, lang)
        self._write(path, body)
        out = self.preview(name, None, None, kind, lang)
        out["message"] = text("sheet.uploaded", lang, file=name)
        return out

    def check(self, kind: str, table: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """What the page would save, read and asked the agents' questions, before it is saved: the rows read and left
        out, and each question's answer checked against its contract (a separate process, as the agents would ask)."""
        spec = self._kind(kind, lang)
        clean = self._clean(kind, table, lang)
        summary = sheets.summary(self._load(kind, clean, lang))
        tables = self.tables(self._company())
        tables[kind] = clean
        cmd = [sys.executable, "-m", "agentco", "--marketplace", str(self.marketplace), "check", CONNECTOR, "--json", "--real",
               "--company", str(self.company_dir), "--capability", str(spec["capability"]), "--config-stdin"]
        env = dict(os.environ, COMPANY_LANGUAGE=lang, AGENTCO_LANG=lang)
        try:
            done = self.run(cmd, input=json.dumps({"tables": tables}), capture_output=True, text=True, timeout=CHECK_SECONDS, env=env)
        except subprocess.TimeoutExpired:
            raise DataError(text("data.check_slow", lang, s=CHECK_SECONDS), 504, "data.check_slow") from None
        lines = [line for line in (done.stdout or "").splitlines() if line.startswith("{")]
        if not lines:
            detail = ((done.stderr or "").strip().splitlines() or [""])[-1][:300]
            raise DataError(text("data.check_failed", lang, detail=detail), 500, "data.check_failed")
        report = json.loads(lines[-1])
        report["name"] = self._label(kind, lang)
        return {"summary": summary, "report": report}

    def save(self, kind: str, table: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """Use the table: its mapping into the package's settings (the package is added if needed); a main table also
        switches its capability to the spreadsheet. Refused when it would give the plan a new error."""
        spec = self._kind(kind, lang)
        clean = self._clean(kind, table, lang)
        loaded = self._load(kind, clean, lang)
        main = self.main_of(kind)

        @locked
        def change(company_dir: Path) -> None:
            header, data = read_company(company_dir / "company.yaml")
            if main and not self.tables(data).get(main):
                raise DataError(text("sheet.main_first", lang, main=self._label(main, lang), kind=self._label(kind, lang)), 409,
                                "sheet.main_first")
            cat = load_catalog(self.marketplace, company_dir=company_dir)
            before = set(resolve(cat, CompanyConfig(**data)).errors)
            packages = data.setdefault("packages", {})
            if PACKAGE not in packages:
                add(cat, data, PACKAGE)
            entry = packages.get(PACKAGE) if isinstance(packages.get(PACKAGE), dict) else {}
            entry.setdefault("config", {}).setdefault("tables", {})[kind] = clean
            packages[PACKAGE] = entry
            if spec.get("main"):
                data.setdefault("connectors", {})[spec["capability"]] = {"use": CONNECTOR, "mode": "real"}
            new = [e for e in resolve(cat, CompanyConfig(**data)).errors if e not in before]
            if new:
                raise DataError(text("sheet.plan", lang, error=new[0]), 409, "sheet.plan")
            write_company(company_dir / "company.yaml", header, data)
        change(self.company_dir)
        restarted = self.restart(self.company_dir)
        said = "sheet.saved" if spec.get("main") else "sheet.added"
        out = {"message": text(said, lang, kind=self._label(kind, lang), file=loaded.file), "restarted": bool(restarted)}
        if self.is_google(clean):
            out["google"] = self._google().source(clean).sheet_id       # for the audit row: which sheet, never more
        return out

    def replace(self, kind: str, name: str, body: bytes, lang: str) -> Dict[str, Any]:
        """A newer copy of the file a table uses, saved over it: the agents read it from their next question. Refused
        when it misses a column the table (or another table using the same file) needs."""
        self._kind(kind, lang)
        tables = self.tables(self._company())
        table = tables.get(kind)
        if not table:
            raise DataError(text("sheet.not_set", lang, kind=self._label(kind, lang)), 404, "sheet.not_set")
        if self.is_google(table):
            raise DataError(text("sheet.g_newer", lang, kind=self._label(kind, lang)), 409, "sheet.g_newer")
        try:
            path = sheets.path_of(self.company_dir, table.get("file"))
        except sheets.SheetError as exc:
            raise self._error(exc, lang) from None
        if Path(name or path.name).suffix.lower() != path.suffix.lower():
            raise DataError(text("sheet.same_type", lang, file=path.name, suffix=path.suffix), 400, "sheet.same_type")
        if len(body) > SHEET_MB * 2 ** 20:
            raise DataError(text("sheet.too_big", lang, mb=SHEET_MB), 413, "sheet.too_big")
        parsed = self._parse(body, path.name, lang)
        for k, t in tables.items():
            if t.get("file") == path.name:
                self._fits(k, t, parsed, lang)
        self._write(path, body)
        return {"message": text("sheet.replaced", lang, file=path.name)}

    def remove(self, kind: str, lang: str) -> Dict[str, Any]:
        """Stop using a table. A main table's questions go back to demo data (another system can be chosen on the
        Connections page); its file stays in sheets/."""
        spec = self._kind(kind, lang)

        @locked
        def change(company_dir: Path) -> None:
            header, data = read_company(company_dir / "company.yaml")
            entry = (data.get("packages") or {}).get(PACKAGE)
            if isinstance(entry, dict):
                (entry.get("config") or {}).get("tables", {}).pop(kind, None)
            choice = (data.get("connectors") or {}).get(spec["capability"])
            if spec.get("main") and isinstance(choice, dict) and choice.get("use") == CONNECTOR:
                choice["mode"] = "mock"
            write_company(company_dir / "company.yaml", header, data)
        change(self.company_dir)
        restarted = self.restart(self.company_dir)
        said = "sheet.removed" if spec.get("main") else "sheet.removed_extra"
        return {"message": text(said, lang, kind=self._label(kind, lang)), "restarted": bool(restarted)}

    def delete_file(self, name: str, lang: str) -> Dict[str, Any]:
        try:
            path = sheets.path_of(self.company_dir, name)
        except sheets.SheetError as exc:
            raise self._error(exc, lang) from None
        users = [k for k, t in self.tables(self._company()).items() if t.get("file") == path.name]
        if users:
            raise DataError(text("sheet.in_use", lang, file=path.name, kind=self._label(users[0], lang)), 409, "sheet.in_use")
        if not path.is_file():
            raise DataError(text("sheet.no_file", lang, file=path.name), 404, "sheet.no_file")
        path.unlink()
        return {"message": text("sheet.deleted", lang, file=path.name)}
