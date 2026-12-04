"""Leave from the HR bot's Mini App and the HR bot's buttons (03.12; time_off/tma.py, time_off/bot.py): an employee asks
only for their own leave and sees only their own requests; HR sees and decides within its scope (never its own); a new
request goes to the HR people who decide it with «Tasdiqlash / Rad etish», the decision goes back to the employee; HR's
«Taʼtil qoʻshish» in the cabinet makes an approved leave at once. Every person and number here is made up."""

from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_auth_rbac import fresh_login_throttle  # noqa: E402,F401 (fixture: the sign-in counter, cleared)
from test_davomat_tma import GOOD, Tma, clock, world  # noqa: E402,F401 (fixtures)

from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.core.models import RoleScope
from hrapp.apps.hr.time_off import bot, services
from hrapp.apps.hr.time_off.models import BalanceEventType, LeaveRequest, LeaveRequestEvent, LeaveType, RequestStatus

DEC = (date(2026, 12, 14), date(2026, 12, 18))


@pytest.fixture
def leave(world):
    role = Role.objects.get(key="t_hr")
    for p in ("hr.time_off.view", "hr.time_off.edit"):
        RolePermission.objects.create(role=role, permission=p)
    yillik = LeaveType.objects.create(name="Yillik taʼtil", enabled=True)
    LeaveType.objects.create(name="Eski tur", enabled=False)
    for who in ("anvar", "barno"):
        services.post_event(world[who], yillik, BalanceEventType.ACCRUAL, Decimal(21), date(2026, 1, 1))
    return {**world, "yillik": yillik}


def ask(tid, leave, start=DEC[0], end=DEC[1], **extra):
    return Tma(tid).post("leave", {"typeId": leave["yillik"].id, "from": start.isoformat(), "to": end.isoformat(),
                                   "note": "Toʻy", **extra})


class FakeApi:
    def __init__(self):
        self.sent = []

    def people(self):
        return []

    def person_on(self, front, tid):
        return {"name": f"t{tid}", "telegram_id": tid, "language": "uz"}

    def may_use(self, front, person):
        return True

    def tell(self, tid, text, buttons):
        self.sent.append((int(tid), text, buttons))
        return True


# ------------------------------------------------------------------ the employee: only their own
def test_employee_asks_only_for_their_own_leave_and_sees_only_their_own(leave):
    r = ask(7001, leave, employeeId=leave["barno"].id)               # someone else's id is ignored, never used
    assert r.status_code == 200, r.content
    mine = LeaveRequest.objects.get(id=r.json()["request"]["id"])
    assert mine.employee_id == leave["anvar"].id and mine.status == RequestStatus.PENDING
    assert not LeaveRequest.objects.filter(employee=leave["barno"]).exists()
    ask(7002, leave, date(2026, 12, 21), date(2026, 12, 22))

    body = Tma(7001).get("leave").json()
    assert [x["id"] for x in body["requests"]] == [mine.id]
    assert [t["name"] for t in body["types"]] == ["Yillik taʼtil"]          # a switched-off type is not offered
    assert body["balances"][0]["days"] == 21 and body["balances"][0]["pending"] == 5
    assert body["requests"][0]["canCancel"] is True

    assert ask(7001, leave, date(2026, 12, 16), date(2026, 12, 17)).status_code == 409     # overlaps one's own
    barno_req = LeaveRequest.objects.get(employee=leave["barno"])
    assert Tma(7001).post(f"leave/{barno_req.id}/cancel").status_code == 404               # not one's own: not there
    assert LeaveRequest.objects.get(id=barno_req.id).status == RequestStatus.PENDING
    assert Tma(7001).post(f"leave/{mine.id}/cancel").status_code == 200
    assert LeaveRequest.objects.get(id=mine.id).status == RequestStatus.CANCELLED


def test_employee_gets_403_on_hr_calls(leave):
    ask(7002, leave)
    req = LeaveRequest.objects.get(employee=leave["barno"])
    assert Tma(7001).get("hr/leave").status_code == 403
    assert Tma(7001).post(f"hr/leave/{req.id}/approve").status_code == 403
    assert LeaveRequest.objects.get(id=req.id).status == RequestStatus.PENDING


# ------------------------------------------------------------------ HR in the Mini App
def test_hr_sees_everyones_pending_requests_and_decides_but_never_its_own(leave):
    ask(7001, leave)
    ask(7003, leave, date(2026, 12, 24), date(2026, 12, 25))           # Madina (HR) asks for her own leave too
    items = Tma(7003).get("hr/leave").json()["items"]
    assert [x["employee"] for x in items] == ["Anvar Sinov"]            # her own is not hers to decide
    own = LeaveRequest.objects.get(employee=leave["hr"])
    assert Tma(7003).post(f"hr/leave/{own.id}/approve").status_code in (403, 404)
    req = items[0]["id"]
    assert Tma(7003).post(f"hr/leave/{req}/reject").status_code == 400                    # a reason is needed
    r = Tma(7003).post(f"hr/leave/{req}/approve")
    assert r.status_code == 200 and r.json()["request"]["status"] == "APPROVED"
    assert LeaveRequest.objects.get(id=req).status == RequestStatus.APPROVED


def test_hr_without_leave_rights_may_not_decide(leave):
    RolePermission.objects.filter(role__key="t_hr", permission="hr.time_off.edit").delete()
    ask(7001, leave)
    req = LeaveRequest.objects.get(employee=leave["anvar"])
    assert Tma(7003).get("hr/leave").status_code == 403
    assert Tma(7003).post(f"hr/leave/{req.id}/approve").status_code == 403


# ------------------------------------------------------------------ the HR bot
def test_new_request_goes_to_hr_with_buttons_and_the_decision_back_to_the_employee(leave):
    api = FakeApi()
    ask(7001, leave)
    req = LeaveRequest.objects.get(employee=leave["anvar"])
    bot.tell_pending(api.tell, api, base="https://hr.example.uz")
    assert [tid for tid, _, _ in api.sent] == [7003]                    # only who decides it; never the employee
    tid, text, buttons = api.sent[0]
    assert "Anvar Sinov — Yillik taʼtil" in text and "(5 kun)" in text and "Qoldiq: 21 kun" in text
    assert [b["arg"] for b in buttons[0]] == [f"{req.id}.a", f"{req.id}.r"]
    bot.tell_pending(api.tell, api)
    assert len(api.sent) == 1                                           # once

    ctx = {"person": api.person_on("main", 7001), "telegram_id": 7001, "chat_kind": "private", "arg": f"{req.id}.a"}
    assert "huquq" in bot.press(ctx)["text"]                            # the employee cannot press it
    assert LeaveRequest.objects.get(id=req.id).status == RequestStatus.PENDING

    hr = {"person": api.person_on("main", 7003), "telegram_id": 7003, "chat_kind": "private"}
    reasons = bot.press({**hr, "arg": f"{req.id}.r"})
    assert len(reasons["buttons"]) == len(bot.REASONS) + 1
    out = bot.press({**hr, "arg": f"{req.id}.r.1"})
    assert out["text"].startswith("Rad etildi") and LeaveRequest.objects.get(id=req.id).status == RequestStatus.REJECTED
    assert "allaqachon" in bot.press({**hr, "arg": f"{req.id}.a"})["text"]

    api.sent.clear()
    bot.tell_pending(api.tell, api)
    assert [tid for tid, _, _ in api.sent] == [7001]
    assert "rad etildi" in api.sent[0][1] and "Boshqa sanani tanlang" in api.sent[0][1]


def test_a_request_decided_in_the_cabinet_is_not_sent_to_hr(leave):
    api = FakeApi()
    ask(7001, leave)
    req = LeaveRequest.objects.get(employee=leave["anvar"])
    hr_caller = bot.decider(api.person_on("main", 7003), 7003)
    services.decide(hr_caller, req.id, RequestStatus.APPROVED, {}, hr_caller.user_id)
    bot.tell_pending(api.tell, api)
    assert [tid for tid, _, _ in api.sent] == [7001]                    # only the employee, about the approval
    assert "tasdiqlandi" in api.sent[0][1]
    assert not LeaveRequestEvent.objects.filter(told_at__isnull=True).exists()


# ------------------------------------------------------------------ «Taʼtil qoʻshish» in the cabinet
def test_hr_adds_an_approved_leave_for_an_employee_in_the_cabinet(leave, fresh_login_throttle):
    from test_auth_rbac import post, sign_in
    client, csrf = sign_in("madina")
    body = {"employeeId": leave["anvar"].id, "typeId": leave["yillik"].id, "from": "2026-12-14", "to": "2026-12-16",
            "note": "HR kiritdi", "approveNow": True}
    r = post(client, "/api/hr/time-off/requests/create", body, csrf)
    assert r.status_code == 201, r.content
    assert r.json()["status"] == "APPROVED"
    row = LeaveRequest.objects.get(id=r.json()["id"])
    assert row.employee_id == leave["anvar"].id
    services.recompute_balance(row.employee, row.leave_type, 2026)
    api = FakeApi()
    bot.tell_pending(api.tell, api)
    assert [tid for tid, _, _ in api.sent] == [7001] and "HR sizga taʼtil qoʻshdi" in api.sent[0][1]

    own = {**body, "employeeId": leave["hr"].id, "from": "2026-12-28", "to": "2026-12-29"}
    assert post(client, "/api/hr/time-off/requests/create", own, csrf).status_code == 403   # never one's own at once
    assert not LeaveRequest.objects.filter(employee=leave["hr"]).exists()
