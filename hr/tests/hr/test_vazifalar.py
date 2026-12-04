"""Vazifalar (03.12): one task manager over the checklists — what starts by itself (a hire, any candidate; a dismissal),
who sees and gives tasks, the bot that tells the assignee and closes a task with «Bajarildi», the reminders, the
Mini App's own tasks, HR's agent tool, and the rating that never holds an untold task against a person."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from django.utils import timezone

from hrapp.apps.hr.access import HrCaller
from hrapp.apps.hr.core.models import EmployeeProfile, Scope
from hrapp.apps.hr.documents import vazifalar
from hrapp.apps.hr.documents.models import ChecklistRun, ChecklistRunTask
from hrapp.apps.hr.recruitment.yollash import onboarding
from hrapp.apps.staff.models import Employee
from hrapp.runtime.clock import company_date
from tests.hr.test_documents import (Browser, _files_in_tmp, _fresh_throttle, account, admin, employee,  # noqa: F401
                                     role, world)                                     # fixtures

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _no_lessons():
    onboarding.use(lambda ref, title: {"ok": True, "lesson": 1, "role": title})
    yield
    onboarding.use(None)


def templates(admin: Browser) -> dict:
    """The default onboarding, probation and offboarding templates, two tasks each (one for the person, one for HR)."""
    out = {}
    for kind in ("onboarding", "probation", "offboarding"):
        tid = admin.post("checklists/templates/create", {"kind": kind, "name": f"{kind} roʻyxati", "isDefault": True}).json()["id"]
        admin.post(f"checklists/templates/{tid}/tasks/create", {"name": f"{kind}: xodim", "assigneeMode": "EMPLOYEE"})
        admin.post(f"checklists/templates/{tid}/tasks/create",
                   {"name": f"{kind}: HR", "assigneeMode": "HR_MANAGER", "dueOffsetDays": 2, "dueAnchor": "AFTER"})
        out[kind] = tid
    return out


def hire_by_hand(admin: Browser, first: str, phone: str) -> int:
    """A candidate added by hand in the cabinet (no recruiting card), moved to «Ishga olingan»."""
    job = admin.post("recruitment/jobs/create", {"title": "Sotuvchi", "department": "", "office": "", "employmentType": "Fulltime",
                                                 "quantity": 1, "closingDate": "2027-01-31", "description": "",
                                                 "hiringTeamIds": [], "stageIds": []})
    assert job.status_code == 201, job.content
    cand = admin.post("recruitment/candidates/create", {"firstName": first, "lastName": "Qoʻlda", "email": "", "phone": phone,
                                                        "jobId": job.json()["id"], "sourceId": None, "coverLetter": "",
                                                        "cvName": None, "photoName": None, "attachmentName": None})
    assert cand.status_code == 201, cand.content
    moved = admin.post(f"recruitment/candidates/{cand.json()['id']}/move", {"toStageId": "st-hired"})
    assert moved.status_code == 200, moved.content
    return cand.json()["id"]


# ------------------------------------------------------------------ what starts by itself

def test_a_hire_by_hand_makes_the_employee_and_starts_onboarding_and_probation_once(admin, world):
    templates(admin)
    cid = hire_by_hand(admin, "Laylo", "90 123 45 67")
    person = EmployeeProfile.objects.get(legacy_id=f"cand-{cid}")
    assert person.status == "ONBOARDING" and person.employee.phone == "+998901234567"
    runs = {r.kind: r for r in ChecklistRun.objects.filter(employee=person)}
    assert set(runs) == {"onboarding", "probation"} and all(r.auto for r in runs.values())
    assert runs["probation"].key_date == runs["onboarding"].key_date + timedelta(days=vazifalar.PROBATION_DAYS)
    hr_task = ChecklistRunTask.objects.get(run=runs["onboarding"], name="onboarding: HR")
    assert hr_task.assignee_id == world.admin.id                    # HR: the one who hired (an HR card of their own)
    assert ChecklistRunTask.objects.get(run=runs["onboarding"], name="onboarding: xodim").assignee_id == person.id
    # the same person again, by phone written another way: no second employee, no second checklist
    again = hire_by_hand(admin, "Laylo", "+998 90 123-45-67")
    assert not EmployeeProfile.objects.filter(legacy_id=f"cand-{again}").exists()
    assert ChecklistRun.objects.filter(employee=person).count() == 2


def test_no_template_no_checklist_and_the_hire_still_stands(admin, world):
    cid = hire_by_hand(admin, "Bobur", "+998907770011")
    person = EmployeeProfile.objects.get(legacy_id=f"cand-{cid}")
    assert not ChecklistRun.objects.filter(employee=person).exists()


def test_dismissal_starts_offboarding_once_and_the_default_template_wins(admin, world):
    ids = templates(admin)
    other = admin.post("checklists/templates/create", {"kind": "offboarding", "name": "Eski"}).json()
    assert other["isDefault"] is False and admin.get(f"checklists/templates/{ids['offboarding']}").json()["isDefault"] is True
    r = admin.post(f"employees/{world.junior.legacy_id}/status", {"status": "OFFBOARDING"})
    assert r.status_code == 200, r.content
    run = ChecklistRun.objects.get(employee=world.junior, kind="offboarding")
    assert run.template_id == ids["offboarding"] and run.key_date == company_date() and run.auto
    admin.post(f"employees/{world.junior.legacy_id}/status", {"status": "ACTIVE"})
    admin.post(f"employees/{world.junior.legacy_id}/status", {"status": "OFFBOARDING"})
    assert ChecklistRun.objects.filter(employee=world.junior, kind="offboarding").count() == 1    # unfinished: not twice
    # «Asosiy» moves: marking the other one unmarks the first
    admin.post(f"checklists/templates/{other['id']}/update", {"isDefault": True})
    assert admin.get(f"checklists/templates/{ids['offboarding']}").json()["isDefault"] is False


def test_boshlash_starts_a_checklist_by_hand(admin, world):
    ids = templates(admin)
    r = admin.post("checklists/runs/start", {"employeeId": world.junior.legacy_id, "templateId": ids["probation"],
                                             "keyDate": "2027-01-10"})
    assert r.status_code == 201 and r.json()["kind"] == "probation" and r.json()["total"] == 2
    run = ChecklistRun.objects.get(id=r.json()["id"])
    assert not run.auto and run.started_by_id == world.admin.web_user_id


# ------------------------------------------------------------------ the task list and who may

def test_hr_sees_every_task_with_filters_and_a_member_only_their_scope(admin, world):
    templates(admin)
    admin.post("checklists/runs/start", {"employeeId": world.junior.legacy_id, "templateId": None, "kind": "onboarding"})
    made = admin.post("checklists/tasks/create", {"name": "Shartnomani imzolash", "assigneeId": world.lead.legacy_id,
                                                  "aboutId": world.junior.legacy_id,
                                                  "dueDate": (company_date() - timedelta(days=1)).isoformat()})
    assert made.status_code == 201, made.content
    row = made.json()
    assert (row["source"], row["assigneeName"], row["aboutName"], row["overdue"], row["notified"]) == \
        ("manual", "Rahbar Xodim", "Kichik Xodim", True, False)
    assert ChecklistRun.objects.get(id=row["runId"]).kind == "manual"
    admin.post("checklists/tasks/create", {"name": "Kartochka", "assigneeId": world.other.legacy_id})
    listed = admin.get("checklists/tasks").json()
    assert {t["name"] for t in listed["items"]} == {"Shartnomani imzolash", "Kartochka"}
    assert listed["summary"] == {"open": 2, "overdue": 1, "doneWeek": 0}
    assert [t["name"] for t in admin.get("checklists/tasks", state="overdue").json()["items"]] == ["Shartnomani imzolash"]
    assert [t["name"] for t in admin.get("checklists/tasks", assignee=world.other.legacy_id).json()["items"]] == ["Kartochka"]
    assert admin.get("checklists/tasks", source="onboarding").json()["items"] == []
    assert admin.get("checklists/tasks", source="nima").status_code == 400
    lead = Browser("hrlead")                                       # TEAM: herself and her report
    assert {t["name"] for t in lead.get("checklists/tasks").json()["items"]} == {"Shartnomani imzolash"}
    assert lead.post("checklists/tasks/create", {"name": "x", "assigneeId": world.other.legacy_id}).status_code == 404
    viewer = Browser("hrviewer")
    assert viewer.get("checklists/tasks").status_code == 200
    assert viewer.post("checklists/tasks/create", {"name": "x", "assigneeId": world.other.legacy_id}).status_code == 403
    role("nothing_t", ["monitor.view"], "SELF")
    account("oddiy", "nothing_t", world.other)
    plain = Browser("oddiy")
    assert plain.get("checklists/tasks").status_code == 403
    assert [t["name"] for t in plain.get("checklists/todos").json()["items"]] == ["Kartochka"]   # one's own stays theirs
    page = admin.get(f"checklists/people/{world.junior.legacy_id}").json()
    assert [t["name"] for t in page["about"]] == ["Shartnomani imzolash"] and page["given"] == []
    assert {r["kind"] for r in page["runs"]} == {"onboarding", "manual"}
    assert lead.get(f"checklists/people/{world.other.legacy_id}").status_code == 404


# ------------------------------------------------------------------ the bot, the reminders, the rating

def bind(profile: EmployeeProfile, tid: int) -> None:
    Employee.objects.filter(id=profile.employee_id).update(telegram_id=tid)


def test_the_bot_tells_once_closes_with_bajarildi_and_reminds(admin, world):
    bind(world.junior, 7001)
    bind(world.other, 7002)
    tomorrow = company_date() + timedelta(days=1)
    task = admin.post("checklists/tasks/create", {"name": "Hujjat topshirish", "assigneeId": world.junior.legacy_id,
                                                  "dueDate": tomorrow.isoformat()}).json()
    untold = admin.post("checklists/tasks/create", {"name": "Telegramsiz", "assigneeId": world.lead.legacy_id}).json()
    sent = []
    tell = lambda tid, text, buttons: sent.append((tid, text, buttons)) or True    # noqa: E731
    assert vazifalar.notify_new(tell) == 1 and vazifalar.notify_new(tell) == 0       # once
    tid, text, buttons = sent[0]
    assert tid == 7001 and "Hujjat topshirish" in text and buttons[0][0]["arg"] == f"{task['id']}.d"
    assert ChecklistRunTask.objects.get(id=untold["id"]).notified_at is None        # no Telegram: never told
    assert vazifalar.remind(tell, company_date()) == 1 and "ertaga" in sent[-1][1]   # the day before
    assert vazifalar.remind(tell, company_date()) == 0
    assert vazifalar.remind(tell, tomorrow) == 1 and "bugun" in sent[-1][1]          # the due day
    ctx = {"chat_kind": "private", "telegram_id": 7002, "arg": f"{task['id']}.d", "person": {"language": "uz"}}
    assert "sizga berilmagan" in vazifalar.press(ctx)["text"]                      # somebody else's
    assert not ChecklistRunTask.objects.get(id=task["id"]).completed
    listing = vazifalar.press({**ctx, "telegram_id": 7001, "arg": ""})
    assert "Hujjat topshirish" in listing["text"] and listing["buttons"]
    done = vazifalar.press({**ctx, "telegram_id": 7001})
    assert "bajarildi" in done["text"] and ChecklistRunTask.objects.get(id=task["id"]).completed
    assert "allaqachon" in vazifalar.press({**ctx, "telegram_id": 7001})["text"]
    assert "shaxsiy" in vazifalar.press({**ctx, "chat_kind": "group"})["text"]
    # a new assignee is told afresh
    admin.post(f"checklists/tasks/{untold['id']}/update", {"assigneeMode": "SPECIFIC", "assigneeId": world.other.legacy_id})
    assert vazifalar.notify_new(tell) == 1 and sent[-1][0] == 7002


def test_an_overdue_task_counts_against_a_person_only_once_the_bot_told_them(admin, world):
    from hrapp.apps.hr.reyting.providers.vazifalar import collect_tasks
    today = company_date()
    day = today.replace(day=1) if today.day > 2 else today - timedelta(days=3)
    for name in ("Bilmagan", "Bilgan"):
        admin.post("checklists/tasks/create", {"name": name, "assigneeId": world.junior.legacy_id, "dueDate": day.isoformat()})
    ChecklistRunTask.objects.filter(name="Bilgan").update(notified_at=timezone.now())
    ctx = type("Ctx", (), {"ids": [world.junior.id], "month": day.replace(day=1), "cutoff": today, "today": today})()
    result = collect_tasks(ctx)[world.junior.id]
    facts = {f["key"]: f["value"] for f in result.facts}
    assert facts["due"] == 1 and facts["open"] == 1                                # the untold one is left out


# ------------------------------------------------------------------ the Mini App and the agent

def test_the_mini_app_shows_and_closes_only_ones_own(admin, world):
    mine = admin.post("checklists/tasks/create", {"name": "Meniki", "assigneeId": world.junior.legacy_id}).json()
    theirs = admin.post("checklists/tasks/create", {"name": "Boshqaniki", "assigneeId": world.lead.legacy_id}).json()
    out = vazifalar.tma_list(world.junior)
    assert [t["name"] for t in out["open"]] == ["Meniki"] and out["done"] == []
    assert vazifalar.tma_done(world.junior, theirs["id"])[1] == 404
    row, status = vazifalar.tma_done(world.junior, mine["id"])
    assert status == 200 and row["completed"] and [t["name"] for t in vazifalar.tma_list(world.junior)["done"]] == ["Meniki"]


def test_the_agent_lists_and_gives_tasks_on_approval_and_a_trainee_sees_only_their_own(admin, world):
    hr = HrCaller(None, None, Scope.ALL, True)
    asked = []

    def propose(summary):
        asked.append(summary)
        return {"status": "needs_approval", "preview": summary}

    out = vazifalar.agent_tool(hr, None, {"action": "create", "who": "Kichik", "name": "Formani toʻldirish",
                                          "due": "2027-01-05"}, "H.B.B", False, propose)
    assert out["status"] == "needs_approval" and "Kichik Xodim" in asked[0] and not ChecklistRunTask.objects.exists()
    done = vazifalar.agent_tool(hr, None, {"action": "create", "who": "Kichik", "name": "Formani toʻldirish",
                                           "due": "2027-01-05"}, "H.B.B", True, propose)
    task = ChecklistRunTask.objects.get(id=done["task"]["id"])
    assert done["task"]["source"] == "agent" and task.created_by_agent == "H.B.B" and task.due_date == date(2027, 1, 5)
    assert vazifalar.agent_tool(hr, None, {"action": "list", "source": "agent"}, "H.B.B", False, propose)["found"] == 1
    assert "several" in vazifalar.agent_tool(hr, None, {"action": "create", "who": "Xodim", "name": "x"}, "", True, propose)["error"]
    # the trainee: only their own, and closing it needs no approval
    own = vazifalar.agent_tool(None, world.junior, {"action": "list"}, "Suhayl", False, propose)
    assert own["only_own"] and [t["task"] for t in own["tasks"]] == ["Formani toʻldirish"]
    assert vazifalar.agent_tool(None, world.junior, {"action": "create", "who": "Kichik", "name": "x"}, "", True, propose)["refused"]
    assert vazifalar.agent_tool(None, world.lead, {"action": "done", "task": str(task.id)}, "", False, propose)["refused"]
    assert vazifalar.agent_tool(None, world.junior, {"action": "done", "task": str(task.id)}, "", False, propose)["done"]
    assert vazifalar.agent_tool(None, None, {"action": "list"}, "", False, propose)["refused"]
