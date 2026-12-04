"""The load test harness (scripts/loadtest.py) keeps working: a tiny seed, one question's database work, a plan."""

from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def test_the_load_test_harness_seeds_and_measures():
    import loadtest
    from agentco.runtime.conversations import Conversations, Inbox
    from agentco.runtime.store import Store, new_schema
    dsn = Store().dsn
    schema = new_schema(dsn)
    seeded = loadtest.seed(dsn, 2000, months=2, schema=schema)
    assert seeded["messages"] > 1800 and seeded["conversations"] > 0
    store = Store(dsn, schema=schema)
    conv, inbox = Conversations(store), Inbox(store)
    rows = loadtest.sample_conversations(store, 20)
    for i in range(5):
        loadtest.question_db_work(store, conv, inbox, rows, random.Random(i))
    assert store.query("SELECT count(*) AS n FROM inbox WHERE front = 'load' AND status = 'done'")[0]["n"] == 5
    plan = loadtest.explain(store, "SELECT count(*) FROM messages WHERE created_at > now() - interval '1 day'", ())
    assert plan["ms"] >= 0 and "Aggregate" in plan["plan"]
    rec = loadtest.Recorder("x")
    rec.ok(0.01)
    rec.fail(RuntimeError("y"))
    assert rec.stop().summary()["error_rate"] == 0.5
    store.close()


def test_the_latency_proxy_adds_its_time_to_every_round_trip_and_counts_them():
    import time
    import loadtest
    from agentco.runtime.store import Store, _connect
    proxy = loadtest.LatencyProxy(Store().dsn, 40).start()
    try:
        conn = _connect(proxy.dsn)
        turns0, t0 = proxy.turns, time.perf_counter()
        for _ in range(5):
            assert conn.execute("SELECT 1 AS one").fetchone()["one"] == 1
        elapsed, turns = time.perf_counter() - t0, proxy.turns - turns0
        conn.close()
    finally:
        proxy.stop()
    assert turns == 5
    assert elapsed >= 5 * 0.040
