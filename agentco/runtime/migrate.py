"""Versioned schema migrations for a company's database.

Each file in runtime/migrations/ (NNNN_name.sql) runs once per database, in order, in its own transaction, and is
recorded in `schema_migrations` with a checksum of its text. So:
- a database is always at a known version, whichever version of the platform made it (0001 adopts databases made
  before versioned migrations as they are);
- two runtimes starting at the same moment never apply one twice (a transaction-level advisory lock, which also works
  through a transaction-mode connection pooler such as PgBouncer);
- a migration never queues a running company's queries behind it for long: it waits at most LOCK_TIMEOUT for its
  locks (a backup holds its tables for its whole run), gives up and tries again, ATTEMPTS times;
- editing a migration that already ran is reported (its checksum changed) instead of being silently ignored: change
  the schema with a new file, never by editing an applied one.

A file whose first line is `-- migrate: no-transaction` runs outside a transaction (needed for CREATE INDEX
CONCURRENTLY on a big table); it then needs a direct connection, not a transaction-mode pooler.
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

FOLDER = Path(__file__).with_name("migrations")
LOCK_KEY = 0x6167656E74636F       # "agentco": the advisory lock every migration run takes
LOCK_TIMEOUT = "10s"
ATTEMPTS = 6
TABLE = ("CREATE TABLE IF NOT EXISTS schema_migrations (version integer PRIMARY KEY, name text NOT NULL, "
         "checksum text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now())")


class MigrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()[:16]

    @property
    def transactional(self) -> bool:
        return not self.sql.lstrip().lower().startswith("-- migrate: no-transaction")


def available(folder: Path = FOLDER) -> List[Migration]:
    out = []
    for path in sorted(folder.glob("*.sql")):
        m = re.fullmatch(r"(\d{4})_([a-z0-9_]+)\.sql", path.name)
        if not m:
            raise MigrationError(f"badly named migration {path.name}: use NNNN_name.sql")
        out.append(Migration(int(m.group(1)), m.group(2), path.read_text(encoding="utf-8")))
    versions = [m.version for m in out]
    if len(set(versions)) != len(versions):
        raise MigrationError("two migrations share a version number")
    return out


def applied(conn) -> Dict[int, str]:
    """{version: checksum} of what this database has (empty for a new one)."""
    if conn.execute("SELECT to_regclass('schema_migrations') IS NOT NULL AS ok").fetchone()["ok"] is not True:
        return {}
    return {r["version"]: r["checksum"] for r in conn.execute("SELECT version, checksum FROM schema_migrations")}


def migrate(conn, folder: Path = FOLDER) -> List[str]:
    """Bring the database up to date. `conn`: an autocommit psycopg connection with dict rows. Returns warnings
    (edited migrations); raises MigrationError when a migration fails or cannot get its locks."""
    from psycopg import errors
    todo = available(folder)
    have = applied(conn)
    warnings = [f"migration {m.version:04d}_{m.name} was edited after it ran (checksum {have[m.version]} → {m.checksum})"
                for m in todo if m.version in have and have[m.version] != m.checksum]
    for m in [m for m in todo if m.version not in have]:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                _apply(conn, m)
                break
            except (errors.LockNotAvailable, errors.DeadlockDetected) as exc:
                if attempt == ATTEMPTS:
                    raise MigrationError(f"migration {m.version:04d}_{m.name} could not get its locks "
                                         f"({ATTEMPTS} × {LOCK_TIMEOUT}): {exc}") from None
                time.sleep(min(30, 2 ** attempt))
            except errors.Error as exc:
                raise MigrationError(f"migration {m.version:04d}_{m.name} failed: {str(exc).strip()}") from None
    return warnings


def _apply(conn, m: Migration) -> None:
    if not m.transactional:
        conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))
        try:
            conn.execute(TABLE)
            if m.version in applied(conn):
                return
            conn.execute(f"SET lock_timeout = '{LOCK_TIMEOUT}'")
            for statement in _statements(m.sql):
                conn.execute(statement)
            conn.execute("INSERT INTO schema_migrations (version, name, checksum) VALUES (%s, %s, %s)",
                         (m.version, m.name, m.checksum))
        finally:
            conn.execute("RESET lock_timeout")
            conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))
        return
    with conn.transaction():
        conn.execute(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'")
        conn.execute("SET LOCAL statement_timeout = 0")
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_KEY,))
        conn.execute(TABLE)
        if m.version in applied(conn):                 # another runtime applied it while this one waited
            return
        conn.execute(m.sql)
        conn.execute("INSERT INTO schema_migrations (version, name, checksum) VALUES (%s, %s, %s)",
                     (m.version, m.name, m.checksum))


def _statements(sql: str) -> List[str]:
    """Split a no-transaction migration into statements (they hold no semicolons inside quotes or bodies)."""
    body = "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))
    return [s.strip() for s in body.split(";") if s.strip()]
