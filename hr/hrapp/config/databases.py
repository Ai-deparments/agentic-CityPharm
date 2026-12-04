"""Django in every process that opens a company's database — the runtime, the commands, the web pages — and which
connection each Store uses (docs/decisions/015-django.md, phase 2).

One company per server, so one database: the settings' `default` (the company's DATABASE_URL). A Store opened on
another database or schema — a database being created or restored, a scratch schema in the tests — gets an alias of
its own, which goes (with its pool) when the last Store on it closes.

Each alias has a pool (psycopg_pool, through Django). A thread borrows a connection for one call of the runtime and
gives it back at its end (`give_back`), as the runtime always did: the Telegram workers, the HTTP API and the
scheduler share a few connections instead of each holding one for as long as it lives.

The schema is brought up to date by Django's `migrate`: its first step (core.0001) applies the runtime's SQL
migrations, the apps' migrations follow. Two processes starting at once never migrate together (a session advisory
lock), nor two threads of one process (a lock here).
"""

from __future__ import annotations

import hashlib
import os
import threading
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, quote, urlencode, urlsplit, urlunsplit

MIGRATE_LOCK = 0x6167656E74646A61      # "agentdja": not the runtime's SQL migrations' own lock (runtime/migrate.py)

_lock = threading.Lock()                # the alias registry
_migrating = threading.Lock()           # one migrate at a time in this process
_aliases: Dict[Tuple[str, Optional[str]], List[Any]] = {}      # (dsn, schema) → [alias, number of Stores using it]


def setup() -> None:
    """Configure Django for this process once (hrapp.config.settings, unless DJANGO_SETTINGS_MODULE names others)."""
    from django.apps import apps
    if apps.ready:
        return
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hrapp.config.settings")
    import django
    django.setup()


def use_company(company_dir: Any) -> None:
    """A process that serves one company without the runtime's environment — the always-on web pages (`hrapp ui
    --serve --company <folder>`: its unit sets neither COMPANY_DIR nor DATABASE_URL) — takes them from the folder, as
    the runtime's unit gives them (service.runtime_env): COMPANY_DIR is the folder (HR keeps its files under it) and,
    while the settings name no database, `default` becomes the company's (its .env's DATABASE_URL). Without it the
    pages read (SiteRouter sends queries to the site's alias) but every `transaction.atomic()` without `using` (HR's
    services) reached a `default` with no NAME: 500 `settings.DATABASES is improperly configured` (a live install, 21.11).

    Only while `default` names no database: a process whose settings name one (the runtime, a command run with the
    company's .env or COMPANY_DIR, the tests) is left as it is. `default`'s dict is updated in place: Django's
    connection objects already made in other threads hold that same dict, so they reach the company's database too."""
    from pathlib import Path

    from hrapp.envfile import read_env
    setup()
    from django.conf import settings
    from django.db import connections

    from .settings import database
    current = connections.settings["default"]
    if current.get("NAME") or (current.get("OPTIONS") or {}).get("service"):
        return
    folder = Path(company_dir).resolve()
    url = os.environ.get("DATABASE_URL") or read_env(folder / ".env").get("DATABASE_URL")
    if not url:
        return                                           # no database yet (a fresh server's setup page)
    conf = connections.configure_settings({"default": database(url)})["default"]
    with _lock:
        current.update(conf)
        os.environ.setdefault("COMPANY_DIR", str(folder))
        if getattr(settings, "COMPANY_DIR", None) is None:
            settings.COMPANY_DIR = folder


def with_schema(dsn: str, schema: Optional[str]) -> str:
    """The URL with `search_path` set to `schema` (as scratch_url writes it), or the URL as it is."""
    if not schema:
        return dsn
    parts = urlsplit(dsn)
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    query["options"] = f"-c search_path={schema}"
    return urlunsplit(parts._replace(query=urlencode(query, quote_via=quote)))


def _where(conf: Dict[str, Any]) -> Tuple[Any, ...]:
    return (conf.get("NAME"), conf.get("USER") or "", conf.get("HOST") or "", str(conf.get("PORT") or ""),
            (conf.get("OPTIONS") or {}).get("options") or "")


def alias_for(dsn: str, schema: Optional[str] = None, pool_max: Optional[int] = None, read_only: bool = False) -> str:
    """The connection alias for this database: `default` when it is the one in the settings, else one of its own
    (registered now, or shared with the other Stores already open on it). `pool_max`: its pool's size. `read_only`: an
    alias of its own whose connections PostgreSQL keeps from writing (default_transaction_read_only)."""
    setup()
    from django.db import connections

    from .settings import database
    conf = database(with_schema(dsn, schema), pool_max=pool_max)
    if read_only:
        conf["OPTIONS"]["options"] = (conf["OPTIONS"].get("options", "") + " -c default_transaction_read_only=on").strip()
    elif _where(conf) == _where(connections.settings["default"]):
        return "default"
    key = (dsn, schema, read_only)
    with _lock:
        entry = _aliases.get(key)
        if entry is not None:
            entry[1] += 1
            return entry[0]
        alias = "db_" + hashlib.sha256(f"{dsn}|{schema}|{'ro' if read_only else 'rw'}".encode("utf-8")).hexdigest()[:16]
        connections.settings[alias] = connections.configure_settings(
            {"default": dict(connections.settings["default"]), alias: conf})[alias]
        _aliases[key] = [alias, 1]
        return alias


def release(alias: str) -> None:
    """A Store on this alias closed: the alias goes with the last one (the settings' own database stays)."""
    if alias == "default":
        return
    from django.db import connections
    with _lock:
        for key, entry in list(_aliases.items()):
            if entry[0] != alias:
                continue
            entry[1] -= 1
            if entry[1] <= 0:
                del _aliases[key]
                connection = connections[alias]
                connection.close()
                connection.close_pool()
                if hasattr(connections._connections, alias):
                    delattr(connections._connections, alias)
                connections.settings.pop(alias, None)
            return


def give_back(alias: str) -> None:
    """This thread's connection to `alias` goes back to the pool — unless a transaction is still open on it."""
    from django.db import connections
    from django.db.utils import ConnectionDoesNotExist
    try:
        connection = connections[alias]
    except ConnectionDoesNotExist:                       # the Store closed meanwhile
        return
    if not connection.in_atomic_block:
        connection.close()


def migrate(alias: str) -> List[str]:
    """Bring the database up to date with Django's migrations. Returns warnings: runtime SQL migrations edited after
    they ran (their checksum changed). Raises whatever Django raises when a migration fails."""
    from django.core.management import call_command
    from django.db import connections
    with _migrating:
        connection = connections[alias]
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_lock(%s)", [MIGRATE_LOCK])
                try:
                    call_command("migrate", database=alias, verbosity=0, interactive=False, skip_checks=True)
                    cursor.execute("SELECT version, checksum FROM schema_migrations")
                    applied = dict(cursor.fetchall())
                finally:
                    cursor.execute("SELECT pg_advisory_unlock(%s)", [MIGRATE_LOCK])
        finally:
            connection.close()
    from hrapp.runtime.migrate import available
    return [f"migration {m.version:04d}_{m.name} was edited after it ran (checksum {applied[m.version]} → {m.checksum})"
            for m in available() if m.version in applied and applied[m.version] != m.checksum]


class SiteRouter:
    """Django's own queries (sessions, signing in, the back office) go to the database of the company the web pages
    show (hrapp/apps/core/site.py) — the settings' `default` on a company's server, a test's scratch schema in the
    tests. Queries that name their database (a Store's managers) are not asked."""

    def _site(self) -> Optional[str]:
        from hrapp.apps.core.site import current
        site = current()
        return site.database() if site is not None else None

    def db_for_read(self, model: Any, **hints: Any) -> Optional[str]:
        return self._site()

    def db_for_write(self, model: Any, **hints: Any) -> Optional[str]:
        return self._site()

    def allow_relation(self, obj1: Any, obj2: Any, **hints: Any) -> Optional[bool]:
        return True

    def allow_migrate(self, db: str, app_label: str, **hints: Any) -> Optional[bool]:
        return None

