"""The HR Settings areas that are the company's own state (hrapp/apps/hr/workspace): third-party integrations, the
subscription + its billing history, and each account's notification switches. The permission matrix, that the state is
real and persists, that the catalogues come from the backend (so the page holds no hardcoded list), and that a person's
notification switches are their own.

Mounted by hrapp/apps/hr/api.py under /api/hr/ (settings/*), so the test server resolves them directly.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))          # tests/ for the shared fixtures
from test_auth import GOOD, Browser, site  # noqa: E402,F401 (a fixture)

from hrapp.apps.accounts.services import Auth  # noqa: E402


def _viewer_role(store) -> None:
    from hrapp.apps.accounts.models import Role, RolePermission
    with store.using():
        role, _ = Role.objects.get_or_create(key="hr_viewer", defaults={"name": "HR viewer"})
        RolePermission.objects.get_or_create(role=role, permission="hr.pages")


def _signed_in(server, name: str) -> Browser:
    b = Browser(server)
    assert b.call("POST", "/api/auth/login", {"login": name, "password": GOOD})[0] == 200
    b.call("GET", "/api/auth/me")
    return b


def _accounts(engine):
    auth = Auth(engine.store)
    _viewer_role(engine.store)
    auth.accounts.create("egasi", GOOD, roles=["owner"])
    auth.accounts.create("xodim", GOOD, roles=["hr_viewer"])


# ----------------------------------------------------------------------------- integrations
def test_integrations_are_served_from_the_backend_and_connect_persists(site):
    server, engine, _ = site
    _accounts(engine)
    nobody = Browser(server)
    assert nobody.call("GET", "/api/hr/settings/integrations")[0] == 401
    viewer, owner = _signed_in(server, "xodim"), _signed_in(server, "egasi")

    # hr.pages alone does not open Settings; the owner reads the catalogue, all unconnected on a fresh company.
    assert viewer.call("GET", "/api/hr/settings/integrations")[0] == 403
    status, body, _ = owner.call("GET", "/api/hr/settings/integrations")
    assert status == 200 and len(body["items"]) >= 4
    assert all(i["name"] and i["category"] and "connected" in i for i in body["items"])
    assert all(i["connected"] is False for i in body["items"])

    first = body["items"][0]["id"]
    assert viewer.call("POST", "/api/hr/settings/integrations/connect", {"id": first, "connected": True})[0] == 403
    assert owner.call("POST", "/api/hr/settings/integrations/connect", {"id": "int-nonesuch", "connected": True})[0] == 404

    assert owner.call("POST", "/api/hr/settings/integrations/connect", {"id": first, "connected": True})[1]["connected"] is True
    again = {i["id"]: i["connected"] for i in owner.call("GET", "/api/hr/settings/integrations")[1]["items"]}
    assert again[first] is True                                                          # persisted
    assert owner.call("POST", "/api/hr/settings/integrations/connect", {"id": first, "connected": False})[1]["connected"] is False
    assert owner.call("GET", "/api/hr/settings/integrations")[1]["items"][0]["connected"] is False


# ----------------------------------------------------------------------------- subscription + billing
def test_subscription_starts_empty_then_subscribe_sets_a_plan_and_appends_an_invoice(site):
    server, engine, _ = site
    _accounts(engine)
    viewer, owner = _signed_in(server, "xodim"), _signed_in(server, "egasi")

    assert viewer.call("GET", "/api/hr/settings/subscription")[0] == 403                 # needs hr.billing.view
    status, sub, _ = owner.call("GET", "/api/hr/settings/subscription")
    assert status == 200 and sub["planId"] == "" and sub["price"] == 0                   # honest: no plan yet
    assert owner.call("GET", "/api/hr/settings/billing")[1]["items"] == []               # no invented invoices
    plans = owner.call("GET", "/api/hr/settings/plans")[1]["items"]
    assert {p["id"] for p in plans} >= {"essentials", "perform", "engage"}

    assert viewer.call("POST", "/api/hr/settings/subscription/subscribe",
                       {"planId": "perform", "employees": 50, "cycle": "monthly"})[0] == 403
    assert owner.call("POST", "/api/hr/settings/subscription/subscribe",
                      {"planId": "nonesuch", "employees": 50, "cycle": "monthly"})[0] == 400
    assert owner.call("POST", "/api/hr/settings/subscription/subscribe",
                      {"planId": "perform", "employees": 0, "cycle": "monthly"})[0] == 400

    status, result, _ = owner.call("POST", "/api/hr/settings/subscription/subscribe",
                                   {"planId": "perform", "employees": 50, "cycle": "monthly"})
    assert status == 200 and result["planId"] == "perform" and result["employees"] == 50 and result["price"] > 0
    assert owner.call("GET", "/api/hr/settings/subscription")[1]["planId"] == "perform"  # persisted
    history = owner.call("GET", "/api/hr/settings/billing")[1]["items"]
    assert len(history) == 1 and history[0]["plan"] and history[0]["createdAt"] and history[0]["endsAt"]

    kinds = [r["kind"] for r in engine.store.query("SELECT kind FROM audit ORDER BY id")]
    assert "hr.workspace.subscribe" in kinds


# ----------------------------------------------------------------------------- notification switches
def test_notifications_are_per_account_and_default_from_the_catalogue(site):
    server, engine, _ = site
    _accounts(engine)
    owner, viewer = _signed_in(server, "egasi"), _signed_in(server, "xodim")

    # hr.pages is enough — everyone manages their own switches.
    status, body, _ = owner.call("GET", "/api/hr/settings/notifications")
    assert status == 200 and len(body["items"]) >= 3
    assert all("enabled" in n and n["title"] for n in body["items"])
    assert viewer.call("GET", "/api/hr/settings/notifications")[0] == 200

    kind = body["items"][0]["id"]
    assert owner.call("POST", "/api/hr/settings/notifications/save",
                      {"items": [{"id": kind, "enabled": False}]})[0] == 200
    owner_now = {n["id"]: n["enabled"] for n in owner.call("GET", "/api/hr/settings/notifications")[1]["items"]}
    assert owner_now[kind] is False                                                      # persisted for the owner

    viewer_now = {n["id"]: n["enabled"] for n in viewer.call("GET", "/api/hr/settings/notifications")[1]["items"]}
    assert kind in viewer_now and viewer_now != owner_now                                # the viewer keeps the default: switches are personal

    from hrapp.apps.hr.workspace.models import NotificationPref
    with engine.store.using():
        assert NotificationPref.objects.filter(key=kind, enabled=False).count() == 1     # one account's row, not shared
