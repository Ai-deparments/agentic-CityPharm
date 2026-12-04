"""The runtime collects the owner's page (agentco/pulse/collect.py): contract questions called without the model, only
for systems connected for real, each block at its own interval, failures kept as failures, yesterday's close once."""

from __future__ import annotations

import time
from datetime import datetime, timedelta

from agentco.apps.pulse.models import PulseReading
from agentco.pulse.collect import active_blocks, collect_pulse
from test_permissions import company

NOW = datetime(2026, 10, 17, 9, 0)


def connect(engine, cap, **tools):
    """`cap` connected for real, answering with these functions."""
    engine.org["connectors"].setdefault(cap, {"capability": cap, "connector": f"fake-{cap}"})["mode"] = "real"
    engine.connector_tools[cap] = dict(tools)


def kept(engine, block=None):
    with engine.store.using():
        rows = engine.store.manager(PulseReading).order_by("at", "id").values("block", "at", "value", "error", "close_of")
        return [r for r in rows if block is None or r["block"] == block]


def sales(calls, amount=100):
    def sales_summary(date_from=None, date_to=None, branch_id=None):
        calls.append((date_from, date_to))
        return {"date_from": date_from, "date_to": date_to,
                "branches": [{"branch_id": "1", "branch": "Chilonzor", "revenue": {"UZS": amount}}]}
    return sales_summary


def test_only_real_systems_are_collected_and_demo_answers_never_kept(tmp_path):
    api, engine, _ = company(tmp_path)
    for c in engine.org["connectors"].values():
        c["mode"] = "mock"
    assert not [b for cap, b in active_blocks(engine.org) if not b.id.startswith("platform.")]
    engine.org["connectors"]["pos"]["mode"] = "real"
    engine.connector_tools["pos"] = {"sales_summary": lambda **a: {"branches": [], "demo": True}}
    assert [b.id for cap, b in active_blocks(engine.org) if cap == "pos"] == ["pos.sales_today"]
    collect_pulse(engine, NOW)
    assert kept(engine, "pos.sales_today") == []                                      # a demo answer is never a value


def test_each_block_runs_at_its_own_interval_once_per_slot(tmp_path):
    api, engine, _ = company(tmp_path)
    calls = []
    connect(engine, "pos", sales_summary=sales(calls))
    assert "pulse:" in collect_pulse(engine, NOW)
    collect_pulse(engine, NOW + timedelta(seconds=30))                                # the same 5-minute slot
    collect_pulse(engine, NOW + timedelta(minutes=5))
    today = [c for c in calls if c == ("2026-10-17", "2026-10-17")]
    assert len(today) == 2
    assert [r["value"] for r in kept(engine, "pos.sales_today") if r["close_of"] is None] == [{"UZS": 100.0}] * 2


def test_a_failing_system_records_the_error_and_keeps_the_last_good_value(tmp_path):
    api, engine, _ = company(tmp_path)
    calls = []
    connect(engine, "pos", sales_summary=sales(calls))
    collect_pulse(engine, NOW)

    def broken(**a):
        raise TimeoutError("api.example.uz key=SECRET")
    engine.connector_tools["pos"]["sales_summary"] = broken
    collect_pulse(engine, NOW + timedelta(minutes=5))
    engine.connector_tools["pos"]["sales_summary"] = lambda **a: {"error": "BILLZ answered 503", "unavailable": True}
    collect_pulse(engine, NOW + timedelta(minutes=10))
    rows = [r for r in kept(engine, "pos.sales_today") if r["close_of"] is None]
    assert [r["error"] for r in rows] == [None, "TimeoutError", "unavailable"]       # never the message (a key may be in it)
    audit = [r for r in engine.store.audit_rows(50) if r["kind"] == "pulse_error"]
    assert audit and "SECRET" not in str(audit)


def test_yesterdays_close_is_recorded_once_after_midnight(tmp_path):
    api, engine, _ = company(tmp_path)
    calls = []
    connect(engine, "pos", sales_summary=sales(calls, amount=900))
    collect_pulse(engine, NOW)
    collect_pulse(engine, NOW + timedelta(minutes=5))
    closes = [r for r in kept(engine, "pos.sales_today") if r["close_of"] is not None]
    assert [(str(r["close_of"]), r["value"]) for r in closes] == [("2026-10-16", {"UZS": 900.0})]
    assert ("2026-10-16", "2026-10-16") in calls


def test_stock_running_out_uses_seven_days_of_recent_sales(tmp_path):
    api, engine, _ = company(tmp_path)
    connect(engine, "stock", stock_levels=lambda **a: {"as_of": "x", "rows": [
        {"branch_id": "1", "product": "Lavash", "sellable": 20},        # 30 sold a day → under a day left
        {"branch_id": "1", "product": "Cola", "sellable": 900},         # 3 a day → plenty
        {"branch_id": "1", "product": "Old hat", "sellable": 4},        # never sold → not "running out"
        {"branch_id": "1", "product": "Unknown", "sellable": None}]})
    connect(engine, "pos", sales_summary=sales([]), product_sales=lambda **a: {"rows": [
        {"name": "Lavash", "units": 900}, {"name": "Cola", "units": 90}, {"name": "Unknown", "units": 50}]})
    collect_pulse(engine, NOW)
    row = kept(engine, "stock.running_out")[-1]
    assert row["value"] == 1.0
    with engine.store.using():
        latest = engine.store.manager(PulseReading).latest(["stock.running_out"])["stock.running_out"]
    assert [b["label"] for b in latest["breakdown"]] == ["Lavash"]


def test_platform_blocks_count_old_approvals_and_unverified_answers(tmp_path):
    api, engine, _ = company(tmp_path)
    old = engine.store.create_approval("hr.head", "owner", "pay supplier", 1000, "monthly")
    engine.store.create_approval("hr.head", "owner", "new one", 0, "")
    engine.store.execute("UPDATE approvals SET ts = %s WHERE id = %s", (time.time() - 2 * 86400, old))
    collect_pulse(engine, NOW)
    waiting = kept(engine, "platform.approvals_waiting")[-1]
    assert waiting["value"] == 1.0
    assert kept(engine, "platform.unverified_answers")[-1]["value"] == 0.0
    assert kept(engine, "platform.ai_cost_today")[-1]["value"] == {"USD": 0.0}


def test_collection_has_its_own_beat_stops_with_the_license_and_upkeep_forgets_readings_after_400_days(tmp_path):
    from agentco.pulse.collect import pulse_tick
    from agentco.runtime.scheduler import daily_maintenance, run_due
    api, engine, _ = company(tmp_path)
    connect(engine, "pos", sales_summary=sales([]))
    list(run_due(engine, NOW, agents=False))
    assert not kept(engine, "pos.sales_today")                   # the scheduler's loop never waits on outside systems
    pulse_tick(engine, NOW)
    assert kept(engine, "pos.sales_today")

    class Ended:
        def stopped(self, day):
            return True
    engine.license = Ended()
    pulse_tick(engine, NOW + timedelta(minutes=5))
    assert len([r for r in kept(engine, "pos.sales_today") if r["close_of"] is None]) == 1
    with engine.store.using():
        engine.store.manager(PulseReading).record("bank.cash", datetime(2025, 9, 1, 9, 0).astimezone(), value=1.0)
    said = daily_maintenance(engine, datetime(2026, 10, 18, 4, 30))
    assert "pulse readings 1" in (said or "") and not kept(engine, "bank.cash")


def test_a_failed_close_leaves_todays_value_fresh_and_is_tried_again(tmp_path):
    from agentco.pulse.collect import Unavailable
    api, engine, _ = company(tmp_path)
    calls = []
    good = sales(calls, amount=500)

    def flaky(date_from=None, date_to=None, branch_id=None):
        if date_from == "2026-10-16" and len([c for c in calls if c[0] == "2026-10-16"]) == 0:
            calls.append((date_from, date_to))
            raise Unavailable("unavailable")
        return good(date_from=date_from, date_to=date_to)
    connect(engine, "pos", sales_summary=flaky)
    collect_pulse(engine, NOW)
    with engine.store.using():
        latest = engine.store.manager(PulseReading).latest(["pos.sales_today"])["pos.sales_today"]
    assert latest["error"] is None and latest["value"] == {"UZS": 500.0}
    collect_pulse(engine, NOW + timedelta(minutes=5))
    assert [str(r["close_of"]) for r in kept(engine, "pos.sales_today") if r["close_of"]] == ["2026-10-16"]


def test_a_close_without_a_date_question_is_yesterdays_last_reading(tmp_path):
    api, engine, _ = company(tmp_path)
    from agentco.pulse.collect import aware
    for hour, amount in ((12, 1200.0), (23, 2300.0)):
        with engine.store.using():
            engine.store.manager(PulseReading).record("bank.cash", aware(datetime(2026, 10, 16, hour, 0)), value={"UZS": amount})
    connect(engine, "bank", balances=lambda **a: {"as_of": "x", "accounts": [{"account": "1", "currency": "UZS", "balance": 99}]})
    collect_pulse(engine, NOW)
    closes = [r for r in kept(engine, "bank.cash") if r["close_of"]]
    assert [(str(r["close_of"]), r["value"]) for r in closes] == [("2026-10-16", {"UZS": 2300.0})]


def test_one_collection_asks_each_question_once_and_stock_reads_enough_products(tmp_path):
    api, engine, _ = company(tmp_path)
    asked = []

    def day(**a):
        asked.append(a)
        return {"date": a.get("date"), "people": [{"employee": "Lola", "status": "late", "check_out": None, "late_minutes": 9}],
                "summary": {"present": 0, "late": 1, "absent": 0}}
    connect(engine, "attendance", attendance_day=day)
    sold = []
    connect(engine, "stock", stock_levels=lambda **a: {"rows": [{"product": "Lavash", "sellable": 1}], "truncated": True})
    connect(engine, "pos", sales_summary=sales([]),
            product_sales=lambda **a: sold.append(a) or {"rows": [{"name": "Lavash", "units": 300}]})
    collect_pulse(engine, NOW)
    assert len(asked) == 1                                       # at_work and late share one answer
    assert sold[0]["limit"] == 500
    with engine.store.using():
        latest = engine.store.manager(PulseReading).latest(["stock.running_out"])["stock.running_out"]
    assert latest["breakdown"][-1] == {"label": "…", "value": None}           # the system's list was cut: said


def test_notes_in_memory_are_forgotten_after_their_retention(tmp_path):
    from agentco.apps.operations.models import Memory
    from agentco.runtime.scheduler import daily_maintenance
    api, engine, _ = company(tmp_path)
    old = engine.store.remember("bi.bi", "bi", "eski gap")
    engine.store.remember("bi.bi", "bi", "yangi gap")
    with engine.store.using():
        engine.store.manager(Memory).filter(id=old).update(ts=time.time() - 91 * 86400)
    said = daily_maintenance(engine, datetime(2026, 10, 18, 4, 30))
    assert "memory 1" in (said or "")
    assert [n["text"] for n in engine.store.recall("gap")] == ["yangi gap"]
    engine.org["retention"] = {"memory": 0}                          # 0: kept for ever
    with engine.store.using():
        engine.store.manager(Memory).update(ts=time.time() - 400 * 86400)
    daily_maintenance(engine, datetime(2026, 10, 19, 4, 30))
    assert [n["text"] for n in engine.store.recall("gap")] == ["yangi gap"]
