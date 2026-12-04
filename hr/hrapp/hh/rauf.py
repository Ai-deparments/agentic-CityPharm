"""hh.uz through the company's other recruiter system (rauf-hr-platform) — ONLY reading, on the same server.

Why (first company, 24.11.2026): the company already signed its hh employer manager into rauf (one row in rauf's SQLite
table `HhAuth`) and rauf keeps a cache of hh's resume search (`HhResume`, ~200k rows, Tashkent). hh's refresh token works
once: if this HR renewed rauf's token, rauf's next renewal would fail and rauf deletes its sign-in. So here:

- `RaufTokenStore` gives the client rauf's CURRENT access token and nothing else. No refresh token ever leaves rauf's
  base, nothing is written there, `save`/`clear` refuse. When rauf's token has expired, reads stop with a clear
  "not_connected" until rauf renews it (rauf does that itself the next time its hh panel or its scripts call hh).
- `RaufArchive` searches rauf's `HhResume` cache read-only, column by column: title, city, age, experience, salary,
  hh's date and link, rauf's two flags. The name, phone, e-mail and the raw JSON are never selected — they do not
  leave rauf's file, not even into this process. rauf's own yes/no marks (columns it added, e.g. `quyosh`) are read
  only when named in HH_RAUF_FLAGS (comma list; each must be an existing INTEGER column of HhResume).

The base is opened as `file:…?mode=ro` (SQLite cannot write through it) with a busy timeout: rauf writes rarely and
in short transactions. The HR's system user reads the file through rauf's group (an installer step, by the owner's
"yes"); nothing is copied.

Settings (the company's .env): HH_TOKEN_SOURCE=rauf, HH_RAUF_DB=/opt/rauf-hr-platform/dev.db, HH_RAUF_FLAGS=…
"""

from __future__ import annotations

import contextlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from .client import HhError

DEFAULT_DB = "/opt/rauf-hr-platform/dev.db"
BUSY_MS = 5000
MAX_ROWS = 50
# Only these columns of HhResume are ever selected (the PDn ones — fullName, phone, email, raw, searchIndex — are not).
SAFE_COLUMNS = ("hhId", "title", "area", "age", "experience", "salary", "url", "hhUpdatedAt")
NEVER = {"fullname", "phone", "email", "raw", "searchindex", "candidateid", "query"}
EXPERIENCE = {"noExperience": (0, 11), "between1And3": (12, 35), "between3And6": (36, 71), "moreThan6": (72, None)}


def _connect(db: str) -> sqlite3.Connection:
    path = Path(db)
    if not path.is_file():
        raise HhError("not_configured", f"rauf's base is not here: {db} (HH_RAUF_DB)")
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=BUSY_MS / 1000)
    except sqlite3.Error as exc:
        raise HhError("not_configured", f"rauf's base does not open read-only ({type(exc).__name__}): is this user "
                                        "in the file's group?") from None
    con.row_factory = sqlite3.Row
    con.execute(f"PRAGMA busy_timeout={BUSY_MS}")
    con.execute("PRAGMA query_only=1")
    return con


@contextlib.contextmanager
def _read(db: str) -> Iterator[sqlite3.Connection]:
    con = _connect(db)
    try:
        yield con
    except sqlite3.Error as exc:
        raise HhError("network", f"rauf's base did not answer ({type(exc).__name__}); try again") from None
    finally:
        con.close()


def parse_when(value: Any) -> Optional[float]:
    """Prisma keeps DateTime in SQLite as ISO text ('…T…+00:00' or 'YYYY-MM-DD HH:MM:SS.mmm', UTC) or as epoch ms."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value) / (1000.0 if value > 1e11 else 1.0)
    text = str(value).strip().replace("Z", "+00:00").replace(" ", "T", 1)
    try:
        t = datetime.fromisoformat(text)
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.timestamp()


class RaufTokenStore:
    """TokenStore's shape (load/save/clear/lock) over rauf's HhAuth, read-only. `read_only` tells the client never to
    renew, revoke or forget."""

    read_only = True

    def __init__(self, db: str):
        self.db = db or DEFAULT_DB

    def load(self) -> Dict[str, Any]:
        with _read(self.db) as con:
            row = con.execute("SELECT accessToken, expiresAt, employerId, employerName, updatedAt FROM HhAuth "
                              "ORDER BY id DESC LIMIT 1").fetchone()
        if not row or not row["accessToken"]:
            return {}
        return {"access_token": row["accessToken"], "expires_at": parse_when(row["expiresAt"]),
                "employer": {"id": row["employerId"] or "", "name": row["employerName"] or ""},
                "is_employer": bool(row["employerId"]), "source": "rauf",
                "renewed_at": parse_when(row["updatedAt"])}

    def expired_message(self) -> str:
        return ("hh: the sign-in is rauf's (rekruter) and its token has expired. This HR never renews it (a refresh "
                "token works once, and rauf would lose its sign-in). Open rauf's hh panel (/hr/hh) once — rauf "
                "renews it — then try again.")

    def save(self, data: Dict[str, Any]) -> None:
        raise HhError("refused", "hh: the sign-in belongs to rauf; this HR does not write it (HH_TOKEN_SOURCE=rauf)")

    def clear(self) -> bool:
        raise HhError("refused", "hh: the sign-in belongs to rauf; forget it in rauf's panel, not here")

    def lock(self):
        return contextlib.nullcontext()


class RaufArchive:
    """rauf's cache of hh's resume search (HhResume), read-only and without personal data."""

    def __init__(self, db: str = DEFAULT_DB, flags: str = ""):
        self.db = db or DEFAULT_DB
        self.wanted = [f.strip() for f in (flags or "").split(",") if f.strip()]
        self._flags: Optional[List[str]] = None

    def flags(self, con: sqlite3.Connection) -> List[str]:
        """HH_RAUF_FLAGS that really are INTEGER columns of HhResume (never a PDn column)."""
        if self._flags is None:
            cols = {r["name"]: (r["type"] or "").upper() for r in con.execute("PRAGMA table_info(HhResume)")}
            self._flags = [f for f in self.wanted if f.isidentifier() and f.lower() not in NEVER
                           and cols.get(f) == "INTEGER" and f not in SAFE_COLUMNS]
        return self._flags

    def search(self, text: str = "", *, age_from: Optional[int] = None, age_to: Optional[int] = None,
               experience: str = "", salary_has: bool = False, updated_since: str = "", flag: str = "",
               limit: int = 20, offset: int = 0) -> Dict[str, Any]:
        where: List[str] = []
        args: List[Any] = []
        for word in [w for w in (text or "").lower().split() if w][:6]:
            # title is the only free text searched: rauf's searchIndex holds the same words plus more of the resume
            where.append("lower(title) LIKE ?")
            args.append(f"%{word[:40]}%")
        if age_from is not None:
            where.append("age >= ?"); args.append(int(age_from))
        if age_to is not None:
            where.append("age <= ?"); args.append(int(age_to))
        if experience:
            if experience not in EXPERIENCE:
                raise HhError("refused", "experience: " + " | ".join(EXPERIENCE))
            lo, hi = EXPERIENCE[experience]
            where.append("experience >= ?"); args.append(lo)
            if hi is not None:
                where.append("experience <= ?"); args.append(hi)
        if salary_has:
            where.append("salary <> ''")
        if updated_since:
            where.append("hhUpdatedAt >= ?"); args.append(str(updated_since)[:10])
        limit = max(1, min(int(limit or 20), MAX_ROWS))
        with _read(self.db) as con:
            flags = self.flags(con)
            if flag:
                if flag not in flags:
                    raise HhError("refused", "flag: " + (" | ".join(flags) or "none set (HH_RAUF_FLAGS)"))
                where.append(f'"{flag}" = 1')
            cond = (" WHERE " + " AND ".join(where)) if where else ""
            found = con.execute(f"SELECT count(*) FROM HhResume{cond}", args).fetchone()[0]
            cols = ", ".join(list(SAFE_COLUMNS) + [f'"{f}"' for f in flags])
            rows = con.execute(f"SELECT {cols} FROM HhResume{cond} "
                               "ORDER BY hhUpdatedAt DESC LIMIT ? OFFSET ?", args + [limit, max(0, int(offset or 0))])
            items = [self._card(r, flags) for r in rows]
        return {"found": found, "items": items, "source": "rauf HhResume (hh search cache, read-only)"}

    @staticmethod
    def _card(r: sqlite3.Row, flags: List[str]) -> Dict[str, Any]:
        months = r["experience"]
        return {"hh_id": r["hhId"], "title": r["title"], "city": r["area"], "age": r["age"],
                "experience_years": round(months / 12, 1) if isinstance(months, int) else None,
                "salary": r["salary"] or None, "hh_updated": (r["hhUpdatedAt"] or "")[:10] or None,
                "url": r["url"] or None, "flags": [f for f in flags if r[f]]}

    def stats(self) -> Dict[str, Any]:
        """Numbers only: how many, how fresh, how complete."""
        with _read(self.db) as con:
            one = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
            total = one("SELECT count(*) FROM HhResume")
            marks = {f: one(f'SELECT count(*) FROM HhResume WHERE "{f}" = 1') for f in self.flags(con)}
            return {
                "total": total,
                "saved_from": one("SELECT min(substr(savedAt,1,10)) FROM HhResume"),
                "saved_to": one("SELECT max(substr(savedAt,1,10)) FROM HhResume"),
                "updated_2026": one("SELECT count(*) FROM HhResume WHERE hhUpdatedAt >= '2026'"),
                "with_age": one("SELECT count(*) FROM HhResume WHERE age IS NOT NULL"),
                "with_experience": one("SELECT count(*) FROM HhResume WHERE experience IS NOT NULL"),
                "with_salary": one("SELECT count(*) FROM HhResume WHERE salary <> ''"),
                "with_contacts": one("SELECT count(*) FROM HhResume WHERE phone <> '' OR email <> ''"),
                "flags": marks,
            }
