"""Load test of the conversation system: the database at a realistic size, and the runtime under realistic model
latency. docs/load-testing.md explains the method and the last results.

    .venv/bin/python scripts/loadtest.py                          all of it: 5 million messages, then every scenario
    .venv/bin/python scripts/loadtest.py --messages 200000 --quick a small, fast run (also what the test suite runs)
    .venv/bin/python scripts/loadtest.py --only db --reuse         the database scenarios on the data already seeded
    .venv/bin/python scripts/loadtest.py --only e2e                the runtime scenarios (Telegram and HTTP fronts)
    .venv/bin/python scripts/loadtest.py --only remote --quick     the database on another server: +0/5/20/50 ms a round trip

Part A, the database (a company that has used the system for a year): N messages over 12 months, with the
participants, chats, conversations, runs and usage behind them, written with COPY. Then: the write path of one
question at 1-64 concurrent workers, a burst, the read paths (history, search, keyset vs OFFSET pages, analytics),
EXPLAIN ANALYZE of every hot query, retention (a month deleted by timestamp in batches, as the nightly upkeep does),
and the pool losing every connection under load.

Part B, end to end: the real Engine, CompanyAPI, Telegram gateway and HTTP front, with a model that answers after a
log-normal delay (median 2.5 s, like a short Sonnet answer) and a Telegram API that takes 50 ms: bursts at different
worker counts, a steady Poisson stream, and the HTTP API under a burst.

Measured: throughput, p50/p95/p99/max latency, error rate, the database's commits, cache hit ratio and connections,
and this process's CPU and memory. Results go to loadtest-results.json and a printed report.

Needs a local PostgreSQL where this user may create databases (AGENTCO_TEST_DATABASE_URL, as for the tests). It makes
its own database (agentco_loadtest) and never touches a company's.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import random
import resource
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agentco.runtime.conversations import BATCH, ChatRef, Conversations, Inbox, SenderRef, _batched  # noqa: E402
from agentco.runtime.store import Store, _connect  # noqa: E402

ADMIN_URL = os.environ.get("AGENTCO_TEST_DATABASE_URL", "postgresql://127.0.0.1:5432/postgres")
DB_NAME = "agentco_loadtest"
AGENTS = [f"{d}.{r}" for d in ("hr", "moliya", "taminot", "marketing", "sifat", "data", "yuridik", "savdo")
          for r in ("head", "a", "b", "c", "d")]                     # 40 agents in 8 departments
WORDS = ("burger lavash narx maosh ish e'lon shartnoma ta'minot buyurtma mijoz sotuv hisobot kassa filial yetkazib "
         "berish xodim intervyu rezyume ombor qoldiq go'sht non sous kartoshka reklama post instagram rasm video "
         "byudjet soliq faktura to'lov qarz bank kredit oylik smena jadval mehmon sifat tekshiruv sanitariya "
         "отчет продажи заказ поставщик цена оплата договор склад сотрудник зарплата клиент доставка акция "
         "report sales order invoice price payment contract stock staff salary customer delivery campaign "
         "bugun kecha ertaga hafta oy yil qancha nechta qachon nega qanday kerak tayyorla yubor tekshir hisobla").split()
RNG = random.Random(20261002)


# ------------------------------------------------------------------------------------------------ measuring

class Recorder:
    """Latencies (seconds) and errors of one scenario, from many threads."""

    def __init__(self, name: str):
        self.name, self.lock = name, threading.Lock()
        self.samples: List[float] = []
        self.errors: Dict[str, int] = {}
        self.t0 = time.perf_counter()
        self.t1: Optional[float] = None

    def ok(self, seconds: float) -> None:
        with self.lock:
            self.samples.append(seconds)

    def fail(self, exc: BaseException) -> None:
        with self.lock:
            key = type(exc).__name__
            self.errors[key] = self.errors.get(key, 0) + 1

    def timed(self, fn: Callable[[], Any]) -> Any:
        t = time.perf_counter()
        try:
            out = fn()
        except Exception as exc:  # noqa: BLE001
            self.fail(exc)
            return None
        self.ok(time.perf_counter() - t)
        return out

    def stop(self) -> "Recorder":
        self.t1 = time.perf_counter()
        return self

    def summary(self) -> Dict[str, Any]:
        wall = (self.t1 or time.perf_counter()) - self.t0
        s = sorted(self.samples)
        n, errors = len(s), sum(self.errors.values())
        pct = lambda p: round(s[min(n - 1, int(math.ceil(p * n)) - 1)] * 1000, 2) if n else None   # noqa: E731
        return {"name": self.name, "ok": n, "errors": errors, "error_rate": round(errors / max(1, n + errors), 4),
                "error_kinds": self.errors, "seconds": round(wall, 2), "per_second": round(n / wall, 1) if wall else None,
                "p50_ms": pct(0.50), "p95_ms": pct(0.95), "p99_ms": pct(0.99), "max_ms": round(s[-1] * 1000, 2) if n else None,
                "mean_ms": round(statistics.fmean(s) * 1000, 2) if n else None}


class Sampler:
    """Once a second while a scenario runs: the database's connections (by state) and this process's memory."""

    def __init__(self, dsn: str):
        self.dsn, self.stop_ = dsn, threading.Event()
        self.connections: List[int] = []
        self.active: List[int] = []
        self.rss_mb: List[float] = []
        self.thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> "Sampler":
        self.cpu0, self.wall0 = _cpu(), time.perf_counter()
        self.db0 = db_counters(self.dsn)
        self.thread.start()
        return self

    def _run(self) -> None:
        conn = None
        while not self.stop_.is_set():
            try:                                   # the "connections killed" scenario kills this one too: reconnect
                conn = conn or _connect(self.dsn)
                rows = conn.execute("SELECT state, count(*) AS n FROM pg_stat_activity WHERE datname = current_database() "
                                    "AND pid <> pg_backend_pid() GROUP BY state").fetchall()
                self.connections.append(sum(r["n"] for r in rows))
                self.active.append(sum(r["n"] for r in rows if r["state"] == "active"))
            except Exception:  # noqa: BLE001
                conn = None
            self.rss_mb.append(_rss_mb())
            self.stop_.wait(1.0)
        if conn is not None:
            conn.close()

    def __exit__(self, *exc: Any) -> None:
        self.stop_.set()
        self.thread.join()
        wall = time.perf_counter() - self.wall0
        self.cpu = _cpu() - self.cpu0
        self.result = {"cpu_seconds": round(self.cpu, 2), "cpu_percent_of_one_core": round(100 * self.cpu / wall, 1) if wall else 0,
                       "rss_mb_max": round(max(self.rss_mb or [_rss_mb()]), 1),
                       "db_connections_max": max(self.connections or [0]), "db_active_max": max(self.active or [0]),
                       "db": db_delta(self.db0, db_counters(self.dsn), wall)}


class LatencyProxy:
    """A TCP proxy in front of PostgreSQL that adds `ms` to every round trip (half each way, order kept) and counts
    the round trips: each time the client speaks again after the server answered. The database on another server,
    without another server."""

    def __init__(self, dsn: str, ms: float):
        from urllib.parse import urlsplit
        self.url, self.half = urlsplit(dsn), ms / 2000
        self.ms, self.turns = ms, 0
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)

    def start(self) -> "LatencyProxy":
        self.thread.start()
        self.server = asyncio.run_coroutine_threadsafe(asyncio.start_server(self._client, "127.0.0.1", 0),
                                                       self.loop).result()
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    @property
    def dsn(self) -> str:
        user = self.url.netloc.rpartition("@")[0]
        return self.url._replace(netloc=(user + "@" if user else "") + f"127.0.0.1:{self.port}").geturl()

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        up_reader, up_writer = await asyncio.open_connection(self.url.hostname or "127.0.0.1", self.url.port or 5432)
        last = ["server"]

        async def pump(src: asyncio.StreamReader, dst: asyncio.StreamWriter, side: str) -> None:
            queue: asyncio.Queue = asyncio.Queue()

            async def deliver() -> None:
                while True:
                    due, data = await queue.get()
                    await asyncio.sleep(max(0.0, due - self.loop.time()))
                    if not data:
                        dst.close()
                        return
                    dst.write(data)
                    await dst.drain()
            sender = asyncio.ensure_future(deliver())
            try:
                while True:
                    data = await src.read(65536)
                    if side == "client" and data and last[0] == "server":
                        self.turns += 1
                    last[0] = side
                    await queue.put((self.loop.time() + self.half, data))
                    if not data:
                        break
            except ConnectionError:
                await queue.put((0.0, b""))
            await sender
        try:
            await asyncio.gather(pump(reader, up_writer, "client"), pump(up_reader, writer, "server"))
        except ConnectionError:
            pass

    def stop(self) -> None:
        async def shutdown() -> None:
            self.server.close()
            tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        asyncio.run_coroutine_threadsafe(shutdown(), self.loop).result(timeout=5)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)
        self.loop.close()


def _cpu() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF)
    return r.ru_utime + r.ru_stime


def _rss_mb() -> float:
    try:
        return int(subprocess.run(["ps", "-o", "rss=", "-p", str(os.getpid())], capture_output=True, text=True).stdout) / 1024
    except (ValueError, OSError):
        return 0.0


def db_counters(dsn: str) -> Dict[str, float]:
    conn = _connect(dsn)
    try:
        row = conn.execute("SELECT xact_commit, xact_rollback, blks_read, blks_hit, tup_inserted, tup_updated, tup_deleted, "
                           "tup_returned, tup_fetched, temp_bytes, deadlocks FROM pg_stat_database "
                           "WHERE datname = current_database()").fetchone()
        return {k: float(v or 0) for k, v in row.items()}
    finally:
        conn.close()


def db_delta(a: Dict[str, float], b: Dict[str, float], wall: float) -> Dict[str, Any]:
    d = {k: b[k] - a[k] for k in a}
    reads = d["blks_read"] + d["blks_hit"]
    return {"commits_per_second": round(d["xact_commit"] / wall, 1) if wall else None, "rollbacks": int(d["xact_rollback"]),
            "cache_hit_ratio": round(d["blks_hit"] / reads, 4) if reads else None, "rows_inserted": int(d["tup_inserted"]),
            "rows_updated": int(d["tup_updated"]), "temp_mb": round(d["temp_bytes"] / 2 ** 20, 1), "deadlocks": int(d["deadlocks"])}


def hammer(name: str, workers: int, seconds: float, work: Callable[[random.Random], Any], dsn: str) -> Dict[str, Any]:
    """`workers` threads calling work() as fast as they can for `seconds`."""
    rec = Recorder(name)
    deadline = time.perf_counter() + seconds

    def loop(seed: int) -> None:
        rng = random.Random(seed)
        while time.perf_counter() < deadline:
            rec.timed(lambda: work(rng))

    with Sampler(dsn) as sampler, ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(loop, range(workers)))
    return {**rec.stop().summary(), "workers": workers, **sampler.result}


def explain(store: Store, sql: str, args: Tuple[Any, ...]) -> Dict[str, Any]:
    rows = store.query("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, args)
    plan = rows[0]["QUERY PLAN"][0]
    text = "\n".join(r["QUERY PLAN"] for r in store.query("EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, TIMING OFF) " + sql, args))
    nodes: List[str] = []

    def walk(node: Dict[str, Any]) -> None:
        nodes.append(node["Node Type"] + (f" on {node['Relation Name']}" if node.get("Relation Name") else ""))
        for child in node.get("Plans") or []:
            walk(child)
    walk(plan["Plan"])
    return {"ms": round(plan["Execution Time"], 3), "planning_ms": round(plan["Planning Time"], 3),
            "seq_scans_on_messages": len([n for n in nodes if n == "Seq Scan on messages"]),
            "indexes": sorted({line.split(" using ")[1].split(" on ")[0].strip() if " using " in line
                               else line.split("Bitmap Index Scan on ")[1].split()[0]
                               for line in text.splitlines() if (" using " in line and "Scan" in line)
                               or "Bitmap Index Scan on " in line}),
            "plan": text}


# ------------------------------------------------------------------------------------------------ the data

def database(fresh: bool) -> str:
    admin = _connect(ADMIN_URL)
    try:
        exists = admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,)).fetchone()
        if fresh and exists:
            admin.execute(f'DROP DATABASE "{DB_NAME}" WITH (FORCE)')
            exists = None
        if not exists:
            admin.execute(f'CREATE DATABASE "{DB_NAME}"')
    finally:
        admin.close()
    from urllib.parse import urlsplit, urlunsplit
    return urlunsplit(urlsplit(ADMIN_URL)._replace(path="/" + DB_NAME))


def sentence(rng: random.Random, words: int) -> str:
    # Zipf-like: a few words very often (like real chat), the rest rarely
    return " ".join(WORDS[min(len(WORDS) - 1, int(rng.paretovariate(1.2)) - 1)] if rng.random() < 0.7 else rng.choice(WORDS)
                    for _ in range(max(1, words)))


def seed(dsn: str, messages: int, months: int = 12, schema: Optional[str] = None) -> Dict[str, Any]:
    """A year of one busy company, written with COPY (identity values given explicitly, sequences moved after)."""
    t0 = time.perf_counter()
    store = Store(dsn, schema=schema)
    now = datetime.now(timezone.utc)
    with store.connection() as conn:                                  # indexes are built once after the load: far
        indexes = [r["indexdef"] for r in conn.execute(                 # faster than updating them row by row
            "SELECT indexdef FROM pg_indexes WHERE tablename = 'messages' AND schemaname = current_schema() "
            "AND indexname <> 'messages_pkey'").fetchall()]
        for name in [r["indexname"] for r in conn.execute("SELECT indexname FROM pg_indexes WHERE tablename = 'messages' "
                                                          "AND schemaname = current_schema() AND indexname <> 'messages_pkey'")]:
            conn.execute(f"DROP INDEX {name}")
    people = max(200, messages // 2500)
    guests = people // 4
    rng = RNG
    questions = messages // 2
    q_pool = [sentence(rng, int(rng.lognormvariate(2.0, 0.6))) for _ in range(20000)]
    a_pool = [sentence(rng, int(rng.lognormvariate(3.6, 0.7))) for _ in range(20000)]

    participants = [(i + 1, "member" if i < people else "guest", f"Person {i + 1}" if i < people else None, f"P{i + 1}")
                    for i in range(people + guests)]
    identities = [(i + 1, i + 1, "telegram", str(10_000_000 + i)) for i in range(people + guests)]
    chats: List[Tuple[int, str, str, str, Optional[str]]] = []
    for p in range(people):
        chats.append((len(chats) + 1, "main", str(10_000_000 + p), "private", f"Person {p + 1}"))
    for g in range(max(10, people // 20)):
        chats.append((len(chats) + 1, "main", str(-1_000_000 - g), "group", f"Group {g + 1}"))
    for a in range(people // 5):
        chats.append((len(chats) + 1, "app", f"user:Person {a + 1}/default", "api", f"Person {a + 1}"))
    conversations: List[Tuple[int, int, str]] = []
    for chat_id, _, _, kind, _ in chats:
        for agent in rng.sample(AGENTS, 1 if kind == "group" else rng.choice((1, 1, 2, 2, 3, 4))):
            conversations.append((len(conversations) + 1, chat_id, agent))
    weights = [1 / (i + 1) ** 0.8 for i in range(len(conversations))]   # a few very busy conversations, a long tail
    rng.shuffle(weights)
    chat_kind = {c[0]: c[3] for c in chats}
    owner = {c[0]: (int(c[2]) - 10_000_000 + 1 if c[3] == "private" else None) for c in chats}
    api_owner = {c[0]: int(c[2].split("Person ")[1].split("/")[0]) for c in chats if c[3] == "api"}
    span = timedelta(days=31 * months).total_seconds()
    hours = [0.2] * 7 + [1.0, 2.0, 3.0, 3.0, 3.0, 2.5, 2.0, 3.0, 3.0, 3.0, 2.5, 2.0, 1.5, 1.0, 0.6, 0.4] + [0.3]

    with store.connection() as conn:
        with conn.cursor() as cur:
            with cur.copy("COPY participants (id, kind, member_name, display_name) FROM STDIN") as cp:
                for row in participants:
                    cp.write_row(row)
            with cur.copy("COPY participant_identities (id, participant_id, channel, external_id) FROM STDIN") as cp:
                for row in identities:
                    cp.write_row(row)
            with cur.copy("COPY chats (id, front, external_id, kind, title) FROM STDIN") as cp:
                for row in chats:
                    cp.write_row(row)
            with cur.copy("COPY conversations (id, chat_id, agent) FROM STDIN") as cp:
                for row in conversations:
                    cp.write_row(row)
        picks = rng.choices(range(len(conversations)), weights=weights, k=questions)
        run_rows, msg_rows, usage_rows = [], [], []
        for q, ci in enumerate(picks):
            vid, chat_id, agent = conversations[ci]
            day = now - timedelta(seconds=rng.random() * span)
            hour = rng.choices(range(24), weights=hours)[0]
            at = day.replace(hour=hour, minute=rng.randrange(60), second=rng.randrange(60), microsecond=rng.randrange(10 ** 6))
            if at > now:
                at -= timedelta(days=1)
            took = timedelta(seconds=min(300.0, rng.lognormvariate(1.8, 0.6)))
            run_id = q + 1
            kind = chat_kind[chat_id]
            pid = owner[chat_id] if kind == "private" else api_owner.get(chat_id) if kind == "api" else rng.randrange(1, people + guests + 1)
            failed = rng.random() < 0.02
            cost = round(rng.lognormvariate(-5.0, 0.8), 6)
            run_rows.append((run_id, vid, agent, "question", "failed" if failed else "done", at, at + took, rng.choice((1, 1, 2, 3)),
                             1200, 300, cost))
            msg_rows.append((2 * q + 1, at, vid, pid, "in", "failed" if failed else "answered", rng.choice(q_pool), str(q), run_id))
            if not failed:
                msg_rows.append((2 * q + 2, at + took, vid, None, "out", "undelivered" if rng.random() < 0.005 else "sent",
                                 rng.choice(a_pool), None, run_id))
            usage_rows.append((at.timestamp(), at.strftime("%Y-%m-%d"), agent, "claude-sonnet-5", 1200, 300, 0, 0, cost, run_id))
        with conn.cursor() as cur:
            with cur.copy("COPY runs (id, conversation_id, agent, kind, status, started_at, finished_at, steps, input_tokens, "
                          "output_tokens, cost_usd) FROM STDIN") as cp:
                for row in run_rows:
                    cp.write_row(row)
            with cur.copy("COPY messages (id, created_at, conversation_id, participant_id, direction, status, body, external_id, "
                          "run_id) FROM STDIN") as cp:
                for row in msg_rows:
                    cp.write_row(row)
            with cur.copy("COPY usage (ts, day, agent, model, input_tokens, output_tokens, cache_read, cache_write, cost_usd, "
                          "run_id) FROM STDIN") as cp:
                for row in usage_rows:
                    cp.write_row(row)
        loaded = time.perf_counter()
        conn.execute("SET maintenance_work_mem = '1GB'")
        for definition in indexes:
            conn.execute(definition)
        for table in ("participants", "participant_identities", "chats", "conversations", "runs", "messages", "usage"):
            conn.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT max(id) FROM {table}))")
        conn.execute("ANALYZE")
        sizes = conn.execute("SELECT relname AS name, pg_total_relation_size(oid) AS bytes FROM pg_class WHERE relname IN "
                             "('messages', 'runs', 'usage', 'conversations', 'chats', 'participants') AND relkind IN ('r', 'p')").fetchall()
        total = conn.execute("SELECT pg_database_size(current_database()) AS b").fetchone()["b"]
        part = conn.execute("SELECT pg_total_relation_size('messages') AS b").fetchone()["b"]
    store.close()
    return {"messages": len(msg_rows), "questions": questions, "participants": len(participants), "chats": len(chats),
            "conversations": len(conversations), "runs": len(run_rows), "usage_rows": len(usage_rows),
            "seconds_copy": round(loaded - t0, 1), "seconds_total": round(time.perf_counter() - t0, 1),
            "database_mb": round(total / 2 ** 20), "messages_mb": round((part or 0) / 2 ** 20),
            "table_mb": {r["name"]: round(r["bytes"] / 2 ** 20) for r in sizes}}


def sample_conversations(store: Store, n: int) -> List[Dict[str, Any]]:
    return store.query("SELECT v.id, v.agent, c.front, c.external_id, c.kind FROM conversations v JOIN chats c ON c.id = v.chat_id "
                       "ORDER BY random() LIMIT %s", (n,))


# ------------------------------------------------------------------------------------------------ part A: the database

def question_db_work(store: Store, conv: Conversations, inbox: Inbox, rows: List[Dict[str, Any]], rng: random.Random) -> None:
    """Everything the runtime does in the database for one Telegram question with a two-step answer (no model)."""
    r = rows[rng.randrange(len(rows))]
    chat = ChatRef(r["front"], r["external_id"], r["kind"])
    who = SenderRef("telegram", f"load-{rng.randrange(2000)}" if r["kind"] == "group" else r["external_id"], "Load")
    key = f"{rng.random():.12f}"
    inbox.journal("load", [(key, {"message": {"text": "x"}})])
    inbox.start("load", key)
    ex = conv.open(chat, who, r["agent"], sentence(rng, 8), external_id=key)
    conv.history(ex)
    store.spent_today()                                         # the budget check at the start …
    run = store.start_run(r["agent"], "question", conversation_id=ex.conversation_id)
    for _ in range(2):                                          # … and two model steps
        store.spent_today()
        store.record_usage(r["agent"], "claude-sonnet-5", {"input_tokens": 1500, "output_tokens": 200}, 0.0075, run_id=run)
    store.audit(r["agent"], "tool", {"name": "pos__sales_summary", "input": {}, "error": False}, run)
    store.finish_run(run, "done", 2, ["pos__sales_summary"])
    out = conv.answered(ex, sentence(rng, 40), run)
    inbox.finish("load", key, "done", None, out.id if out else None)


def part_a(dsn: str, quick: bool) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    secs = 6 if quick else 20
    store = Store(dsn, pool_max=10)
    conv, inbox = Conversations(store), Inbox(store)
    rows = sample_conversations(store, 2000)
    biggest = store.query("SELECT conversation_id AS id, count(*) AS n FROM messages GROUP BY 1 ORDER BY 2 DESC LIMIT 1")[0]

    # A1 the write path of one question, at growing concurrency (pool of 10)
    out["write_path"] = [hammer(f"question DB work, {w} workers, pool 10", w, secs,
                                lambda rng: question_db_work(store, conv, inbox, rows, rng), dsn)
                         for w in ((1, 8, 32) if quick else (1, 4, 16, 32, 64))]
    big = Store(dsn, pool_max=32)
    conv32, inbox32 = Conversations(big), Inbox(big)
    out["write_path_pool_32"] = hammer("question DB work, 64 workers, pool 32", 64, secs,
                                       lambda rng: question_db_work(big, conv32, inbox32, rows, rng), dsn)
    big.close()

    # A2 a burst: many questions at once, queued on 32 workers
    n = 500 if quick else 3000
    rec = Recorder(f"burst of {n} questions on 32 workers")
    start = time.perf_counter()

    def one(i: int) -> None:
        rng = random.Random(i)
        try:
            question_db_work(store, conv, inbox, rows, rng)
            rec.ok(time.perf_counter() - start)          # from the moment the burst arrived
        except Exception as exc:  # noqa: BLE001
            rec.fail(exc)
    with Sampler(dsn) as sampler, ThreadPoolExecutor(max_workers=32) as pool:
        list(pool.map(one, range(n)))
    out["burst"] = {**rec.stop().summary(), **sampler.result}

    # A3 reads at size
    reads: Dict[str, Any] = {}
    sample = rows[:300]
    rec = Recorder("history window")
    for r in sample:
        ex = conv.open(ChatRef(r["front"], r["external_id"], r["kind"]), SenderRef("telegram", r["external_id"], "R"), r["agent"], "q")
        rec.timed(lambda: conv.history(ex))
    reads["history"] = rec.stop().summary()
    for label, words in (("search, common word", "burger"), ("search, rare word", "sanitariya tekshiruv"), ("search, no words", "")):
        rec = Recorder(label)
        for r in sample:
            rec.timed(lambda: conv.search(r["id"], words, days=365))
        reads[label] = rec.stop().summary()
    rec = Recorder("search in the busiest conversation")
    for _ in range(50):
        rec.timed(lambda: conv.search(biggest["id"], "narx", days=365))
    reads["search_busiest"] = {**rec.stop().summary(), "conversation_messages": biggest["n"]}
    for label, words, days in (("global search, rare, 30 days", "sanitariya", 30), ("global search, common, 30 days", "burger", 30),
                               ("global search, rare, 365 days", "sanitariya", 365)):
        rec = Recorder(label)
        for _ in range(5 if quick else 15):
            rec.timed(lambda: conv.find(words, days=days, limit=20))
        reads[label] = rec.stop().summary()
    pages: Dict[str, Any] = {}
    cursor = None
    depth = 0
    t_first = None
    for depth in range(1, 201):
        t = time.perf_counter()
        rows_, cursor = conv.page(biggest["id"], cursor, 50)
        if depth == 1:
            t_first = time.perf_counter() - t
        if not cursor:
            break
    t_last = time.perf_counter() - t
    pages["keyset_first_page_ms"], pages["keyset_last_page_ms"], pages["keyset_pages"] = \
        round(t_first * 1000, 2), round(t_last * 1000, 2), depth
    for page_no in (1, 50, 200):
        t = time.perf_counter()
        store.query("SELECT m.id, m.body FROM messages m WHERE m.conversation_id = %s ORDER BY m.created_at DESC, m.id DESC "
                    "OFFSET %s LIMIT 50", (biggest["id"], (page_no - 1) * 50))
        pages[f"offset_page_{page_no}_ms"] = round((time.perf_counter() - t) * 1000, 2)
    reads["pagination"] = pages
    for days in (1, 30, 365):
        rec = Recorder(f"analytics, {days} days")
        for _ in range(3):
            rec.timed(lambda: conv.stats(days=days))
        reads[f"stats_{days}d"] = rec.stop().summary()
    out["reads"] = reads

    # A4 query plans
    r = rows[0]
    ex = conv.open(ChatRef(r["front"], r["external_id"], r["kind"]), SenderRef("telegram", r["external_id"], "R"), r["agent"], "q")
    since = ex.inbound_at - timedelta(days=7)
    year = datetime.now(timezone.utc) - timedelta(days=365)
    from agentco.runtime.conversations import TSQUERY
    plans = {
        "history": explain(store, "SELECT m.direction, m.body FROM messages m LEFT JOIN participants p ON p.id = m.participant_id "
                                  "WHERE m.conversation_id = %s AND m.created_at >= %s AND m.created_at <= %s "
                                  "AND (m.created_at, m.id) < (%s, %s) "
                                  "AND ((m.direction = 'in' AND m.status = 'answered') OR (m.direction = 'out' AND m.status = 'sent')) "
                                  "ORDER BY m.created_at DESC, m.id DESC LIMIT 40",
                           (ex.conversation_id, since, ex.inbound_at, ex.inbound_at, ex.inbound_id)),
        "search_in_conversation": explain(store, "SELECT m.body FROM messages m WHERE m.conversation_id = %s AND m.created_at >= %s "
                                                 f"AND m.status IN ('answered', 'sent') AND m.search @@ {TSQUERY} "
                                                 "ORDER BY m.created_at DESC LIMIT 10", (biggest["id"], year, "narx")),
        "global_search_30d": explain(store, "SELECT m.body FROM messages m WHERE m.created_at >= %s AND m.search @@ "
                                            f"{TSQUERY} ORDER BY m.created_at DESC LIMIT 20",
                                     (datetime.now(timezone.utc) - timedelta(days=30), "sanitariya")),
        "keyset_page": explain(store, "SELECT m.id FROM messages m WHERE m.conversation_id = %s ORDER BY m.created_at DESC, "
                                      "m.id DESC LIMIT 51", (biggest["id"],)),
        "spent_today": explain(store, "SELECT COALESCE(SUM(cost_usd),0) AS s FROM usage WHERE day = %s",
                               (datetime.now().strftime("%Y-%m-%d"),)),
        "close_interrupted": explain(store, "SELECT m.id FROM messages m WHERE m.status = 'received'", ()),
        "finish_run": explain(store, "SELECT COALESCE(SUM(cost_usd),0) FROM usage WHERE run_id = %s", (12345,)),
    }
    out["plans"] = plans

    # A5 retention: the oldest month deleted by timestamp in batches, as the nightly upkeep does, then VACUUM
    with store.connection() as conn:
        first = conn.execute("SELECT min(created_at) AS t FROM messages").fetchone()["t"]
        cutoff = first + timedelta(days=30)
        month_rows = conn.execute("SELECT count(*) AS n FROM messages WHERE created_at < %s", (cutoff,)).fetchone()["n"]
        t = time.perf_counter()
        deleted = _batched(conn, "DELETE FROM messages WHERE id IN (SELECT id FROM messages WHERE created_at < %s LIMIT %s)",
                           cutoff)
        delete_s = time.perf_counter() - t
        t = time.perf_counter()
        conn.execute("VACUUM (ANALYZE) messages")
        vacuum_s = time.perf_counter() - t
    out["retention"] = {"month_rows": month_rows, "deleted": deleted, "batch": BATCH, "delete_s": round(delete_s, 2),
                        "rows_per_second": round(deleted / delete_s) if delete_s else None, "vacuum_s": round(vacuum_s, 2)}

    # A6 the database drops every connection twice while 16 workers write
    stop = threading.Event()

    def killer() -> None:
        for _ in range(2):
            if stop.wait(secs / 3):
                return
            admin = _connect(dsn)
            admin.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = current_database() "
                          "AND pid <> pg_backend_pid() AND backend_type = 'client backend'")
            admin.close()
    t = threading.Thread(target=killer)
    t.start()
    res = hammer("16 workers while every connection is killed twice", 16, secs,
                 lambda rng: question_db_work(store, conv, inbox, rows, rng), dsn)
    stop.set()
    t.join()
    after = Recorder("right after")
    for i in range(50):
        after.timed(lambda: question_db_work(store, conv, inbox, rows, random.Random(i)))
    out["connections_killed"] = {**res, "after": after.stop().summary()}
    store.close()
    return out


# ------------------------------------------------------------------------------------------------ part B: end to end

class Model:
    """Answers after a log-normal delay; one in five questions first calls a tool (two model steps)."""

    def __init__(self, median: float, sigma: float = 0.6, scale: float = 1.0):
        self.mu, self.sigma, self.scale = math.log(median), sigma, scale
        self.lock, self.calls = threading.Lock(), 0

    def complete(self, model, tier, system, messages, tools, web=False):
        from agentco.runtime.llm import LLMReply
        with self.lock:
            self.calls += 1
            rng = random.Random(self.calls)
        time.sleep(min(30.0, rng.lognormvariate(self.mu, self.sigma)) * self.scale)
        usage = {"input_tokens": 1500 + 40 * len(messages), "output_tokens": 180}
        tool_turn = isinstance(messages[-1]["content"], list) and any(b.get("type") == "tool_result" for b in messages[-1]["content"])
        if not tool_turn and rng.random() < 0.2 and any(t["name"] == "search_history" for t in tools):
            return LLMReply([{"type": "tool_use", "id": f"c{rng.random()}", "name": "search_history",
                              "input": {"words": "burger"}}], "tool_use", usage, model)
        return LLMReply([{"type": "text", "text": sentence(rng, 40)}], "end_turn", usage, model)


def company(dsn: str, people: int, model: Model, via: Optional[str] = None):
    """A fast-food company from the marketplace, with `people` members who may ask everyone; its store reaches the
    database through `via` (a LatencyProxy) when given, migrated directly first."""
    import yaml
    from agentco.bundle import client_org
    from agentco.catalog import load_catalog
    from agentco.onboard import finalize
    from agentco.resolver import resolve
    from agentco.runtime.api import CompanyAPI
    from agentco.runtime.engine import Engine
    from agentco.schema import CompanyConfig
    from agentco.runtime.store import new_schema
    cat = load_catalog(ROOT / "marketplace")
    cfg, _, _ = finalize({"company": {"name": "Load Burger", "industry_pack": "fast-food"}}, cat)
    cfg["people"] = [{"name": "Owner", "telegram_id": 1, "owner": True}] + \
                    [{"name": f"Member {i}", "telegram_id": 1000 + i, "can_ask": "*"} for i in range(people)]
    cfg["fronts"] = {"app": {"type": "api", "entry": "leadership.coo", "reach": ["*"], "acts_for": ["*"], "port": 8399,
                             "concurrency": 4}}
    cfg["llm"] = {**cfg.get("llm", {}), "daily_budget_usd": 1_000_000}
    folder = Path(tempfile.mkdtemp(prefix="agentco-load-"))
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    plan = resolve(cat, CompanyConfig(**cfg))
    org = json.loads(json.dumps(client_org(plan), default=str))
    schema = new_schema(dsn)
    if via:
        Store(dsn, schema=schema, pool_max=1).close()
    store = Store(via or dsn, schema=schema, pool_max=int(os.environ.get("DATABASE_POOL_MAX") or 10))
    engine = Engine(org, model, store, packages_path=[])
    return CompanyAPI(engine, folder, owner_chat="1"), engine


def telegram(api, engine, workers: int, telegram_ms: float = 50):
    from agentco.runtime.telegram import TelegramGateway
    TelegramGateway.WORKERS = workers
    gw = TelegramGateway(engine, "token", owner_chat="1", api=api)
    gw.me = {"username": "load_bot"}
    answered: Dict[str, List[float]] = {}
    lock = threading.Lock()

    def call(method, **p):
        time.sleep(telegram_ms / 1000)
        if method == "sendMessage" and p.get("text") != "⏳":
            with lock:
                answered.setdefault(str(p["chat_id"]), []).append(time.perf_counter())
        return {"message_id": 1}
    gw.call = call
    return gw, answered


def tg_update(n: int, tid: int, text: str) -> Dict[str, Any]:
    return {"update_id": n, "message": {"message_id": n, "chat": {"id": tid, "type": "private"},
                                        "from": {"id": tid, "first_name": f"M{tid}"}, "text": text}}


def round_trips(proxy: Optional[LatencyProxy], turns0: int, answers: int) -> Dict[str, Any]:
    if proxy is None:
        return {}
    return {"latency_ms": proxy.ms, "round_trips_per_answer": round((proxy.turns - turns0) / max(1, answers), 1)}


def telegram_burst(dsn: str, workers: int, people: int, per_person: int, scale: float,
                   proxy: Optional[LatencyProxy] = None) -> Dict[str, Any]:
    model = Model(2.5, scale=scale)
    api, engine = company(dsn, people, model, via=proxy and proxy.dsn)
    gw, answered = telegram(api, engine, workers)
    updates, sent_at = [], {}
    n = 0
    for k in range(per_person):
        for i in range(people):
            n += 1
            updates.append(tg_update(n, 1000 + i, f"savol {k}: {sentence(RNG, 8)}"))
    rec = Recorder(f"Telegram burst: {len(updates)} messages, {workers} workers")
    turns0 = proxy.turns if proxy else 0
    t0 = time.perf_counter()
    with Sampler(dsn) as sampler:
        gw.handle_updates(updates, wait=True)
    for i in range(people):
        for t in answered.get(str(1000 + i), []):
            rec.ok(t - t0)                              # time to answer, counted from the moment the burst arrived
    missing = len(updates) - len(rec.samples)
    for _ in range(missing):
        rec.fail(RuntimeError("no answer"))
    trips = round_trips(proxy, turns0, len(rec.samples))
    result = {**rec.stop().summary(), "workers": workers, "model_calls": model.calls, **sampler.result, **trips,
              "messages_stored": engine.store.query("SELECT count(*) AS n FROM messages")[0]["n"]}
    engine.store.close()
    return result


def telegram_steady(dsn: str, workers: int, rate: float, seconds: float, scale: float,
                    proxy: Optional[LatencyProxy] = None) -> Dict[str, Any]:
    """Poisson arrivals at `rate` messages a second from 300 people."""
    model = Model(2.5, scale=scale)
    api, engine = company(dsn, 300, model, via=proxy and proxy.dsn)
    gw, answered = telegram(api, engine, workers)
    sent: Dict[str, List[float]] = {}
    rng = random.Random(7)
    rec = Recorder(f"Telegram steady: {rate}/s for {seconds:.0f} s, {workers} workers")
    turns0 = proxy.turns if proxy else 0
    n, t_end = 0, time.perf_counter() + seconds
    with Sampler(dsn) as sampler:
        while time.perf_counter() < t_end:
            time.sleep(rng.expovariate(rate))
            n += 1
            tid = 1000 + rng.randrange(300)
            sent.setdefault(str(tid), []).append(time.perf_counter())
            gw.handle_updates([tg_update(n, tid, sentence(rng, 8))])
        deadline = time.perf_counter() + 120
        while sum(len(v) for v in answered.values()) < n and time.perf_counter() < deadline:
            time.sleep(0.2)
    for chat, times in sent.items():
        got = answered.get(chat, [])
        for i, t in enumerate(times):
            if i < len(got):
                rec.ok(got[i] - t)
            else:
                rec.fail(RuntimeError("no answer"))
    trips = round_trips(proxy, turns0, len(rec.samples))
    result = {**rec.stop().summary(), "arrivals": n, "workers": workers, **sampler.result, **trips}
    engine.store.close()
    return result


def http_burst(dsn: str, concurrency: int, clients: int, scale: float) -> Dict[str, Any]:
    import httpx
    from agentco.runtime.http_api import HttpFront
    model = Model(2.5, scale=scale)
    api, engine = company(dsn, 50, model)
    api.fronts["app"]["port"] = 0
    key = "L" * 32
    front = HttpFront(api, "app", key, concurrency=concurrency).start()
    rec = Recorder(f"HTTP API burst: {clients} clients, concurrency {concurrency}")
    busy = [0]
    lock = threading.Lock()

    def client(i: int) -> None:
        with httpx.Client(base_url=front.url, headers={"Authorization": f"Bearer {key}"}, timeout=120) as c:
            t0 = time.perf_counter()
            while True:
                r = c.post("/v1/ask", json={"text": f"savol {i}", "user": f"Member {i % 50}", "conversation": f"c{i}"},
                           headers={"Idempotency-Key": f"load-{i}-{concurrency}-{os.getpid()}"})
                if r.status_code == 429:
                    with lock:
                        busy[0] += 1
                    time.sleep(0.25)
                    continue
                if r.status_code == 200:
                    rec.ok(time.perf_counter() - t0)
                else:
                    rec.fail(RuntimeError(f"HTTP {r.status_code}"))
                return
    try:
        with Sampler(dsn) as sampler, ThreadPoolExecutor(max_workers=clients) as pool:
            list(pool.map(client, range(clients)))
    finally:
        front.stop()
    result = {**rec.stop().summary(), "busy_answers_429": busy[0], "concurrency": concurrency, **sampler.result}
    engine.store.close()
    return result


def part_b(dsn: str, quick: bool, scale: float) -> Dict[str, Any]:
    out: Dict[str, Any] = {"model": "log-normal, median 2.5 s, sigma 0.6 (p95 ≈ 6.7 s)" + (f", time × {scale}" if scale != 1 else "")}
    people = 40 if quick else 150
    out["telegram_burst"] = [telegram_burst(dsn, w, people, 2, scale) for w in ((6, 32) if quick else (6, 16, 32, 64))]
    out["telegram_steady"] = [telegram_steady(dsn, 16, rate, 15 if quick else 60, scale) for rate in ((2,) if quick else (1, 3, 6))]
    out["http_burst"] = [http_burst(dsn, c, 40 if quick else 100, scale) for c in ((4, 16) if quick else (4, 16, 32))]
    return out


def part_c(dsn: str, latencies: List[float], quick: bool, scale: float) -> Dict[str, Any]:
    """The database on another server: the same Telegram questions through a link that adds each round trip's time."""
    out: Dict[str, Any] = {"model": "log-normal, median 2.5 s, sigma 0.6" + (f", time × {scale}" if scale != 1 else ""),
                           "runs": []}
    for ms in latencies:
        proxy = LatencyProxy(dsn, ms).start()
        try:
            print(f"  {ms} ms …", flush=True)
            out["runs"].append({"steady": telegram_steady(dsn, 16, 2, 15 if quick else 60, scale, proxy=proxy),
                                "burst": telegram_burst(dsn, 16, 40 if quick else 150, 2, scale, proxy=proxy)})
        finally:
            proxy.stop()
    return out


# ------------------------------------------------------------------------------------------------ report

def report(results: Dict[str, Any]) -> str:
    lines = [f"# Load test, {results['started']}", "", f"Machine: {results['machine']}", ""]

    def row(r: Dict[str, Any], extra: str = "") -> str:
        return (f"| {r['name']} | {r['ok']} | {r.get('per_second')} | {r.get('p50_ms')} | {r.get('p95_ms')} | {r.get('p99_ms')} | "
                f"{r.get('max_ms')} | {r['error_rate']:.2%} | {extra} |")
    head = "| scenario | ok | per s | p50 ms | p95 ms | p99 ms | max ms | errors | notes |\n|---|---|---|---|---|---|---|---|---|"
    if "seed" in results:
        s = results["seed"]
        lines += ["## Data", "", f"{s['messages']:,} messages ({s['questions']:,} questions), {s['conversations']:,} conversations, "
                  f"{s['chats']:,} chats, {s['participants']:,} participants, {s['runs']:,} runs; database {s['database_mb']:,} MB "
                  f"(messages {s['messages_mb']:,} MB); seeded in {s['seconds_total']} s.", ""]
    a = results.get("database")
    if a:
        lines += ["## Database", "", head]
        for r in a["write_path"] + [a["write_path_pool_32"]]:
            lines.append(row(r, f"cpu {r['cpu_percent_of_one_core']}%, db conns {r['db_connections_max']}, "
                                f"commits/s {r['db']['commits_per_second']}, hit {r['db']['cache_hit_ratio']}"))
        lines.append(row(a["burst"], f"db conns {a['burst']['db_connections_max']}"))
        k = a["connections_killed"]
        lines.append(row(k, f"after: {k['after']['ok']} ok, {k['after']['errors']} errors"))
        for name, r in a["reads"].items():
            if name == "pagination":
                continue
            lines.append(row(r))
        lines += ["", "Pagination of the busiest conversation: " + ", ".join(f"{k} {v}" for k, v in a["reads"]["pagination"].items()), "",
                  "Retention: " + json.dumps(a["retention"], ensure_ascii=False), "", "### Query plans", ""]
        for name, p in a["plans"].items():
            lines.append(f"- **{name}**: {p['ms']} ms, indexes {', '.join(p['indexes']) or 'none'}, "
                         f"seq scans on messages {p['seq_scans_on_messages']}")
    b = results.get("end_to_end")
    if b:
        lines += ["", "## End to end (" + b["model"] + ")", "", head]
        for r in b["telegram_burst"] + b["telegram_steady"]:
            lines.append(row(r, f"cpu {r['cpu_percent_of_one_core']}%, rss {r['rss_mb_max']} MB, db conns {r['db_connections_max']}"))
        for r in b["http_burst"]:
            lines.append(row(r, f"429 answers {r['busy_answers_429']}, db conns {r['db_connections_max']}"))
    c = results.get("remote_database")
    if c:
        lines += ["", "## The database on another server (" + c["model"] + ")", "", head]
        for run in c["runs"]:
            for r in (run["steady"], run["burst"]):
                lines.append(row(r, f"+{r['latency_ms']} ms a round trip, {r['round_trips_per_answer']} round trips "
                                    f"an answer, db conns {r['db_connections_max']}"))
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--messages", type=int, default=5_000_000)
    p.add_argument("--quick", action="store_true", help="shorter scenarios")
    p.add_argument("--only", choices=("db", "e2e", "remote"), help="remote: the database on another server only")
    p.add_argument("--latency-ms", default="0,5,20,50", help="remote: the round-trip times to add, comma separated")
    p.add_argument("--reuse", action="store_true", help="keep the data seeded last time")
    p.add_argument("--time-scale", type=float, default=1.0, help="multiply model delays (e.g. 0.1 for a fast run)")
    p.add_argument("--out", default=str(ROOT / "loadtest-results.json"))
    args = p.parse_args()
    keys = Path(tempfile.mkdtemp(prefix="agentco-load-keys-")) / "none.txt"      # licenses off, as in the tests
    os.environ["AGENTCO_LICENSE_KEYS"], os.environ["AGENTCO_VENDOR_DIR"] = str(keys), str(keys.parent)
    import platform
    results: Dict[str, Any] = {"started": datetime.now().isoformat(timespec="seconds"),
                               "machine": f"{platform.machine()} · {os.cpu_count()} cores · Python {platform.python_version()} · "
                                          f"{_pg_version()}"}
    dsn = database(fresh=not args.reuse and args.only not in ("e2e", "remote"))
    if args.only == "remote":
        print("the database on another server …", flush=True)
        results["remote_database"] = part_c(dsn, [float(x) for x in args.latency_ms.split(",")], args.quick,
                                            args.time_scale)
    elif args.only != "e2e":
        if not args.reuse:
            print(f"seeding {args.messages:,} messages …", flush=True)
            results["seed"] = seed(dsn, args.messages)
            print(json.dumps(results["seed"]), flush=True)
        print("database scenarios …", flush=True)
        results["database"] = part_a(dsn, args.quick)
    if args.only not in ("db", "remote"):
        print("end-to-end scenarios …", flush=True)
        results["end_to_end"] = part_b(dsn, args.quick, args.time_scale)
    Path(args.out).write_text(json.dumps(results, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(report(results))
    print(f"\nresults: {args.out}")


def _pg_version() -> str:
    conn = _connect(ADMIN_URL)
    try:
        return "PostgreSQL " + conn.execute("SHOW server_version").fetchone()["server_version"].split()[0] + \
               ", shared_buffers " + conn.execute("SHOW shared_buffers").fetchone()["shared_buffers"]
    finally:
        conn.close()


if __name__ == "__main__":
    main()
