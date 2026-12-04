"""The time_off module of the HR app (docs/integration/CONTRACTS.md §3): model constraints, one happy path per
endpoint through django.test.Client, the request state machine (approve / reject / cancel and their ledger events) and
the permission matrix — no session → 401, `.view` only → 403 on decisions and admin writes, TEAM/SELF scope → 404 on
another employee, SELF may create and cancel its own request. A leave's reason never reaches the audit table."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

import pytest
from django.db import IntegrityError, connection, transaction
from django.test import Client

from hrapp.apps.accounts.backends import LOGIN_THROTTLE
from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.core.models import EmployeeProfile, RoleScope
from hrapp.apps.hr.time_off import seed as time_off_seed
from hrapp.apps.hr.time_off.models import (BalanceEvent, BalanceEventType, Holiday, LeaveBalance, LeavePolicy, LeaveRequest,
                                             LeaveRequestEvent, LeaveType, RequestStatus)
from hrapp.apps.operations.models import AuditEntry
from hrapp.apps.staff.models import Employee

GOOD = "plov-va-choy-har-kuni"
API = "/api/hr/time-off/"
VIEW, EDIT, ADMIN_VIEW, ADMIN_EDIT = "hr.time_off.view", "hr.time_off.edit", "hr.time_off_admin.view", "hr.time_off_admin.edit"
SECRET = "MEDICAL-REASON-MUST-NOT-LEAK"

pytestmark = pytest.mark.django_db


# ------------------------------------------------------------------ the world of one test
@pytest.fixture(autouse=True)
def _fresh_throttle():
    LOGIN_THROTTLE.hits.clear()


def employee(legacy_id: str, first: str, last: str = "Xodim", manager: EmployeeProfile | None = None) -> EmployeeProfile:
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last, manager=manager)


def role(key: str, scope: str, *permissions: str) -> None:
    made = Role.objects.create(key=key, name=key)
    for permission in permissions:
        RolePermission.objects.create(role=made, permission=permission)
    RoleScope.objects.create(role=made, scope=scope)


def account(username: str, role_key: str, profile: EmployeeProfile | None = None) -> WebUser:
    user = WebUser.objects.create_user(username, GOOD, username.title(), f"{username}@example.uz", [role_key])
    if profile is not None:
        profile.web_user = user
        profile.save()
    return user


class Browser:
    """A signed-in browser: CSRF checked as in production, JSON in and out."""

    def __init__(self, login: str | None = None):
        self.client, self.csrf = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1"), None
        if login:
            r = self.client.post("/api/auth/login", data=json.dumps({"login": login, "password": GOOD}), content_type="application/json")
            assert r.status_code == 200, r.content
            self.csrf = r.json()["csrf"]

    def get(self, path: str, **query):
        return self.client.get(API + path, query)

    def post(self, path: str, body: dict | None = None):
        extra = {"HTTP_X_CSRF_TOKEN": self.csrf} if self.csrf else {}
        return self.client.post(API + path, data=json.dumps(body or {}), content_type="application/json", **extra)


@pytest.fixture
def world():
    """A manager (TEAM) with one report (SELF), an outsider (SELF) in nobody's team, HR (ALL, every time-off right)
    and a reader (ALL, `.view` only). Two leave types with a policy."""
    # The platform's check on web_role_permissions allows 'area.action' only; the HR keys are 'hr.section.action'
    # (coordinator request in the report). Lifted for this test's transaction, rolled back with it.
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE web_role_permissions DROP CONSTRAINT IF EXISTS web_role_permissions_permission_check")
    role("hr_all", "ALL", VIEW, EDIT, ADMIN_VIEW, ADMIN_EDIT)
    role("hr_reader", "ALL", VIEW, ADMIN_VIEW)
    role("hr_lead", "TEAM", VIEW, EDIT)
    role("hr_self", "SELF", VIEW)
    w = type("World", (), {})()
    w.hr_emp, w.boss = employee("t-hr", "Hilola"), employee("t-boss", "Botir")
    w.member, w.outsider = employee("t-member", "Malika", manager=w.boss), employee("t-out", "Olim")
    account("hrall", "hr_all", w.hr_emp)
    account("reader", "hr_reader")
    account("lead", "hr_lead", w.boss)
    account("member", "hr_self", w.member)
    account("outsider", "hr_self", w.outsider)
    w.annual = LeaveType.objects.create(legacy_id="t-annual", name="Yillik", unit="DAYS")
    w.sick = LeaveType.objects.create(legacy_id="t-sick", name="Kasallik", paid=True, sort_order=1)
    w.policy = LeavePolicy.objects.create(legacy_id="t-pol", name="Yillik", leave_type=w.annual, entitlement_days=12)
    return w


def make_request(who: Browser, **over) -> dict:
    body = {"typeId": "t-annual", "from": "2030-03-04", "to": "2030-03-06", "note": SECRET, "attachmentName": None, "assigneeId": None}
    r = who.post("requests/create", {**body, **over})
    assert r.status_code == 201, r.content
    return r.json()


# ------------------------------------------------------------------ models
def test_model_constraints_refuse_bad_rows(world):
    def refused(make):
        with pytest.raises(IntegrityError), transaction.atomic():
            make()

    ok = dict(employee=world.member, leave_type=world.annual, date_from=date(2030, 1, 2), date_to=date(2030, 1, 3), total_days=2)
    assert LeaveRequest.objects.create(**ok).status == RequestStatus.PENDING
    refused(lambda: LeaveRequest.objects.create(**{**ok, "status": "MAYBE"}))
    refused(lambda: LeaveRequest.objects.create(**{**ok, "date_to": date(2030, 1, 1)}))
    refused(lambda: LeaveRequest.objects.create(**{**ok, "total_days": 0}))
    refused(lambda: LeaveType.objects.create(name="x", unit="WEEKS"))
    refused(lambda: LeaveType.objects.create(name="dup", legacy_id="t-annual"))
    refused(lambda: LeavePolicy.objects.create(name="x", leave_type=world.annual, carry_over_month=13))
    refused(lambda: LeavePolicy.objects.create(name="x", leave_type=world.annual, carry_over_day=0))
    refused(lambda: LeavePolicy.objects.create(name="x", leave_type=world.annual, assign_date="SOMEDAY"))
    refused(lambda: LeavePolicy.objects.create(name="x", leave_type=world.annual, accrual_frequency="DAILY"))
    refused(lambda: LeavePolicy.objects.create(name="x", leave_type=world.annual, duration_allowed="MINUTE"))
    refused(lambda: Holiday.objects.create(name="x", date_from=date(2030, 1, 2), date_to=date(2030, 1, 1)))
    refused(lambda: BalanceEvent.objects.create(employee=world.member, leave_type=world.annual, event_date=date(2030, 1, 1),
                                                event="GIFT", change_days=1, period_year=2030))
    LeaveBalance.objects.create(employee=world.member, leave_type=world.annual, period_year=2030)
    refused(lambda: LeaveBalance.objects.create(employee=world.member, leave_type=world.annual, period_year=2030))
    refused(lambda: LeaveRequestEvent.objects.create(request=LeaveRequest.objects.first(), to_status="LOST"))


# ------------------------------------------------------------------ permission matrix
GETS = ["requests", "requests/calendar", "requests/1", "requests/1/history", "balances", "balance-events", "types", "policies", "holidays"]
POSTS = ["requests/create", "requests/bulk-approve", "requests/bulk-reject", "requests/1/update", "requests/1/approve",
         "requests/1/reject", "requests/1/cancel", "requests/1/delete", "types/create", "types/1/update", "types/1/delete",
         "policies/create", "policies/1/update", "policies/1/delete", "holidays/create", "holidays/1/update", "holidays/1/delete"]


def test_without_a_session_every_endpoint_is_401():
    nobody = Browser()
    for path in GETS:
        assert nobody.get(path).status_code == 401, path
    for path in POSTS:
        assert nobody.post(path).status_code == 401, path


def test_view_only_is_403_on_decisions_and_admin_writes(world):
    request = make_request(Browser("member"))
    holiday = Holiday.objects.create(name="Navro'z", date_from=date(2030, 3, 21), date_to=date(2030, 3, 21))
    reader = Browser("reader")
    for path in ("requests", "types", "policies", "holidays", f"requests/{request['id']}"):
        assert reader.get(path).status_code == 200, path
    writes = [f"requests/{request['id']}/approve", f"requests/{request['id']}/reject", "requests/bulk-approve", "requests/bulk-reject",
              "types/create", f"types/{world.annual.id}/update", f"types/{world.annual.id}/delete", "policies/create",
              f"policies/{world.policy.id}/update", f"policies/{world.policy.id}/delete", "holidays/create",
              f"holidays/{holiday.id}/update", f"holidays/{holiday.id}/delete"]
    for path in writes:
        r = reader.post(path, {"ids": [request["id"]], "name": "x", "reason": "x"})
        assert r.status_code == 403 and r.json()["code"] == "auth.forbidden", path
    # not theirs and no `.edit`: changing, cancelling or deleting someone's request is a 404, and nothing changed
    for action in ("update", "cancel", "delete"):
        assert reader.post(f"requests/{request['id']}/{action}", {"note": "x"}).status_code == 404, action
    row = LeaveRequest.objects.get(id=request["id"])
    assert row.status == RequestStatus.PENDING and row.note == SECRET
    assert LeaveType.objects.filter(deleted_at__isnull=True).count() == 2 and Holiday.objects.count() == 1


def test_self_scope_sees_and_changes_only_its_own(world):
    member, outsider = Browser("member"), Browser("outsider")
    mine = make_request(member)                                   # SELF write: own request with `.view` only
    assert mine["status"] == "PENDING" and mine["employeeId"] == "t-member" and mine["totalDays"] == 3
    assert mine["typeId"] == "t-annual" and mine["note"] == SECRET
    theirs = make_request(outsider, **{"from": "2030-05-01", "to": "2030-05-01"})
    rid = mine["id"]
    for path in (f"requests/{rid}", f"requests/{rid}/history"):
        assert outsider.get(path).status_code == 404, path
    for action in ("update", "cancel", "delete", ):
        assert outsider.post(f"requests/{rid}/{action}", {"note": "x"}).status_code == 404, action
    for path in ("balances", "balance-events"):
        assert outsider.get(path, employeeId="t-member").status_code == 404, path
        assert outsider.get(path, employeeId=world.member.id).status_code == 404, path
    assert outsider.get("requests", employeeId="t-member").status_code == 404
    assert outsider.post("requests/create", {"typeId": "t-annual", "from": "2030-07-01", "to": "2030-07-01", "employeeId": "t-member"}).status_code == 404
    for scope in ("my", "team", "all"):                           # whatever is asked, a SELF caller gets its own rows
        ids = [r["id"] for r in outsider.get("requests", scope=scope).json()["items"]]
        assert ids == [theirs["id"]], scope
    assert [r["id"] for r in outsider.get("requests/calendar", year=2030, month=3).json()["items"]] == []
    assert SECRET not in outsider.get("requests", scope="all").content.decode().replace(theirs["note"], "")
    assert LeaveRequest.objects.get(id=rid).status == RequestStatus.PENDING


def test_team_scope_decides_its_reports_and_404s_on_others(world):
    mine, far = make_request(Browser("member")), make_request(Browser("outsider"))
    lead = Browser("lead")
    assert {r["id"] for r in lead.get("requests", scope="all").json()["items"]} == {mine["id"]}
    assert lead.get(f"requests/{far['id']}").status_code == 404
    assert lead.post(f"requests/{far['id']}/approve").status_code == 404
    assert lead.post(f"requests/{far['id']}/reject", {"reason": "yo'q"}).status_code == 404
    assert lead.post("requests/bulk-approve", {"ids": [mine["id"], far["id"]]}).status_code == 404        # all or nothing
    assert LeaveRequest.objects.get(id=mine["id"]).status == RequestStatus.PENDING
    assert lead.get("balances", employeeId="t-out").status_code == 404
    assert lead.post("requests/create", {"typeId": "t-annual", "from": "2030-07-01", "to": "2030-07-01", "employeeId": "t-out"}).status_code == 404
    done = lead.post(f"requests/{mine['id']}/approve", {"comment": "mayli"})
    assert done.status_code == 200 and done.json()["status"] == "APPROVED"
    assert lead.get("balances", employeeId="t-member").status_code == 200
    own = make_request(lead, **{"from": "2030-08-01", "to": "2030-08-02"})
    r = lead.post(f"requests/{own['id']}/approve")                # nobody decides their own request
    assert r.status_code == 403 and r.json()["code"] == "forbidden"


# ------------------------------------------------------------------ requests: happy paths and the state machine
def test_request_endpoints_happy_path(world):
    member, hr = Browser("member"), Browser("hrall")
    made = make_request(member, assigneeId=None, attachmentName="spravka.pdf")
    rid = made["id"]
    assert made["attachmentName"] == "spravka.pdf" and made["createdAt"]
    assert [r["id"] for r in member.get("requests", scope="my").json()["items"]] == [rid]
    assert member.get(f"requests/{rid}").json()["id"] == rid
    assert LeaveBalance.objects.get(employee=world.member, leave_type=world.annual, period_year=2030).pending_days == 3

    changed = member.post(f"requests/{rid}/update", {"from": "2030-03-04", "to": "2030-03-08", "typeId": "t-sick", "note": "yangi"})
    assert changed.status_code == 200, changed.content
    assert changed.json()["totalDays"] == 5 and changed.json()["typeId"] == "t-sick" and changed.json()["note"] == "yangi"
    assert LeaveBalance.objects.get(employee=world.member, leave_type=world.annual, period_year=2030).pending_days == 0
    assert LeaveBalance.objects.get(employee=world.member, leave_type=world.sick, period_year=2030).pending_days == 5

    overlap = member.post("requests/create", {"typeId": "t-annual", "from": "2030-03-08", "to": "2030-03-09"})
    assert overlap.status_code == 409 and overlap.json()["code"] == "conflict"
    for bad in ({"typeId": "t-annual", "from": "2030-04-02", "to": "2030-04-01"}, {"typeId": "nope", "from": "2030-04-01", "to": "2030-04-01"},
                {"typeId": "t-annual", "from": "soon", "to": "2030-04-01"}, {"typeId": "t-annual"}):
        r = member.post("requests/create", bad)
        assert r.status_code == 400 and r.json()["code"] == "validation", bad

    filtered = hr.get("requests", scope="all", status="PENDING", typeId="t-sick", q="mali", **{"from": "2030-03-01", "to": "2030-03-31"})
    assert [r["id"] for r in filtered.json()["items"]] == [rid]
    assert hr.get("requests", scope="all", status="APPROVED").json()["items"] == []
    month = hr.get("requests/calendar", year=2030, month=3).json()
    assert [r["id"] for r in month["items"]] == [rid] and month["year"] == 2030 and month["month"] == 3
    for_other = make_request(hr, employeeId="t-out", **{"from": "2030-09-01", "to": "2030-09-01"})      # HR files for someone
    assert for_other["employeeId"] == "t-out"

    history = member.get(f"requests/{rid}/history").json()["items"]
    assert [(e["from"], e["to"]) for e in history] == [("", "PENDING")]
    assert member.post(f"requests/{rid}/delete").json() == {"ok": True}
    assert not LeaveRequest.objects.filter(id=rid).exists()
    assert member.get(f"requests/{rid}").status_code == 404


def test_state_machine_and_the_ledger(world):
    member, hr = Browser("member"), Browser("hrall")
    BalanceEvent.objects.create(employee=world.member, leave_type=world.annual, event_date=date(2030, 1, 1),
                                event=BalanceEventType.ACCRUAL, change_days=12, period_year=2030)
    rid = make_request(member)["id"]

    r = hr.post(f"requests/{rid}/reject")                         # a rejection needs its reason
    assert r.status_code == 400 and r.json()["fields"] == {"reason": "required"}
    approved = hr.post(f"requests/{rid}/approve", {"comment": "ok"})
    assert approved.status_code == 200 and approved.json()["status"] == "APPROVED" and approved.json()["decidedAt"]
    take = BalanceEvent.objects.get(request_id=rid, event=BalanceEventType.TAKE_TIME_OFF)
    assert take.change_days == Decimal(-3) and take.changed_by == world.hr_emp
    balance = LeaveBalance.objects.get(employee=world.member, leave_type=world.annual, period_year=2030)
    assert (balance.days, balance.entitled_days, balance.used_days, balance.pending_days) == (9, 12, 3, 0)
    for action, body in (("approve", {}), ("reject", {"reason": "kech"}), ("update", {"note": "x"}), ("delete", {})):
        r = hr.post(f"requests/{rid}/{action}", body)             # APPROVED goes only to CANCELLED
        assert r.status_code == 409 and r.json()["code"] == "state", action

    cancelled = member.post(f"requests/{rid}/cancel")             # the owner, before the leave starts
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "CANCELLED"
    assert BalanceEvent.objects.get(request_id=rid, event=BalanceEventType.ADJUSTMENT).change_days == Decimal(3)
    assert LeaveBalance.objects.get(id=balance.id).days == 12
    for action, body in (("approve", {}), ("reject", {"reason": "x"}), ("cancel", {})):
        assert hr.post(f"requests/{rid}/{action}", body).status_code == 409, action
    steps = [(e["from"], e["to"]) for e in hr.get(f"requests/{rid}/history").json()["items"]]
    assert steps == [("", "PENDING"), ("PENDING", "APPROVED"), ("APPROVED", "CANCELLED")]

    second = make_request(member, **{"from": "2030-04-01", "to": "2030-04-02"})["id"]
    rejected = hr.post(f"requests/{second}/reject", {"reason": "band davr"})
    assert rejected.status_code == 200 and rejected.json()["status"] == "REJECTED" and rejected.json()["decisionComment"] == "band davr"
    assert not BalanceEvent.objects.filter(request_id=second).exists()
    for action, body in (("approve", {}), ("cancel", {}), ("reject", {"reason": "x"})):
        assert hr.post(f"requests/{second}/{action}", body).status_code == 409, action

    started = LeaveRequest.objects.create(employee=world.member, leave_type=world.annual, date_from=date(2020, 1, 6), date_to=date(2020, 1, 7),
                                          total_days=2, status=RequestStatus.APPROVED)
    r = member.post(f"requests/{started.id}/cancel")              # a leave that has begun: only HR cancels it
    assert r.status_code == 409 and r.json()["code"] == "state"
    assert hr.post(f"requests/{started.id}/cancel").json()["status"] == "CANCELLED"

    events = member.get("balance-events", typeId="t-annual", **{"from": "2030-01-01", "to": "2030-12-31"}).json()["items"]
    assert sorted(e["event"] for e in events) == ["Accrual", "Adjustment", "Take Time Off"]
    assert {e["changedByName"] for e in events} == {"Office", "Hilola Xodim", "Malika Xodim"}
    cards = member.get("balances", year=2030).json()["items"]
    assert [(c["typeId"], c["days"], c["employeeId"]) for c in cards] == [("t-annual", 12, "t-member")]


def test_bulk_decisions_are_all_or_nothing(world):
    member, outsider, hr = Browser("member"), Browser("outsider"), Browser("hrall")
    a, b = make_request(member)["id"], make_request(outsider)["id"]
    assert hr.post("requests/bulk-approve", {"ids": []}).status_code == 400
    assert hr.post("requests/bulk-approve", {"ids": ["x"]}).status_code == 400
    assert hr.post("requests/bulk-approve", {"ids": [a, 987654]}).status_code == 404
    assert LeaveRequest.objects.get(id=a).status == RequestStatus.PENDING and not BalanceEvent.objects.exists()
    done = hr.post("requests/bulk-approve", {"ids": [a, b]})
    assert done.status_code == 200 and [r["status"] for r in done.json()["updated"]] == ["APPROVED", "APPROVED"]
    c, d = make_request(member, **{"from": "2030-06-01", "to": "2030-06-01"})["id"], make_request(outsider, **{"from": "2030-06-01", "to": "2030-06-01"})["id"]
    assert hr.post("requests/bulk-reject", {"ids": [c, d]}).status_code == 400              # one reason for all is needed
    done = hr.post("requests/bulk-reject", {"ids": [c, d], "reason": "mavsum"})
    assert [r["status"] for r in done.json()["updated"]] == ["REJECTED", "REJECTED"]


# ------------------------------------------------------------------ settings: types, policies, holidays
def test_types_policies_and_holidays_happy_path(world):
    hr, member = Browser("hrall"), Browser("member")
    made = hr.post("types/create", {"name": "To'y", "paid": True, "unit": "days", "enabled": True})
    assert made.status_code == 201 and made.json()["unit"] == "days" and made.json()["paid"] is True
    tid = made.json()["id"]
    assert hr.post("types/create", {"name": "to'y"}).status_code == 409
    assert hr.post("types/create", {"name": ""}).status_code == 400
    assert hr.post(f"types/{tid}/update", {"enabled": False}).json()["enabled"] is False
    assert len(member.get("types").json()["items"]) == 3 and len(member.get("types", enabled="true").json()["items"]) == 2
    assert member.post("requests/create", {"typeId": tid, "from": "2030-02-01", "to": "2030-02-01"}).status_code == 400   # disabled

    policy = hr.post("policies/create", {"name": "To'y", "typeId": tid, "description": "", "eligibility": "Hamma", "assignDate": "After probation",
                                         "accrualFrequency": "Monthly", "entitlement": 3, "maxCarryOver": 1, "carryOverMonth": "Mar",
                                         "carryOverDay": 15, "durationAllowed": "half_day"})
    assert policy.status_code == 201, policy.content
    p = policy.json()
    assert (p["assignDate"], p["accrualFrequency"], p["carryOverMonth"], p["carryOverDay"], p["durationAllowed"], p["entitlement"]) == \
        ("After probation", "Monthly", "Mar", 15, "half_day", 3)
    assert p["typeId"] == tid
    assert hr.post(f"policies/{p['id']}/update", {"entitlement": 5}).json()["entitlement"] == 5
    assert hr.post(f"policies/{p['id']}/update", {"entitlement": 999}).status_code == 400
    assert hr.post(f"policies/{p['id']}/update", {"assignDate": "Never"}).status_code == 400
    assert [x["id"] for x in member.get("policies", typeId=tid).json()["items"]] == [p["id"]]
    assert hr.post("policies/t-pol/update", {"name": "Yillik ta'til"}).json()["legacyId"] == "t-pol"      # the mock id works too
    assert hr.post(f"policies/{p['id']}/delete").json() == {"ok": True}
    assert member.get("policies", typeId=tid).json()["items"] == []

    again = hr.post("policies/create", {"name": "To'y 2", "typeId": tid}).json()
    assert hr.post(f"types/{tid}/delete").json() == {"ok": True}                    # soft: its policies go with it
    assert LeaveType.objects.get(id=tid).deleted_at is not None and LeavePolicy.objects.get(id=again["id"]).deleted_at is not None
    assert len(member.get("types").json()["items"]) == 2 and hr.post(f"types/{tid}/update", {"name": "x"}).status_code == 404

    holiday = hr.post("holidays/create", {"name": "Mustaqillik kuni", "from": "2030-09-01", "to": "2030-09-01"})
    assert holiday.status_code == 201
    hid = holiday.json()["id"]
    assert hr.post("holidays/create", {"name": "x", "from": "2030-09-02", "to": "2030-09-01"}).status_code == 400
    assert hr.post("holidays/create", {"name": "x", "from": "2030-09-02", "officeId": 424242}).status_code == 400
    assert hr.post(f"holidays/{hid}/update", {"name": "Bayram", "to": "2030-09-02"}).json()["to"] == "2030-09-02"
    assert [h["name"] for h in member.get("holidays", year=2030).json()["items"]] == ["Bayram"]
    assert member.get("holidays", year=2031).json()["items"] == []
    assert [h["id"] for h in member.get("requests/calendar", year=2030, month=9).json()["holidays"]] == [hid]
    assert hr.post(f"holidays/{hid}/delete").json() == {"ok": True} and not Holiday.objects.exists()
    assert hr.post(f"holidays/{hid}/delete").status_code == 404


# ------------------------------------------------------------------ privacy and seeds
def test_a_leaves_reason_never_reaches_the_audit(world):
    member, hr = Browser("member"), Browser("hrall")
    rid = make_request(member, note=SECRET)["id"]
    hr.post(f"requests/{rid}/reject", {"reason": SECRET})
    second = make_request(member, note=SECRET, **{"from": "2030-10-01", "to": "2030-10-01"})["id"]
    hr.post(f"requests/{second}/approve", {"comment": SECRET})
    member.post(f"requests/{second}/cancel", {"reason": SECRET})
    rows = list(AuditEntry.objects.filter(kind__startswith="hr.time_off.").values())
    assert {r["kind"] for r in rows} == {"hr.time_off.requested", "hr.time_off.rejected", "hr.time_off.approved", "hr.time_off.cancelled"}
    assert SECRET not in json.dumps(rows, default=str) and "Malika" not in json.dumps(rows, default=str)


def test_seed_is_idempotent():
    first = time_off_seed.seed()
    counted = lambda: [m.objects.count() for m in (LeaveType, LeavePolicy, Holiday, LeaveRequest, LeaveRequestEvent, BalanceEvent, LeaveBalance, EmployeeProfile)]  # noqa: E731
    before = counted()
    assert time_off_seed.seed() == first == {"leave_types": 5, "policies": 5, "holidays": 9, "balance_events": 10, "requests": 11, "balances": 5}
    assert counted() == before == [5, 5, 9, 11, 19, 10, 5, 8]
    pristia = EmployeeProfile.objects.get(legacy_id="emp-001")
    days = {b.leave_type.legacy_id: b.days for b in LeaveBalance.objects.filter(employee=pristia)}
    assert days == {"lt-annual": 3, "lt-engagement": 3, "lt-sick": 1, "lt-wedding": 3, "lt-maternity": 90}      # the UI's cards


def test_a_manager_decides_for_direct_reports_only_and_hr_for_everyone(world):
    """The owner's decision (2026-11-10): a manager approves the leave of direct reports. Someone further down the
    chain stays visible to the manager (TEAM) but is decided by their own manager or by HR; nobody decides their own."""
    deep = employee("t-deep", "Dilnoza", manager=world.member)               # reports to Malika, who reports to Botir
    account("deep", "hr_self", deep)
    direct, indirect = make_request(Browser("member")), make_request(Browser("deep"))
    lead, hr = Browser("lead"), Browser("hrall")

    assert {r["id"] for r in lead.get("requests", scope="all").json()["items"]} == {direct["id"], indirect["id"]}   # sees both
    assert lead.get(f"requests/{indirect['id']}").status_code == 200
    for path, body in ((f"requests/{indirect['id']}/approve", None), (f"requests/{indirect['id']}/reject", {"reason": "yo'q"}),
                       (f"requests/{indirect['id']}/update", {"note": "x"}), (f"requests/{indirect['id']}/cancel", None),
                       (f"requests/{indirect['id']}/delete", None)):
        assert lead.post(path, body).status_code == 404, path                # not a direct report: as if it were not there
    assert lead.post("requests/bulk-approve", {"ids": [direct["id"], indirect["id"]]}).status_code == 404          # all or nothing
    assert lead.post("requests/create", {"typeId": "t-annual", "from": "2030-09-01", "to": "2030-09-01", "employeeId": "t-deep"}).status_code == 404
    assert LeaveRequest.objects.get(id=direct["id"]).status == RequestStatus.PENDING
    assert LeaveRequest.objects.get(id=indirect["id"]).status == RequestStatus.PENDING

    done = lead.post(f"requests/{direct['id']}/approve", {"comment": "mayli"})
    assert done.status_code == 200 and done.json()["status"] == "APPROVED"
    done = hr.post(f"requests/{indirect['id']}/approve")                     # HR Admin: full oversight
    assert done.status_code == 200 and done.json()["status"] == "APPROVED"
    own = make_request(lead, **{"from": "2030-10-01", "to": "2030-10-02"})
    assert lead.post(f"requests/{own['id']}/approve").status_code == 403     # never one's own
    assert hr.post(f"requests/{own['id']}/approve").status_code == 200
