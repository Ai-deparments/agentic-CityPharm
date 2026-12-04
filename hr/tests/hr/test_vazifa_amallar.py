"""Vazifalar, the owner's notes of 03.12: a task opened and edited in its panel (with a journal of who changed what),
many tasks changed at once (one request, one transaction, the right checked on every task, «done N, skipped M why»),
«Bekor qilish» that puts a batch back, the archive (no reminders, not in the rating, not overdue) and «Botda eslatish»."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from hrapp.apps.hr.documents import vazifalar
from hrapp.apps.hr.documents.models import ChecklistRun, ChecklistRunTask, ChecklistTaskEvent
from hrapp.runtime.clock import company_date
from tests.hr.test_documents import (Browser, _files_in_tmp, _fresh_throttle, account, admin, employee,  # noqa: F401
                                     role, world)                                     # fixtures
from tests.hr.test_vazifalar import _no_lessons, bind, templates                          # noqa: F401

pytestmark = pytest.mark.django_db


def give(admin: Browser, name: str, who, about=None, due=None) -> dict:
    body = {"name": name, "assigneeId": who.legacy_id, "aboutId": about.legacy_id if about else None,
            "dueDate": due.isoformat() if due else None}
    r = admin.post("checklists/tasks/create", body)
    assert r.status_code == 201, r.content
    return r.json()


def template_task(admin: Browser, world) -> ChecklistRunTask:
    ids = templates(admin)
    r = admin.post("checklists/runs/start", {"employeeId": world.junior.legacy_id, "templateId": ids["onboarding"]})
    assert r.status_code == 201, r.content
    return ChecklistRunTask.objects.filter(run_id=r.json()["id"]).order_by("id").first()


# ------------------------------------------------------------------ one task: the panel

def test_the_panel_shows_a_task_saves_it_and_keeps_a_journal(admin, world):
    task = give(admin, "Shartnoma", world.lead, world.junior, company_date() + timedelta(days=3))
    one = admin.get(f"checklists/tasks/{task['id']}").json()
    assert one["task"]["name"] == "Shartnoma" and one["task"]["status"] == "open" and one["task"]["deletable"]
    assert one["can"] == {"edit": True, "status": True, "comment": True, "delete": True, "about": True,
                         "archive": True}
    assert [e["kind"] for e in one["events"]] == ["created"]
    new_due = (company_date() + timedelta(days=10)).isoformat()
    r = admin.post(f"checklists/tasks/{task['id']}/edit", {"name": "Shartnomani imzolash", "dueDate": new_due,
                                                           "assigneeId": world.other.legacy_id, "status": "done",
                                                           "comment": "Imzolandi"})
    assert r.status_code == 200, r.content
    out = r.json()
    assert out["task"]["status"] == "done" and out["task"]["dueDate"] == new_due and out["task"]["assigneeName"] == "Begona Xodim"
    assert out["batch"]
    edit = next(e for e in out["events"] if e["kind"] == "edit")
    fields = {line["field"]: line for line in edit["lines"]}
    assert fields["assignee"]["before"] == "Rahbar Xodim" and fields["assignee"]["after"] == "Begona Xodim"
    assert fields["status"]["after"] == "done" and fields["due"]["after"] == new_due and fields["name"]["before"] == "Shartnoma"
    assert out["events"][0]["kind"] == "comment" and out["events"][0]["text"] == "Imzolandi" and out["events"][0]["by"]
    # the same form sent back unchanged: nothing new in the journal
    again = admin.post(f"checklists/tasks/{task['id']}/edit", {"name": "Shartnomani imzolash", "dueDate": new_due,
                                                               "assigneeId": world.other.legacy_id, "status": "done"}).json()
    assert again["batch"] == "" and len(again["events"]) == len(out["events"])
    assert admin.post(f"checklists/tasks/{task['id']}/edit", {"status": "nima"}).status_code == 400


def test_without_the_right_one_only_looks_and_the_assignee_only_marks_done(admin, world):
    task = give(admin, "Kuzatuvchiga", world.viewer, world.junior)
    viewer = Browser("hrviewer")                              # view only, ALL — and the task's own assignee
    one = viewer.get(f"checklists/tasks/{task['id']}").json()
    assert one["can"] == {"edit": False, "status": True, "comment": True, "delete": False, "about": False,
                         "archive": False}
    assert viewer.post(f"checklists/tasks/{task['id']}/edit", {"name": "Boshqa nom"}).status_code == 403
    assert viewer.post(f"checklists/tasks/{task['id']}/edit", {"status": "archived"}).status_code == 403
    r = viewer.post(f"checklists/tasks/{task['id']}/edit", {"name": "Kuzatuvchiga", "status": "done"})   # the form back as it was
    assert r.status_code == 200 and r.json()["task"]["status"] == "done"
    other = give(admin, "Boshqaniki", world.lead, world.junior)
    looks = viewer.get(f"checklists/tasks/{other['id']}").json()
    assert not any(looks["can"].values())
    assert viewer.post(f"checklists/tasks/{other['id']}/edit", {"status": "done"}).status_code == 403
    assert viewer.post(f"checklists/tasks/{other['id']}/comment", {"text": "salom"}).status_code == 403
    lead = Browser("hrlead")                                  # TEAM: herself and her report — «other» is not hers
    outside = give(admin, "Tashqarida", world.other, world.other)
    assert lead.get(f"checklists/tasks/{outside['id']}").status_code == 404
    assert lead.post(f"checklists/tasks/{outside['id']}/edit", {"status": "done"}).status_code == 404
    mine = give(admin, "Jamoada", world.junior, world.junior)
    assert lead.post(f"checklists/tasks/{mine['id']}/edit", {"assigneeId": world.other.legacy_id}).status_code == 404   # out of scope
    role("nothing_v", ["monitor.view"], "SELF")
    account("oddiy", "nothing_v", world.member)
    assert Browser("oddiy").get(f"checklists/tasks/{task['id']}").status_code == 403


def test_about_whom_moves_only_a_task_given_by_hand(admin, world):
    task = give(admin, "Qoʻlda", world.lead, world.junior)
    r = admin.post(f"checklists/tasks/{task['id']}/edit", {"aboutId": world.other.legacy_id})
    assert r.status_code == 200 and r.json()["task"]["aboutName"] == "Begona Xodim"
    run = ChecklistRunTask.objects.get(id=task["id"]).run
    assert run.kind == "manual" and run.employee_id == world.other.id
    tpl = template_task(admin, world)
    assert admin.post(f"checklists/tasks/{tpl.id}/edit", {"aboutId": world.other.legacy_id}).status_code == 403
    assert admin.post(f"checklists/tasks/{tpl.id}/edit", {"name": "Yangi nom"}).status_code == 200


# ------------------------------------------------------------------ many at once

def test_bulk_one_request_checks_every_task_and_says_what_was_skipped(admin, world):
    a = give(admin, "Bir", world.junior, world.junior)
    b = give(admin, "Ikki", world.lead, world.junior)
    c = give(admin, "Uch", world.other, world.other)
    week = (company_date() + timedelta(days=7)).isoformat()
    r = admin.post("checklists/tasks/bulk", {"action": "due", "ids": [a["id"], b["id"], c["id"], 999999], "dueDate": week})
    assert r.status_code == 200, r.content
    out = r.json()
    assert out["done"] == 3 and out["skipped"] == [{"id": 999999, "name": "", "why": "not_found"}] and out["batch"]
    assert set(ChecklistRunTask.objects.filter(id__in=[a["id"], b["id"], c["id"]]).values_list("due_date", flat=True)) == \
        {company_date() + timedelta(days=7)}
    assert ChecklistTaskEvent.objects.filter(batch=out["batch"]).count() == 3
    # the team lead: her report's task is changed, her own is not archived by herself, «other»'s is not even seen
    lead = Browser("hrlead")
    out = lead.post("checklists/tasks/bulk", {"action": "archive", "ids": [a["id"], b["id"], c["id"]]}).json()
    assert out["done"] == 1 and [(s["id"], s["why"]) for s in out["skipped"]] == [(b["id"], "forbidden"), (c["id"], "not_found")]
    later = (company_date() + timedelta(days=8)).isoformat()                                  # her own task: other changes yes
    assert lead.post("checklists/tasks/bulk", {"action": "due", "ids": [b["id"]], "dueDate": later}).json()["done"] == 1
    # view only: nothing changes — except marking one's own task done
    mine = give(admin, "Meniki", world.viewer, world.junior)
    viewer = Browser("hrviewer")
    out = viewer.post("checklists/tasks/bulk", {"action": "done", "ids": [c["id"], mine["id"]]}).json()
    assert out["done"] == 1 and out["skipped"] == [{"id": c["id"], "name": "Uch", "why": "forbidden"}]
    out = viewer.post("checklists/tasks/bulk", {"action": "archive", "ids": [mine["id"]]}).json()
    assert out["done"] == 0 and out["skipped"][0]["why"] == "forbidden" and out["batch"] == ""
    # already so; closed ones take no new date; requests that are wrong as a whole change nothing
    out = admin.post("checklists/tasks/bulk", {"action": "done", "ids": [mine["id"]]}).json()
    assert out["skipped"][0]["why"] == "already"
    assert admin.post("checklists/tasks/bulk", {"action": "due", "ids": [mine["id"]], "dueDate": week}).json()["skipped"][0]["why"] == "closed"
    assert admin.post("checklists/tasks/bulk", {"action": "fly", "ids": [a["id"]]}).status_code == 400
    assert admin.post("checklists/tasks/bulk", {"action": "due", "ids": [a["id"]], "dueDate": "ertaga"}).status_code == 400
    assert admin.post("checklists/tasks/bulk", {"action": "done", "ids": []}).status_code == 400
    assert admin.post("checklists/tasks/bulk", {"action": "done", "ids": list(range(1, 502))}).status_code == 400
    assert lead.post("checklists/tasks/bulk", {"action": "assignee", "ids": [b["id"]], "assigneeId": world.other.legacy_id}).status_code == 404
    role("nothing_b", ["monitor.view"], "SELF")
    account("oddiy", "nothing_b", world.member)
    assert Browser("oddiy").post("checklists/tasks/bulk", {"action": "done", "ids": [a["id"]]}).status_code == 403


def test_a_new_assignee_in_bulk_is_told_afresh(admin, world):
    a = give(admin, "Bir", world.junior, world.junior)
    ChecklistRunTask.objects.filter(id=a["id"]).update(notified_at=timezone.now())
    out = admin.post("checklists/tasks/bulk", {"action": "assignee", "ids": [a["id"]], "assigneeId": world.lead.legacy_id}).json()
    assert out["done"] == 1
    task = ChecklistRunTask.objects.get(id=a["id"])
    assert task.assignee_id == world.lead.id and task.notified_at is None and task.assignee_mode == "SPECIFIC"


def test_only_a_task_given_by_hand_is_deleted_and_undo_puts_it_back(admin, world):
    tpl = template_task(admin, world)
    hand = give(admin, "Qoʻlda", world.lead, world.junior)
    out = admin.post("checklists/tasks/bulk", {"action": "delete", "ids": [tpl.id, hand["id"]]}).json()
    assert out["done"] == 1 and out["skipped"] == [{"id": tpl.id, "name": tpl.name, "why": "template"}]
    assert not ChecklistRunTask.objects.filter(id=hand["id"]).exists() and ChecklistRunTask.objects.filter(id=tpl.id).exists()
    back = admin.post("checklists/tasks/undo", {"batch": out["batch"]})
    assert back.status_code == 200 and back.json()["done"] == 1
    task = ChecklistRunTask.objects.get(id=hand["id"])                   # the same id, the same run
    assert task.name == "Qoʻlda" and task.run_id == hand["runId"] and task.assignee_id == world.lead.id
    kinds = [e["kind"] for e in admin.get(f"checklists/tasks/{hand['id']}").json()["events"]]
    assert kinds[:2] == ["undo", "delete"]                               # the journal outlived the deletion
    assert admin.post("checklists/tasks/bulk", {"action": "archive", "ids": [tpl.id]}).json()["done"] == 1


# ------------------------------------------------------------------ «Bekor qilish»

def test_undo_puts_back_only_what_the_batch_changed_only_for_its_author_and_not_over_newer_changes(admin, world):
    old = company_date() + timedelta(days=2)
    a = give(admin, "Bir", world.junior, world.junior, old)
    b = give(admin, "Ikki", world.junior, world.junior, old)
    week = (company_date() + timedelta(days=7)).isoformat()
    batch = admin.post("checklists/tasks/bulk", {"action": "due", "ids": [a["id"], b["id"]], "dueDate": week}).json()["batch"]
    lead = Browser("hrlead")
    assert lead.post("checklists/tasks/undo", {"batch": batch}).status_code == 403          # not hers
    admin.post(f"checklists/tasks/{b['id']}/edit", {"dueDate": (company_date() + timedelta(days=30)).isoformat()})
    out = admin.post("checklists/tasks/undo", {"batch": batch}).json()
    assert out["done"] == 1 and out["skipped"] == [{"id": b["id"], "why": "changed"}]
    assert ChecklistRunTask.objects.get(id=a["id"]).due_date == old
    assert ChecklistRunTask.objects.get(id=b["id"]).due_date == company_date() + timedelta(days=30)   # the newer change stands
    assert admin.post("checklists/tasks/undo", {"batch": batch}).status_code == 409           # once
    assert admin.post("checklists/tasks/undo", {"batch": "yoq"}).status_code == 404
    late = admin.post("checklists/tasks/bulk", {"action": "archive", "ids": [a["id"]]}).json()["batch"]
    ChecklistTaskEvent.objects.filter(batch=late).update(at=timezone.now() - timedelta(hours=1))
    assert admin.post("checklists/tasks/undo", {"batch": late}).status_code == 409           # too late


def test_undo_of_done_reopens_and_the_run_status_follows(admin, world):
    a = give(admin, "Yolgʻiz", world.junior, world.junior)
    out = admin.post("checklists/tasks/bulk", {"action": "done", "ids": [a["id"]]}).json()
    run = ChecklistRun.objects.get(id=a["runId"])
    assert run.status == "COMPLETED"
    admin.post("checklists/tasks/undo", {"batch": out["batch"]})
    task = ChecklistRunTask.objects.get(id=a["id"])
    run.refresh_from_db()
    assert not task.completed and task.completed_at is None and run.status == "NOT_STARTED"


# ------------------------------------------------------------------ the archive and «Botda eslatish»

def test_archived_tasks_leave_the_lists_the_counts_the_reminders_and_the_rating(admin, world):
    from hrapp.apps.hr.reyting.providers.vazifalar import collect_tasks
    bind(world.junior, 7101)
    today = company_date()
    day = today.replace(day=1) if today.day > 2 else today - timedelta(days=3)
    late = give(admin, "Kechikkan", world.junior, world.junior, day)
    keep = give(admin, "Qolgan", world.junior, world.junior, today + timedelta(days=1))
    ChecklistRunTask.objects.filter(id=late["id"]).update(notified_at=timezone.now())
    assert admin.get("checklists/tasks").json()["summary"]["overdue"] == 1
    out = admin.post("checklists/tasks/bulk", {"action": "archive", "ids": [late["id"]]}).json()
    assert out["done"] == 1
    listed = admin.get("checklists/tasks").json()
    assert [t["name"] for t in listed["items"]] == ["Qolgan"] and listed["summary"] == {"open": 1, "overdue": 0, "doneWeek": 0}
    assert [t["name"] for t in admin.get("checklists/tasks", state="all").json()["items"]] == ["Qolgan"]
    arch = admin.get("checklists/tasks", state="archived").json()["items"]
    assert [(t["name"], t["status"], t["overdue"]) for t in arch] == [("Kechikkan", "archived", False)]
    ctx = type("Ctx", (), {"ids": [world.junior.id], "month": day.replace(day=1), "cutoff": today, "today": today})()
    assert {f["key"]: f["value"] for f in (collect_tasks(ctx)[world.junior.id].facts or [])}.get("due", 0) == 0
    sent = []
    tell = lambda tid, text, buttons: sent.append((tid, text)) or True                       # noqa: E731
    ChecklistRunTask.objects.filter(id=late["id"]).update(notified_at=None)
    vazifalar.notify_new(tell)
    assert [t for _, t in sent if "Kechikkan" in t] == []                                      # archived: never told
    assert [t["name"] for t in vazifalar.tma_list(world.junior)["open"]] == ["Qolgan"]
    # «Qayta ochish» brings it back
    assert admin.post("checklists/tasks/bulk", {"action": "reopen", "ids": [late["id"]]}).json()["done"] == 1
    assert ChecklistRunTask.objects.get(id=late["id"]).archived_at is None


def test_remind_now_goes_through_the_bots_minute_job_once(admin, world):
    bind(world.junior, 7201)
    a = give(admin, "Eslat", world.junior, world.junior)
    b = give(admin, "Telegramsiz", world.lead, world.junior)
    sent = []
    tell = lambda tid, text, buttons: sent.append((tid, text, buttons)) or True               # noqa: E731
    assert vazifalar.notify_new(tell) == 1                                                       # the first message
    out = admin.post("checklists/tasks/bulk", {"action": "remind", "ids": [a["id"], b["id"]]}).json()
    assert out["done"] == 1 and out["skipped"] == [{"id": b["id"], "name": "Telegramsiz", "why": "no_telegram"}]
    assert ChecklistRunTask.objects.get(id=a["id"]).remind_asked_at is not None
    assert vazifalar.notify_new(tell) == 1
    tid, text, buttons = sent[-1]
    assert tid == 7201 and "Eslatma" in text and "Eslat" in text and buttons[0][0]["arg"] == f"{a['id']}.d"
    assert ChecklistRunTask.objects.get(id=a["id"]).remind_asked_at is None
    assert vazifalar.notify_new(tell) == 0                                                       # once
    assert admin.post("checklists/tasks/undo", {"batch": out["batch"]}).json()["skipped"][0]["why"] == "changed"   # already sent


def test_the_bot_closing_a_task_is_in_its_journal(admin, world):
    bind(world.junior, 7301)
    a = give(admin, "Botdan", world.junior, world.junior)
    vazifalar.press({"chat_kind": "private", "telegram_id": 7301, "arg": f"{a['id']}.d", "person": {"language": "uz"}})
    events = admin.get(f"checklists/tasks/{a['id']}").json()["events"]
    assert events[0]["kind"] == "done" and events[0]["by"] == "Kichik Xodim"


def test_the_way_back_over_0042_is_refused_while_tasks_are_archived(admin, world):
    from importlib import import_module

    from django.apps import apps
    from django.db.migrations.exceptions import IrreversibleError
    guard = import_module("hrapp.apps.hr.migrations.0042_vazifa_arxiv_jurnal").refuse_over_archived
    a = give(admin, "Arxivda", world.junior, world.junior)
    guard(apps, None)                                                         # nothing archived: the way back is open
    admin.post("checklists/tasks/bulk", {"action": "archive", "ids": [a["id"]]})
    with pytest.raises(IrreversibleError):
        guard(apps, None)


# ------------------------------------------------------------------ the critic's findings (03.12)

def test_the_old_delete_button_does_not_delete_a_templates_task(admin, world):
    tpl = template_task(admin, world)
    r = admin.post(f"checklists/tasks/{tpl.id}/delete")
    assert r.status_code == 409 and r.json()["code"] == "template"
    assert ChecklistRunTask.objects.filter(id=tpl.id).exists()
    manual = give(admin, "Qoʻlda", world.lead, world.junior)
    assert admin.post(f"checklists/tasks/{manual['id']}/delete").status_code == 200
    assert not ChecklistRunTask.objects.filter(id=manual["id"]).exists()


def test_a_lead_does_not_archive_her_own_task_out_of_the_rating(admin, world):
    own = give(admin, "Kechikdi", world.lead, world.junior, company_date() - timedelta(days=3))
    theirs = give(admin, "Xodimniki", world.junior, world.junior, company_date() - timedelta(days=3))
    lead = Browser("hrlead")                                   # TEAM + edit: her report's task yes, her own no
    assert lead.get(f"checklists/tasks/{own['id']}").json()["can"]["archive"] is False
    out = lead.post("checklists/tasks/bulk", {"action": "archive", "ids": [own["id"], theirs["id"]]}).json()
    assert out["done"] == 1 and [(s["id"], s["why"]) for s in out["skipped"]] == [(own["id"], "forbidden")]
    assert ChecklistRunTask.objects.get(id=own["id"]).archived_at is None
    assert lead.post(f"checklists/tasks/{own['id']}/edit", {"status": "archived"}).status_code == 403
    assert admin.post("checklists/tasks/bulk", {"action": "archive", "ids": [own["id"]]}).json()["done"] == 1   # HR (ALL) may


def test_the_archive_does_not_count_in_a_runs_progress_nor_close_a_run_with_nothing_done(admin, world):
    from hrapp.apps.hr.documents import services
    a = give(admin, "Bir", world.junior, world.junior)
    b = give(admin, "Ikki", world.junior, world.junior)
    admin.post("checklists/tasks/bulk", {"action": "done", "ids": [a["id"]]})
    admin.post("checklists/tasks/bulk", {"action": "archive", "ids": [b["id"]]})
    run = ChecklistRun.objects.get(id=a["runId"])
    j = services.run_json(run)
    assert run.status == "COMPLETED" and (j["done"], j["total"], j["percent"]) == (1, 1, 100)
    tpl = template_task(admin, world)
    ids = list(ChecklistRunTask.objects.filter(run_id=tpl.run_id).values_list("id", flat=True))
    assert admin.post("checklists/tasks/bulk", {"action": "archive", "ids": ids}).json()["done"] == len(ids)
    assert ChecklistRun.objects.get(id=tpl.run_id).status == "NOT_STARTED"     # nothing done: not «completed»


def test_the_assignee_undoes_her_own_done_from_the_panel(admin, world):
    task = give(admin, "Kuzatuvchiga", world.viewer, world.junior)
    viewer = Browser("hrviewer")                               # view only, the task's assignee
    batch = viewer.post(f"checklists/tasks/{task['id']}/edit", {"status": "done"}).json()["batch"]
    out = viewer.post("checklists/tasks/undo", {"batch": batch}).json()
    assert out["done"] == 1 and not ChecklistRunTask.objects.get(id=task["id"]).completed


def test_an_archived_task_is_not_closed_by_the_bot_the_mini_app_or_the_old_button(admin, world):
    bind(world.junior, 7401)
    a = give(admin, "Arxivlangan", world.junior, world.junior)
    b = give(admin, "Arxiv2", world.junior, world.junior)
    assert admin.post("checklists/tasks/bulk", {"action": "archive", "ids": [a["id"], b["id"]]}).json()["done"] == 2
    said = vazifalar.press({"chat_kind": "private", "telegram_id": 7401, "arg": f"{a['id']}.d", "person": {"language": "uz"}})
    assert "arxiv" in said["text"].lower()
    assert vazifalar.tma_done(world.junior, b["id"])[1] == 409
    assert admin.post(f"checklists/tasks/{a['id']}/complete", {"completed": True}).status_code == 409
    assert not ChecklistRunTask.objects.filter(id__in=[a["id"], b["id"]], completed=True).exists()


def test_the_old_update_button_does_not_bring_an_archived_task_back(admin, world):
    a = give(admin, "Eski tugma", world.junior, world.junior)
    admin.post("checklists/tasks/bulk", {"action": "archive", "ids": [a["id"]]})
    assert admin.post(f"checklists/tasks/{a['id']}/update", {"name": "Yangi nom"}).status_code == 200
    task = ChecklistRunTask.objects.get(id=a["id"])
    assert task.name == "Yangi nom" and task.archived_at is not None


def test_the_journal_does_not_name_a_person_the_lead_cannot_see(admin, world):
    task = give(admin, "Koʻchadi", world.junior, world.other)          # about someone outside the lead's team
    admin.post(f"checklists/tasks/{task['id']}/edit", {"aboutId": world.junior.legacy_id})
    events = Browser("hrlead").get(f"checklists/tasks/{task['id']}").json()["events"]
    about = next(line for e in events if e["kind"] == "edit" for line in e["lines"] if line["field"] == "about")
    assert about["before"] == "" and about["after"]
