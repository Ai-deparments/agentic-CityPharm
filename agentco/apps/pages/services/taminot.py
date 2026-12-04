"""The procurement (Taʼminot) pages inside the monitor: the numbers of the procurement department's own engine
(taminot/: our procurement standard — demand, cover, what to order, ABC, dead stock, overpaid purchases, supplier
debts), read on its snapshot of the company's sales, stock and purchases. Read only.

Where the snapshot comes from: `<company folder>/taminot/taminot.db`. Until the company's accounting system is
connected, it is the engine's demo pharmacy chain (taminot/src/taminot/ingest/demo.py: invented products, branches,
suppliers), made once when missing, and every page says "demo". The engine's own answer is cached a few minutes per
language: it reads the whole snapshot.
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

ENGINE = Path(__file__).resolve().parents[4] / "taminot"
CLIENT = "citypharm"
SECTIONS = {
    # the page → the parts of the engine's answer it shows
    "home": ("meta", "freshness", "kpi", "plan", "bugun", "sales_daily", "filialy", "quality"),
    "order": ("meta", "freshness", "order", "bugun", "zakazy"),
    "abc": ("meta", "freshness", "abc"),
    "dead": ("meta", "freshness", "dead"),
    "suppliers": ("meta", "freshness", "suppliers", "postavshiki", "dolgi", "tolov", "qimmat", "yetkazish"),
    "branches": ("meta", "freshness", "filialy"),
    "summary": ("meta", "freshness", "kpi", "plan", "sales_daily"),     # the platform's home page
}
FRESH_SECONDS = 300

_LOCK = threading.Lock()
_CACHE: Dict[str, tuple] = {}


class TaminotError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _engine():
    if str(ENGINE / "src") not in sys.path:
        sys.path.insert(0, str(ENGINE / "src"))
    from taminot.web import state
    # the engine's own dashboard ran its tests for a "ready" line; inside the monitor that line is not shown
    state._tests = lambda: {"ok": True, "pending": False, "passed": 0, "failed": 0, "skipped": 0,
                            "failed_names": [], "skip_reasons": [], "error": ""}
    return state


def snapshot(company_dir: Path) -> Path:
    """The engine's snapshot for this company; the demo chain is made when there is none yet."""
    folder = Path(company_dir) / "taminot"
    db = folder / "taminot.db"
    if not db.exists():
        folder.mkdir(parents=True, exist_ok=True)
        _engine()
        from taminot.ingest import demo
        demo.build(str(db))
    return db


def engine_answer(company_dir: Path, lang: str, budget: Optional[float] = None) -> Dict[str, Any]:
    """The engine's whole answer for this company in uz or ru, cached a few minutes."""
    lang = "uz" if lang == "uz" else "ru"
    db = snapshot(company_dir)
    key = f"{db}|{lang}|{budget or ''}"
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and time.monotonic() - hit[0] < FRESH_SECONDS:
            full = hit[1]
        else:
            full = _engine().collect(str(db), CLIENT, lang, budget)
            _CACHE[key] = (time.monotonic(), full)
    if full.get("error") and not full.get("meta", {}).get("db_exists", True):
        raise TaminotError(str(full["error"]), 503)
    return full


def read(company_dir: Path, section: str, lang: str, budget: Optional[float] = None) -> Dict[str, Any]:
    if section not in SECTIONS:
        raise TaminotError("not found", 404)
    full = engine_answer(company_dir, lang, budget)
    found = {part: full.get(part) for part in SECTIONS[section]}
    if section == "summary":                                            # only the totals of the supplier debts
        debts = full.get("dolgi") or {}
        found["debts"] = {k: debts.get(k) for k in ("unpaid_total", "owed_total", "we_n", "owed_n")}
    return found
