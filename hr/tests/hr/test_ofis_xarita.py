"""The office's point on the map, set in the office's own form (owner 24.11): `geo` on offices/create and offices/change
saves the office's attendance place (the same row the Davomat panel edits), the office list answers it, a rename carries
the place's name along, the panel's place picked by an office name is tied to that office (the Mini App's geofence looks
by office), and migration 0021 ties the places saved before. Every name is invented."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

from django.apps import apps as django_apps

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))          # tests/ for the shared fixtures
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_auth import site  # noqa: E402,F401 (a fixture)
from test_core import _owner_sees_all, _signed_in, mounted  # noqa: E402,F401 (a fixture)

from hrapp.apps.accounts.services import Auth  # noqa: E402
from hrapp.apps.hr.attendance import services as attendance  # noqa: E402
from hrapp.apps.hr.attendance.models import AttendanceLocation  # noqa: E402
from hrapp.apps.hr.core.models import Office  # noqa: E402
from test_auth import GOOD  # noqa: E402



GEO = {"devices": ["MOBILE"], "qrCode": False, "geofencing": True, "address": "Amir Temur 15, Toshkent", "radiusKm": 0.2,
       "policy": "DENY_OUTSIDE", "latitude": 41.311081, "longitude": 69.279737}


def _owner(site):
    server, engine, _ = site
    Auth(engine.store).accounts.create("egasi", GOOD, roles=["owner"])
    _owner_sees_all(engine.store)
    return engine, _signed_in(server, "egasi")


def test_the_office_form_saves_its_point_and_the_davomat_panel_sees_the_same_place(site, mounted):
    engine, owner = _owner(site)

    status, body, _ = owner.call("POST", "/api/hr/offices/create", {"name": "Yunusobod filiali", "country": "Uzbekistan", "geo": GEO})
    assert status == 200, body
    office = body["id"]
    assert body["geo"]["latitude"] == 41.311081 and body["geo"]["longitude"] == 69.279737
    assert body["geo"]["radiusKm"] == 0.2 and body["geo"]["devices"] == ["MOBILE"] and body["geo"]["officeId"] == office
    assert body["address"] == "Amir Temur 15, Toshkent"                       # the office's own address follows

    with engine.store.using():
        place = AttendanceLocation.objects.get(office_id=office)
        assert place.name == "Yunusobod filiali" and place.geofencing is True

    listed = next(o for o in owner.call("GET", "/api/hr/offices")[1]["items"] if o["id"] == office)
    assert listed["geo"]["id"] == body["geo"]["id"]

    # the pin moved and the radius changed in the office's form: the same row, not a second place
    status, body, _ = owner.call("POST", "/api/hr/offices/change", {"id": office, "geo": {**GEO, "latitude": 41.35, "radiusKm": 0.5}})
    assert status == 200 and body["geo"]["latitude"] == 41.35 and body["geo"]["radiusKm"] == 0.5
    with engine.store.using():
        assert AttendanceLocation.objects.filter(office_id=office, deleted_at__isnull=True).count() == 1

    # renamed: its place keeps up (clock-in and the panel match a place by the office's name)
    status, body, _ = owner.call("POST", "/api/hr/offices/change", {"id": office, "name": "Yunusobod"})
    assert status == 200 and body["geo"]["name"] == "Yunusobod" and body["geo"]["latitude"] == 41.35

    # an office saved without geo has none, and a change without geo leaves the place alone
    status, body, _ = owner.call("POST", "/api/hr/offices/create", {"name": "Chilonzor", "country": "Uzbekistan"})
    assert status == 200 and body["geo"] is None
    with engine.store.using():
        assert not AttendanceLocation.objects.filter(name="Chilonzor").exists()
    assert owner.call("POST", "/api/hr/offices/change", {"id": office, "contactNumber": "+998901112233"})[1]["geo"]["radiusKm"] == 0.5


def test_a_wrong_point_or_radius_refuses_the_whole_office(site, mounted):
    engine, owner = _owner(site)
    for wrong in ({**GEO, "latitude": 91}, {**GEO, "radiusKm": 0}, {**GEO, "radiusKm": 51}, {**GEO, "policy": "MAYBE"}, "41.3, 69.2"):
        status, body, _ = owner.call("POST", "/api/hr/offices/create", {"name": "Sergeli", "geo": wrong})
        assert status == 400, (wrong, body)
    with engine.store.using():
        assert not Office.objects.filter(name="Sergeli").exists()               # one transaction: no half-made office
        assert not AttendanceLocation.objects.exists()


def test_the_panel_place_picked_by_an_office_name_is_tied_to_that_office(site, mounted):
    engine, owner = _owner(site)
    office = owner.call("POST", "/api/hr/offices/create", {"name": "CITY MALL", "country": "Uzbekistan"})[1]["id"]
    with engine.store.using():
        made = attendance.create_location({"name": "CITY MALL", "devices": ["MOBILE"], "geofencing": True, "address": "Mall",
                                           "radiusKm": 0.15, "policy": "DENY_OUTSIDE", "latitude": 41.2756, "longitude": 69.2034})
        assert made["officeId"] == office
    listed = next(o for o in owner.call("GET", "/api/hr/offices")[1]["items"] if o["id"] == office)
    assert listed["geo"]["id"] == made["id"] and listed["geo"]["latitude"] == 41.2756


def test_migration_0021_ties_the_places_saved_before_by_name(site):
    _, engine, _ = site
    tie = importlib.import_module("hrapp.apps.hr.migrations.0022_office_geofence_link").tie_places_to_offices
    with engine.store.using():
        mall = Office.objects.create(name="CITY MALL")
        old = AttendanceLocation.objects.create(name="CITY MALL", devices=["MOBILE"], geofencing=True, radius_km=0.15,
                                                latitude=41.2756, longitude=69.2034)
        stray = AttendanceLocation.objects.create(name="Ombor", devices=["MOBILE"])
        gone = AttendanceLocation.objects.create(name="CITY MALL", devices=["MOBILE"])
        AttendanceLocation.objects.filter(pk=gone.pk).update(deleted_at="2026-11-01T00:00:00Z")
        tie(django_apps, None)
        old.refresh_from_db()
        stray.refresh_from_db()
        gone.refresh_from_db()
        assert old.office_id == mall.id and float(old.latitude) == 41.2756 and float(old.radius_km) == 0.15
        assert stray.office_id is None and gone.office_id is None
