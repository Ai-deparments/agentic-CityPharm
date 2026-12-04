"""The `pulse` app (docs/business-home.md): every collected reading is kept (the page compares with the kept history),
a failed collection keeps the last good value, and each web account has its own layout of the page."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from agentco.apps.accounts.services import Auth
from agentco.apps.pulse.models import PulseLayout, PulseReading
from test_auth import GOOD
from test_permissions import company

T0 = datetime(2026, 10, 17, 9, 0, tzinfo=timezone(timedelta(hours=5)))


def readings(engine):
    return engine.store.manager(PulseReading)


def test_readings_are_kept_and_the_latest_good_value_survives_an_error(tmp_path):
    api, engine, _ = company(tmp_path)
    with engine.store.using():
        r = readings(engine)
        r.record("pos.sales_today", T0, value={"UZS": 100.0}, breakdown=[{"label": "A", "value": {"UZS": 100.0}}])
        r.record("pos.sales_today", T0 + timedelta(minutes=5), error="TimeoutError")
        r.record("bank.cash", T0, value={"UZS": 5.0})
        latest = r.latest(["pos.sales_today", "bank.cash", "nothing.yet"])
    sales = latest["pos.sales_today"]
    assert sales["error"] == "TimeoutError" and sales["value"] is None
    assert sales["last_good"]["value"] == {"UZS": 100.0} and sales["last_good"]["at"] == T0
    assert latest["bank.cash"]["value"] == {"UZS": 5.0} and "nothing.yet" not in latest


def test_the_nearest_reading_is_found_only_within_its_window(tmp_path):
    api, engine, _ = company(tmp_path)
    with engine.store.using():
        r = readings(engine)
        r.record("pos.sales_today", T0, value={"UZS": 100.0})
        r.record("pos.sales_today", T0 + timedelta(minutes=30), value={"UZS": 150.0})
        assert r.nearest("pos.sales_today", T0 + timedelta(minutes=4), timedelta(minutes=10))["value"] == {"UZS": 100.0}
        assert r.nearest("pos.sales_today", T0 + timedelta(minutes=15), timedelta(minutes=10)) is None
        r.record("pos.sales_today", T0 + timedelta(minutes=31), error="down")        # errors are never a comparison
        assert r.nearest("pos.sales_today", T0 + timedelta(minutes=31), timedelta(minutes=2))["value"] == {"UZS": 150.0}
        r.record("pos.sales_today", T0, value={"UZS": 900.0}, close_of=T0.date() - timedelta(days=1))
        assert [c["value"] for c in r.closes("pos.sales_today", T0.date() - timedelta(days=7))] == [{"UZS": 900.0}]
        assert r.purge(T0 + timedelta(minutes=10)) == 2


def test_a_layout_is_one_per_account(tmp_path):
    api, engine, _ = company(tmp_path)
    user = Auth(engine.store).accounts.create("egasi", GOOD, roles=["owner"])
    with engine.store.using():
        layouts = engine.store.manager(PulseLayout)
        assert layouts.of(user["id"]) is None
        layouts.save(user["id"], [{"id": "bank.cash", "hidden": True}])
        layouts.save(user["id"], [{"id": "pos.sales_today", "hidden": False}])
        assert layouts.of(user["id"]) == [{"id": "pos.sales_today", "hidden": False}]
        assert layouts.count() == 1


def test_admin_and_viewer_roles_get_business_view(tmp_path):
    api, engine, _ = company(tmp_path)
    rows = engine.store.query("SELECT r.key FROM web_role_permissions p JOIN web_roles r ON r.id = p.role_id "
                              "WHERE p.permission = 'business.view' ORDER BY r.key")
    assert [r["key"] for r in rows] == ["admin", "viewer"]
