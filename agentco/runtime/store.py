"""Runtime storage: the runtime's handle on one company's database (docs/decisions/015-django.md, phase 2).

The queries live with the models, in each app's managers.py (agentco/apps/): the audit log, approvals, usage and cost,
memory notes, follow-ups, schedule slots and invites (operations), runs (conversations). A Store says which database
(Django's connection `alias`: agentco/config/databases.py), brings its schema up to date when it opens (Django's
`migrate`, whose first step applies the runtime's SQL migrations), and keeps the runtime's own state (today's
spending). Conversations, the inbox and the bots' contacts are in conversations.py.

One PostgreSQL database per company, at the DATABASE_URL in that company's .env — the database server keeps the data
in its own storage, never in a project folder. Packages keep their own tables in the same database (`app.migrate`,
`store.execute` / `store.query` / `store.transaction`, with psycopg's own errors, as packages have always had them).

Connections come from Django's pool for that database (DATABASE_POOL_MAX, default 10): each call borrows one and gives
it back at its end (`using`), so the Telegram workers, the HTTP API and the scheduler never wait in one line, and a
connection the server dropped is replaced before it is used.

`Store()` without a URL is a throwaway store in its own schema of AGENTCO_SCRATCH_DATABASE_URL: for the tests only
(tests/conftest.py sets it); the running company always passes its DATABASE_URL.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
import weakref
from contextlib import contextmanager
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence
from urllib.parse import quote

from .clock import company_today

# Every table of the platform's own schema (backups count them; a new table goes here and into a migration).
TABLES = ("audit", "approvals", "usage", "memory", "followups", "schedule_runs", "invites", "participants",
          "participant_identities", "chats", "conversations", "runs", "messages", "inbox", "schema_migrations", "employees")
RUN_STATUSES = ("done", "refused", "stopped", "failed", "interrupted")


class StoreError(RuntimeError):
    """The company database can't be used: code db.missing (no DATABASE_URL), db.connect (cannot connect),
    db.migrate (the schema could not be brought up to date) or db.busy (no free connection in time)."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


def _options(schema: Optional[str]) -> Dict[str, Any]:
    kwargs: Dict[str, Any] = {"options": f"-c search_path={schema}"} if schema else {}
    if os.environ.get("DATABASE_PREPARE", "").lower() in ("0", "off", "no", "false"):
        kwargs["prepare_threshold"] = None       # behind PgBouncer < 1.21 in transaction mode (docs/database.md)
    return kwargs


def _connect(dsn: str, schema: Optional[str] = None):
    """One plain connection (autocommit, dict rows): admin helpers and tests."""
    import psycopg
    from psycopg.rows import dict_row
    try:
        return psycopg.connect(dsn, autocommit=True, row_factory=dict_row, connect_timeout=10, **_options(schema))
    except psycopg.OperationalError as exc:
        raise StoreError(str(exc).strip().splitlines()[0] if str(exc).strip() else "cannot connect", "db.connect") from None


def safe_url(dsn: str) -> str:
    """The URL without its password, for status lines and logs."""
    from urllib.parse import urlsplit, urlunsplit
    parts = urlsplit(dsn)
    if parts.password:
        host = parts.hostname or ""
        netloc = f"{parts.username}:***@{host}" + (f":{parts.port}" if parts.port else "")
        parts = parts._replace(netloc=netloc)
    return urlunsplit(parts._replace(query=""))


class Result:
    """What execute() returns: the rows already fetched (the connection went back to the pool), and the row count."""

    def __init__(self, rows: List[Dict[str, Any]], rowcount: int):
        self.rows, self.rowcount = rows, rowcount

    def fetchone(self) -> Optional[Dict[str, Any]]:
        return self.rows[0] if self.rows else None

    def fetchall(self) -> List[Dict[str, Any]]:
        return self.rows

    def __iter__(self) -> Iterator[Dict[str, Any]]:            # like a psycopg cursor: `for row in conn.execute(…)`
        return iter(self.rows)


class Connection:
    """The store's database for packages and admin code: execute() as psycopg's, rows as dicts, and psycopg's own
    errors (what such code catches), on the Django connection of this thread."""

    def __init__(self, alias: str):
        self.alias = alias

    def execute(self, sql: str, args: Optional[Sequence[Any]] = None) -> Result:
        from django.db import DatabaseError, connections

        from agentco.apps.core.db import rows
        try:
            with connections[self.alias].cursor() as cursor:
                cursor.execute(sql, list(args) if args else None)
                return Result(rows(cursor), cursor.rowcount)
        except DatabaseError as exc:
            _raise_psycopg(exc)
            raise

    def executemany(self, sql: str, rows: Sequence[Sequence[Any]]) -> None:
        with self.cursor() as cursor:
            cursor.executemany(sql, rows)

    @contextmanager
    def cursor(self) -> Iterator["Cursor"]:
        """psycopg's `with conn.cursor() as cur:` (execute, executemany, fetchone, fetchall)."""
        from django.db import DatabaseError, connections
        try:
            with connections[self.alias].cursor() as cursor:
                yield Cursor(cursor)
        except DatabaseError as exc:
            _raise_psycopg(exc)
            raise


class Cursor:
    """A cursor for packages and admin code: rows as dicts, psycopg's own errors."""

    def __init__(self, cursor: Any):
        self._cursor = cursor

    def execute(self, sql: str, args: Optional[Sequence[Any]] = None) -> "Cursor":
        self._cursor.execute(sql, list(args) if args else None)
        return self

    def executemany(self, sql: str, rows: Sequence[Sequence[Any]]) -> None:
        self._cursor.executemany(sql, [list(r) for r in rows])

    def fetchall(self) -> List[Dict[str, Any]]:
        from agentco.apps.core.db import rows
        return rows(self._cursor)

    def fetchone(self) -> Optional[Dict[str, Any]]:
        found = self.fetchall()
        return found[0] if found else None

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    def __getattr__(self, name: str) -> Any:              # the rest is psycopg's own (copy for bulk loads, …)
        return getattr(self._cursor, name)


def _raise_psycopg(exc: BaseException) -> None:
    import psycopg
    if isinstance(exc.__cause__, psycopg.Error):
        raise exc.__cause__ from None


class Store:
    _scratch: "weakref.WeakSet[Store]" = weakref.WeakSet()

    def __init__(self, dsn: Optional[str] = None, schema: Optional[str] = None, pool_max: Optional[int] = None,
                 migrate: bool = True, read_only: bool = False):
        """`migrate=False`: use the database as it is (read-only commands such as status must never change a schema
        that a running, possibly older, runtime is using). `read_only`: PostgreSQL refuses every write made through
        this store (the monitor's: it only reads); no migration either."""
        self.schema = schema
        if dsn is None:                                   # the tests' throwaway store
            dsn = os.environ.get("AGENTCO_SCRATCH_DATABASE_URL")
            if not dsn:
                raise StoreError("no database: the company's .env needs DATABASE_URL", "db.missing")
            self.schema = schema or new_schema(dsn)
            Store._scratch.add(self)
        self.dsn = dsn
        self._spent_lock = threading.Lock()
        self._spent: Optional[tuple] = None              # (day, read at, total): spent_today's running total
        self._frozen: Optional[tuple] = None             # (read at, state): frozen()'s last reading
        from agentco.config import databases
        self.alias = databases.alias_for(dsn, self.schema, pool_max=pool_max, read_only=read_only)
        try:
            self.migration_warnings = self._prepare() if migrate and not read_only else self._reachable()
        except Exception:
            databases.release(self.alias)
            self.alias = ""
            raise

    def _prepare(self) -> List[str]:
        """One plain connection says clearly why the database can't be used; then Django brings the schema up to
        date."""
        from agentco.config import databases
        _connect(self.dsn, self.schema).close()
        try:
            return databases.migrate(self.alias)
        except Exception as exc:  # noqa: BLE001 — a runtime SQL migration or a Django migration failed
            raise StoreError(str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__,
                             "db.migrate") from None

    def _reachable(self) -> List[str]:
        _connect(self.dsn, self.schema).close()          # a clear StoreError now, rather than a pool timeout later
        return []

    def close(self) -> None:
        from agentco.config import databases
        if getattr(self, "alias", ""):
            databases.release(self.alias)
            self.alias = ""

    # ------------------------------------------------------------------ the connection
    @contextmanager
    def using(self) -> Iterator[str]:
        """This store's database (its alias) for one call; the thread's connection goes back to the pool at its end,
        unless a transaction is still open on it. No free connection in time: StoreError db.busy."""
        from psycopg_pool import PoolTimeout

        from agentco.config import databases
        try:
            yield self.alias
        except Exception as exc:
            if isinstance(exc, PoolTimeout) or isinstance(exc.__cause__, PoolTimeout):   # psycopg's, or Django's wrapping
                raise StoreError("the database has no free connection (DATABASE_POOL_MAX)", "db.busy") from None
            raise
        finally:
            databases.give_back(self.alias)

    def manager(self, model: Any) -> Any:
        """A model's manager on this store's database: `store.manager(Run).start(…)`."""
        return model.objects.db_manager(self.alias)

    @contextmanager
    def connection(self) -> Iterator[Connection]:
        """The database for several statements; use transaction() to make them atomic."""
        with self.using() as alias:
            yield Connection(alias)

    @contextmanager
    def transaction(self) -> Iterator[Connection]:
        """Inside one transaction: everything in the block is committed together, or nothing is."""
        from django.db import transaction
        with self.using() as alias:
            with transaction.atomic(using=alias):
                yield Connection(alias)

    def ping(self, timeout: float = 2.0) -> bool:
        """Is the database answering right now (health checks)? Never waits longer than `timeout`."""
        from django.db import connections
        pool = connections[self.alias].pool
        if pool is None:
            try:
                with self.connection() as conn:
                    conn.execute("SELECT 1")
                return True
            except Exception:  # noqa: BLE001
                return False
        try:
            pool.open()
            conn = pool.getconn(timeout=timeout)
        except Exception:  # noqa: BLE001
            return False
        try:
            conn.execute("SELECT 1")
            return True
        except Exception:  # noqa: BLE001
            return False
        finally:
            pool.putconn(conn)

    def stats(self) -> Dict[str, int]:
        """The pool's counters (pool_size, pool_available, requests_waiting, …) for status lines and the load test."""
        from django.db import connections
        pool = connections[self.alias].pool
        return dict(pool.get_stats()) if pool is not None else {}

    # ------------------------------------------------------------------ for packages and admin tools
    def execute(self, sql: str, args: Sequence[Any] = ()) -> Result:
        """Run one statement (%s placeholders). Returns its rows (fetchone / fetchall) and rowcount."""
        with self.connection() as conn:
            return conn.execute(sql, args)

    def query(self, sql: str, args: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        return self.execute(sql, args).rows

    def executemany(self, sql: str, rows: Sequence[Sequence[Any]]) -> None:
        with self.transaction() as conn:
            conn.executemany(sql, rows)

    def migrate(self, sql: str) -> None:
        """A package's own tables (PostgreSQL DDL, several statements allowed, no parameters)."""
        with self.connection() as conn:
            conn.execute(sql)

    _all = query

    # ------------------------------------------------------------------ the audit log
    def audit(self, agent: str, kind: str, detail: Any, run_id: Optional[int] = None) -> None:
        from agentco.apps.operations.models import AuditEntry
        with self.using():
            self.manager(AuditEntry).record(agent, kind, detail, run_id)

    def audit_rows(self, limit: int = 100) -> List[Dict[str, Any]]:
        from agentco.apps.operations.models import AuditEntry
        with self.using():
            return self.manager(AuditEntry).latest(limit)

    # ------------------------------------------------------------------ approvals
    def create_approval(self, agent: str, approver: str, action: str, amount_uzs: int, reason: str,
                        payload: Optional[str] = None, asked_by: Optional[str] = None) -> int:
        """`payload`: the exact tool call ({"tool", "args"}) that runs once a person approves (Engine.run_approved);
        `asked_by`: the person whose question made it (who.identity): an amount is never theirs to decide."""
        from agentco.apps.operations.models import Approval
        with self.using():
            return self.manager(Approval).ask(agent, approver, action, amount_uzs, reason, payload, asked_by)

    def decide_approval(self, approval_id: int, approved: bool, decided_by: str) -> Optional[Dict[str, Any]]:
        """The decided approval — or None when it was not pending any more (someone else decided it a moment ago)."""
        from agentco.apps.operations.models import Approval
        with self.using():
            return self.manager(Approval).decide(approval_id, approved, decided_by)

    def interrupt_running_approvals(self) -> List[Dict[str, Any]]:
        """At startup: approved changes that were running when the runtime stopped, marked interrupted."""
        from agentco.apps.operations.models import Approval
        with self.using():
            return self.manager(Approval).interrupt_running()

    def claim_approved(self, approval_id: int) -> Optional[Dict[str, Any]]:
        """An approved request that holds a tool call, taken for running exactly once (status approved → running)."""
        from agentco.apps.operations.models import Approval
        with self.using():
            return self.manager(Approval).claim(approval_id)

    def finish_approval(self, approval_id: int, status: str) -> None:
        """After running an approved call: done | failed | expired."""
        from agentco.apps.operations.models import Approval
        with self.using():
            self.manager(Approval).finish(approval_id, status)

    def approved_like(self, agent: str, action: str, since: float,
                      amount_uzs: Optional[int] = None) -> Optional[Dict[str, Any]]:
        from agentco.apps.operations.models import Approval
        with self.using():
            return self.manager(Approval).approved_like(agent, action, since, amount_uzs)

    def pending_approvals(self, approver: Optional[str] = None) -> List[Dict[str, Any]]:
        from agentco.apps.operations.models import Approval
        with self.using():
            return self.manager(Approval).pending(approver)

    # ------------------------------------------------------------------ usage and cost
    def record_usage(self, agent: str, model: str, usage: Dict[str, int], cost_usd: float, run_id: Optional[int] = None) -> None:
        """One model call (or a tool's price). `day` is the company's date: the daily budget follows its day."""
        from agentco.apps.operations.models import UsageRecord
        day = company_today()
        with self.using():
            self.manager(UsageRecord).record(day, agent, model, usage, cost_usd, run_id)
        self._spent_add(day, float(cost_usd or 0))

    SPENT_SECONDS = 5.0       # how stale today's total may be; what this process spends counts at once

    def spent_today(self) -> float:
        """Today's spending (the company's day). The budget is checked at every model step, so the sum is read from
        the database at most every SPENT_SECONDS and this process's own spending is added as it happens: other
        processes' spending (the console, a second runtime) shows within seconds."""
        from agentco.apps.operations.models import UsageRecord
        day, now = company_today(), time.monotonic()
        with self._spent_lock:
            cached = self._spent
            if cached and cached[0] == day and now - cached[1] < self.SPENT_SECONDS:
                return cached[2]
        with self.using():
            total = self.manager(UsageRecord).spent_on(day)
        with self._spent_lock:
            self._spent = (day, now, total)
        return total

    def _spent_add(self, day: str, cost: float) -> None:
        with self._spent_lock:
            if self._spent and self._spent[0] == day:
                self._spent = (day, self._spent[1], self._spent[2] + cost)

    # ------------------------------------------------------------------ the freeze (docs/permissions.md → Freeze)
    FROZEN_SECONDS = 2.0      # how stale the freeze may be here: a flip in another process applies within this

    def frozen(self) -> Optional[Dict[str, Any]]:
        """{"since", "by"} while the company is frozen (agentco freeze, the owner's /freeze): agents answer but
        change, ask for money, run approved calls and spend nothing. None = not frozen. Read from the database at most
        every FROZEN_SECONDS; a database that cannot say keeps the last state read (none yet: not frozen)."""
        from agentco.apps.operations.models import Switch
        now, cached = time.monotonic(), self._frozen
        if cached is not None and now - cached[0] < self.FROZEN_SECONDS:
            return cached[1]
        try:
            with self.using():
                row = self.manager(Switch).state("freeze")
            state = {"since": row["changed_at"], "by": row["changed_by"]} if row and row.get("active") else None
        except Exception:  # noqa: BLE001 — an older database without the table, or one away for a moment
            state = cached[1] if cached is not None else None
        self._frozen = (now, state)
        return state

    def set_frozen(self, on: bool, by: str, via: str) -> Dict[str, Any]:
        """Freeze or unfreeze the company: {"frozen", "since", "by", "changed"}. Audited with who (`by`, the actor)
        and where (`via`: terminal | front:<id>) when it changes; already so changes nothing."""
        from agentco.apps.operations.models import Switch
        with self.using():
            row, changed = self.manager(Switch).flip("freeze", on, by)
        self._frozen = None
        if changed:
            self.audit(by, "freeze_on" if on else "freeze_off", {"via": via})
        return {"frozen": bool(row.get("active")), "since": row.get("changed_at"), "by": row.get("changed_by"),
                "changed": changed}

    def cost_by_agent(self, days: int = 30) -> List[Dict[str, Any]]:
        from agentco.apps.operations.models import UsageRecord
        with self.using():
            return self.manager(UsageRecord).cost_by_agent(days)

    # ------------------------------------------------------------------ runs: the work behind each answer
    def start_run(self, agent: str, kind: str, parent_id: Optional[int] = None, root_id: Optional[int] = None,
                  conversation_id: Optional[int] = None, task: Optional[str] = None) -> int:
        from agentco.apps.conversations.models import Run
        with self.using():
            return self.manager(Run).start(agent, kind, parent_id, root_id, conversation_id, task)

    def finish_run(self, run_id: int, status: str, steps: int = 0, tools: Sequence[str] = (), error: Optional[str] = None) -> None:
        """Close a run: its status, and its tokens and cost summed from the usage it recorded."""
        from agentco.apps.conversations.models import Run
        with self.using():
            self.manager(Run).finish(run_id, status, steps, tools, error)

    def interrupt_stale_runs(self, older_than_minutes: int = 60) -> int:
        """Runs still marked running long after any run could take (the runtime stopped while they ran)."""
        from agentco.apps.conversations.models import Run
        with self.using():
            return self.manager(Run).interrupt_stale(older_than_minutes)

    # ------------------------------------------------------------------ memory
    def remember(self, agent: str, department: str, text: str) -> int:
        from agentco.apps.operations.models import Memory
        with self.using():
            return self.manager(Memory).remember(agent, department, text)

    def recall(self, query: str, department: Optional[str] = None, limit: int = 8,
               agents: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
        """Notes matching any of the query's words. `agents`: only notes these agents wrote."""
        from agentco.apps.operations.models import Memory
        with self.using():
            return self.manager(Memory).recall(query, department, limit, agents)

    # ------------------------------------------------------------------ follow-ups and schedules
    def add_followup(self, agent: str, due: str, task: str, allowed: Optional[Iterable[str]] = None) -> int:
        """`allowed`: whom the person it was scheduled for may reach; it runs with the same limit (None = no limit)."""
        from agentco.apps.operations.models import Followup
        with self.using():
            return self.manager(Followup).add(agent, due, task, allowed)

    def due_followups(self, now_iso: str) -> List[Dict[str, Any]]:
        from agentco.apps.operations.models import Followup
        with self.using():
            return self.manager(Followup).due(now_iso)

    def close_followup(self, fid: int) -> None:
        from agentco.apps.operations.models import Followup
        with self.using():
            self.manager(Followup).close(fid)

    def claim_followup(self, fid: int) -> bool:
        """Take a due follow-up for running, once, even with several runtimes on one database."""
        from agentco.apps.operations.models import Followup
        with self.using():
            return self.manager(Followup).claim(fid)

    def claim_schedule(self, key: str, slot: str) -> bool:
        """True once per (schedule, time slot), even with several runtimes on one database."""
        from agentco.apps.operations.models import ScheduleRun
        with self.using():
            return self.manager(ScheduleRun).claim(key, slot)

    # ------------------------------------------------------------------ invites: a one-time link for a new person
    def create_invite(self, name: str, role: str = "", approver_for=(), days: float = 7, fronts=None, can_ask=None) -> str:
        """A single-use invite. `fronts`: the only fronts the person will be able to use (None = every members front);
        `can_ask`: whom they may ask ("*", or departments / agents)."""
        from agentco.apps.operations.models import Invite
        with self.using():
            return self.manager(Invite).make(name, role, approver_for, days, fronts, can_ask)

    def take_invite(self, code: str, telegram_id: int) -> Optional[Dict[str, Any]]:
        """The invite, marked used by this person — or None when unknown, already used or expired (single use, atomic)."""
        from agentco.apps.operations.models import Invite
        with self.using():
            return self.manager(Invite).take(code, telegram_id)

    def open_invites(self) -> List[Dict[str, Any]]:
        from agentco.apps.operations.models import Invite
        with self.using():
            return self.manager(Invite).open()


# ---------------------------------------------------------------------- scratch schemas (tests) and admin helpers

def new_schema(dsn: str) -> str:
    """A fresh, empty schema in that database (for a throwaway store or a test company)."""
    name = "s_" + uuid.uuid4().hex[:16]
    conn = _connect(dsn)
    try:
        conn.execute(f"CREATE SCHEMA {name}")
    finally:
        conn.close()
    return name


def scratch_url(dsn: Optional[str] = None) -> str:
    """A DATABASE_URL to a fresh schema of the scratch database (tests: a test company's .env)."""
    dsn = dsn or os.environ.get("AGENTCO_SCRATCH_DATABASE_URL")
    if not dsn:
        raise StoreError("no scratch database (AGENTCO_SCRATCH_DATABASE_URL)", "db.missing")
    schema = new_schema(dsn)
    sep = "&" if "?" in dsn else "?"
    return f"{dsn}{sep}options={quote('-c search_path=' + schema)}"


def close_scratch_stores() -> None:
    for store in list(Store._scratch):
        store.close()
