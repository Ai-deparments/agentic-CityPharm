"""The owner's business page over HTTP (agentco/apps/pages/views/business.py, docs/business-home.md): business.view
opens it; it reads only the kept readings (never an outside system); each account keeps its own layout, audited; the
home address opens for monitor-only accounts too, on the conversations."""

from __future__ import annotations

from datetime import datetime, timedelta

from agentco.apps.accounts.services import Auth
from agentco.apps.pulse.models import PulseReading
from agentco.pulse.collect import aware
from agentco.runtime import clock
from test_auth import GOOD, Browser, site  # noqa: F401 (a fixture)


def signed_in(server, engine, name, role):
    Auth(engine.store).accounts.create(name, GOOD, roles=[role])
    b = Browser(server)
    assert b.call("POST", "/api/auth/login", {"login": name, "password": GOOD})[0] == 200
    return b


def real_pos(engine):
    engine.org["connectors"]["pos"]["mode"] = "real"

    def never(**a):
        raise AssertionError("the page called a system")
    engine.connector_tools["pos"] = {"sales_summary": never}


def keep(engine, block, value, minutes_ago=0, **extra):
    at = aware(clock.company_now()) - timedelta(minutes=minutes_ago)
    with engine.store.using():
        engine.store.manager(PulseReading).record(block, at, value=value, **extra)


def test_the_business_page_needs_business_view(site):  # noqa: F811
    server, engine, _ = site
    owner = signed_in(server, engine, "egasi", "owner")
    assert owner.call("GET", "/api/business?lang=en")[0] == 200
    viewer = signed_in(server, engine, "kuzatuvchi", "viewer")
    assert viewer.call("GET", "/api/business?lang=en")[0] == 200
    engine.store.execute("DELETE FROM web_role_permissions WHERE permission = 'business.view'")
    assert viewer.call("GET", "/api/business?lang=en")[0] == 403
    assert viewer.call("GET", "/api/business/block?id=pos.sales_today")[0] == 403


def test_home_opens_with_either_the_business_page_or_the_conversations(site):  # noqa: F811
    server, engine, _ = site
    viewer = signed_in(server, engine, "kuzatuvchi", "viewer")
    engine.store.execute("DELETE FROM web_role_permissions WHERE permission = 'monitor.view'")
    assert viewer.call("GET", "/")[0] == 200                                   # the business page alone opens home
    engine.store.execute("DELETE FROM web_role_permissions WHERE permission = 'business.view'")
    assert viewer.call("GET", "/")[0] == 302                                   # neither: refused
    engine.store.execute("INSERT INTO web_role_permissions (role_id, permission) "
                         "SELECT id, 'monitor.view' FROM web_roles WHERE key = 'viewer'")
    assert viewer.call("GET", "/")[0] == 200                                   # the conversations alone, as before


def test_the_overview_and_a_block_come_from_kept_readings(site):  # noqa: F811
    server, engine, _ = site
    real_pos(engine)
    keep(engine, "pos.sales_today", {"UZS": 150.0, "USD": 20.0},
         breakdown=[{"label": "Chilonzor", "value": {"UZS": 150.0}}])
    keep(engine, "pos.sales_today", {"UZS": 100.0}, minutes_ago=7 * 24 * 60 + 3)
    owner = signed_in(server, engine, "egasi", "owner")
    status, page, _ = owner.call("GET", "/api/business?lang=en")
    assert status == 200 and page["empty"] is False
    card = page["top"][0]
    assert (card["id"], card["main"], card["currency"], card["others"]) == ("pos.sales_today", 150.0, "UZS", {"USD": 20.0})
    assert card["compare"]["state"] == "up" and card["compare"]["pct"] == 50.0
    status, detail, _ = owner.call("GET", "/api/business/block?id=pos.sales_today&lang=en")
    assert status == 200 and detail["card"]["id"] == "pos.sales_today"
    assert detail["breakdown"] == [{"label": "Chilonzor", "value": {"UZS": 150.0}}]
    assert [round(p["value"]) for p in detail["today"]][-1] == 150 and detail["source"]
    assert owner.call("GET", "/api/business/block?id=nothing.here")[0] == 404


def test_a_layout_accepts_only_offered_blocks_and_is_audited(site):  # noqa: F811
    server, engine, _ = site
    real_pos(engine)
    keep(engine, "pos.sales_today", {"UZS": 150.0})
    owner = signed_in(server, engine, "egasi", "owner")
    bad = owner.call("POST", "/api/business/layout", {"blocks": [{"id": "secret.block", "hidden": False}]})
    assert bad[0] == 400
    assert owner.call("POST", "/api/business/layout", {"blocks": [{"id": "pos.sales_today", "hidden": True}]},
                      csrf=False)[0] == 403
    status, page, _ = owner.call("POST", "/api/business/layout", {"blocks": [{"id": "pos.sales_today", "hidden": True}]})
    assert status == 200 and page["top"] == []
    assert [r for r in engine.store.audit_rows(20) if r["kind"] == "business.layout"]
    other = signed_in(server, engine, "admin", "admin")
    assert other.call("GET", "/api/business?lang=en")[1]["top"][0]["id"] == "pos.sales_today"   # their own layout


def test_the_stream_says_when_a_new_reading_arrives(site):  # noqa: F811
    server, engine, _ = site
    from agentco.apps.core.site import current
    real_pos(engine)
    business = current().business
    before = business.newest()
    keep(engine, "pos.sales_today", {"UZS": 1.0})
    assert business.newest() != before and business.newest() is not None


def test_a_business_only_account_reads_the_pages_labels_but_not_the_conversations(site):  # noqa: F811
    server, engine, _ = site
    viewer = signed_in(server, engine, "kuzatuvchi", "viewer")
    engine.store.execute("DELETE FROM web_role_permissions WHERE permission = 'monitor.view'")
    assert viewer.call("GET", "/api/monitor/meta")[0] == 200
    assert viewer.call("GET", "/api/monitor/feed")[0] == 403
    assert viewer.call("GET", "/api/monitor/stream")[0] == 403
    engine.store.execute("DELETE FROM web_role_permissions WHERE permission = 'business.view'")
    assert viewer.call("GET", "/api/monitor/meta")[0] == 403


def test_an_account_that_must_change_its_password_reads_nothing_first(site):  # noqa: F811
    server, engine, _ = site
    Auth(engine.store).accounts.create("yangi", GOOD, roles=["viewer"], temporary=True)
    b = Browser(server)
    assert b.call("POST", "/api/auth/login", {"login": "yangi", "password": GOOD})[0] == 200
    assert b.call("GET", "/api/monitor/meta")[0] == 403
    assert b.call("GET", "/api/business?lang=en")[0] == 403
