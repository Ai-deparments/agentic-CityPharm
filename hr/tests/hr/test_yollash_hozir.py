"""«Hozir yubor / Отправить сейчас» (the owner, 2026-11-27: «если человек сказал пиши — он несмотря на время напишет»).

A first message a person asked for now is sent in the quiet hours and the hard night; a plain approval and AUTO still
wait for the morning; every other rule (the caps, the gap, the pause after a failure, the timezone, a "no", one first
message per person, a closed vacancy) holds a «now» message exactly as any other.
"""

from __future__ import annotations

from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command

from hrapp.apps.hr.recruitment.models import JobStatus
from hrapp.apps.hr.recruitment.yollash import outreach, records
from hrapp.apps.hr.recruitment.yollash.tg_account import SendRefused
from hrapp.apps.hr.recruitment.yollash_models import (CandidateCard, OutreachContact, OutreachMessage, OutreachMode,
                                                        OutreachStatus, RecruitingEvent)
from hrapp.apps.operations.models import AuditEntry

from test_recruitment import _fresh_throttle, account, browser, post  # noqa: F401 (an autouse fixture)
from test_yollash import FakeAccount, _company_clock, at, job, open_vacancy, started  # noqa: F401

pytestmark = pytest.mark.django_db


def person(i: int, *, vacancy=None) -> OutreachMessage:
    """A reserve card found on Telegram, with its first message drafted (waiting for HR)."""
    c = outreach._reserve_card(origin="TELEGRAM", ref=f"tg:hz:{i}", url="", first_name="", headline="Kassir",
                               username=f"hozir_{i}_x")
    if vacancy is not None:
        CandidateCard.objects.filter(candidate=c).update(vacancy=vacancy)
    return outreach.draft(c, None)


def test_hozir_goes_at_night_and_a_plain_approval_waits_for_the_morning(started):
    plain, now = person(1), person(2)
    outreach.approve([plain.id], None)                                  # approved first: an ordinary approval
    assert outreach.send_now([now.id], None, by="test") == 1
    now.refresh_from_db()
    assert now.status == OutreachStatus.APPROVED and now.hozir_at is not None and now.approved_at is not None
    acc = FakeAccount({})
    assert outreach.send_due(acc, at(23)) == "sent"                     # the hard night does not hold «now»
    assert acc.sent == [("@hozir_2_x", now.text)]
    assert outreach.send_due(acc, at(23, 30)) == "quiet hours"          # the plain one waits
    assert outreach.send_due(acc, at(3)) == "quiet hours" and outreach.send_due(acc, at(7, 59)) == "quiet hours"
    assert OutreachMessage.objects.get(id=plain.id).status == OutreachStatus.APPROVED
    assert outreach.send_due(acc, at(10) + timedelta(days=1)) == "sent" and acc.sent[-1][0] == "@hozir_1_x"
    sent = RecruitingEvent.objects.filter(kind="outreach.sent").order_by("id")
    assert [e.detail for e in sent] == ["hozir", ""]
    assert RecruitingEvent.objects.filter(kind="outreach.hozir", message_id=now.id, detail="test").exists()


def test_a_plain_approval_and_auto_never_go_at_night(started):
    s = records.settings()
    s.outreach_mode = OutreachMode.AUTO
    s.save()
    auto = outreach.draft(outreach._reserve_card(origin="TELEGRAM", ref="tg:hz:a", url="", first_name="",
                                                 headline="Kassir", username="auto_hz"), None)
    assert auto.status == OutreachStatus.APPROVED and auto.hozir_at is None
    acc = FakeAccount({})
    for hour in (21, 22, 0, 3, 7):
        assert outreach.send_due(acc, at(hour)) == "quiet hours"
    assert acc.sent == [] and outreach.send_due(acc, at(9, 30)) == "sent"


def test_hozir_from_the_cabinet_approves_a_draft_and_names_who_pressed(started):
    msg = person(3)
    hr = account("hr_hozir", "hr.recruitment.view", "hr.recruitment.edit")
    web = browser("hr_hozir")
    assert post(web, "outreach/hozir", {"ids": [msg.id]}).json() == {"sent_now": 1}
    msg.refresh_from_db()
    assert msg.status == OutreachStatus.APPROVED and msg.hozir_by_id == hr.id and msg.approved_by_id == hr.id
    assert RecruitingEvent.objects.filter(kind="outreach.hozir", message_id=msg.id, detail=f"user {hr.id}").exists()
    assert AuditEntry.objects.filter(kind="hr.recruitment.outreach_hozir").exists()
    viewer = account("hr_hozir_v", "hr.recruitment.view")
    assert post(browser("hr_hozir_v"), "outreach/hozir", {"ids": [msg.id]}).status_code == 403
    assert viewer.id != hr.id
    row = post(web, "outreach/hozir", {"ids": [msg.id]})                 # pressed twice: still one message
    assert row.status_code == 200 and OutreachMessage.objects.filter(status=OutreachStatus.APPROVED).count() == 1
    assert outreach.send_due(FakeAccount({}), at(2)) == "sent"
    assert post(web, "outreach/hozir", {"ids": [msg.id]}).json() == {"sent_now": 0}    # already sent: nothing


def test_the_caps_the_gap_the_pause_and_the_timezone_still_hold_hozir(started, monkeypatch):
    first, second, third = person(4), person(5), person(6)
    outreach.send_now([first.id, second.id, third.id], None)
    acc = FakeAccount({})
    assert outreach.send_due(acc, at(23)) == "sent"
    sent_at = OutreachMessage.objects.get(status=OutreachStatus.SENT).sent_at
    assert outreach.send_due(acc, sent_at + timedelta(seconds=30)) == "gap"
    s = records.settings()
    s.per_hour = 1
    s.save()
    assert outreach.send_due(acc, sent_at + timedelta(minutes=5)) == "limit"
    s.per_hour, s.per_day = 10, 1
    s.save()
    assert outreach.send_due(acc, sent_at + timedelta(minutes=20)) == "limit"    # the company day's cap
    s.per_day = 30
    s.save()

    class Refusing(FakeAccount):
        def send(self, peer, text):
            raise SendRefused("PeerFloodError")

    later = sent_at + timedelta(hours=1, minutes=5)
    assert outreach.send_due(Refusing({}), later) == "failed"
    assert outreach.send_due(acc, later + timedelta(minutes=10)) == "paused after a failure"
    monkeypatch.delenv("COMPANY_TIMEZONE")
    assert outreach.send_due(acc, later + timedelta(hours=1)) == "no timezone"
    assert len(acc.sent) == 1


def test_a_no_and_a_closed_vacancy_still_stop_hozir(started):
    said_no = person(7)
    OutreachContact.objects.filter(id=said_no.contact_id).update(declined_at=records.now())   # they said no
    assert outreach.send_now([said_no.id], None) == 0
    said_no.refresh_from_db()
    assert said_no.status == OutreachStatus.BLOCKED and said_no.hozir_at is None

    vac = open_vacancy("Kassir")
    closed_later = person(8, vacancy=vac)
    assert outreach.send_now([closed_later.id], None) == 1
    vac.status = JobStatus.CLOSED
    vac.save()
    acc = FakeAccount({})
    assert outreach.send_due(acc, at(23)) == "blocked: vacancy closed" and acc.sent == []
    assert not OutreachMessage.objects.filter(id=closed_later.id, status__in=["SENDING", "SENT"]).exists()

    stopped = person(9)
    outreach.send_now([stopped.id], None)
    OutreachContact.objects.filter(id=stopped.contact_id).update(declined_at=records.now())   # a "no" after the press
    assert outreach.send_due(acc, at(23, 5)).startswith("blocked") and acc.sent == []


def test_one_first_message_per_person_holds_for_hozir(started):
    msg = person(10)
    outreach.send_now([msg.id], None)
    acc = FakeAccount({})
    assert outreach.send_due(acc, at(1)) == "sent"
    with pytest.raises(outreach.Refused):                               # never a second first message
        outreach.draft(msg.candidate, None)
    assert outreach.send_now([msg.id], None) == 0 and len(acc.sent) == 1


def test_auto_off_keeps_a_hozir_message_and_the_admin_command_marks_one(started):
    s = records.settings()
    s.outreach_mode = OutreachMode.AUTO
    s.save()
    marked = outreach.draft(outreach._reserve_card(origin="TELEGRAM", ref="tg:hz:b", url="", first_name="",
                                                   headline="Kassir", username="auto_hz_b"), None)
    assert marked.status == OutreachStatus.APPROVED and marked.approved_by_id is None
    out = StringIO()
    call_command("hr_hozir", str(marked.id), "999999", stdout=out)       # the admin's way for a message (id 68 on prod)
    text = out.getvalue()
    assert f"{marked.id}: APPROVED → APPROVED, hozir" in text and "999999: no such message" in text and "marked: 1" in text
    assert RecruitingEvent.objects.filter(kind="outreach.hozir", message_id=marked.id, detail="admin command").exists()
    outreach.auto_off()                                                 # AUTO switched off: «now» is a person's word
    assert OutreachMessage.objects.get(id=marked.id).status == OutreachStatus.APPROVED
    hr = account("hr_cmd", "hr.recruitment.view")
    draft = person(11)
    call_command("hr_hozir", str(draft.id), "--by", "hr_cmd", stdout=StringIO())
    draft.refresh_from_db()
    assert draft.status == OutreachStatus.APPROVED and draft.hozir_by_id == hr.id
    from django.core.management.base import CommandError
    with pytest.raises(CommandError):
        call_command("hr_hozir", str(draft.id), "--by", "nobody_here", stdout=StringIO())


def test_the_hr_agent_write_to_them_is_a_person_saying_now(started):
    """«unga yoz» / «напиши ему» to the HR agent from someone who may decide: sent now, the night included."""
    from hrapp.apps.hr.agents import full
    c = outreach._reserve_card(origin="TELEGRAM", ref="tg:hz:ag", url="", first_name="", headline="Kassir",
                               username="agent_hz")
    out = full.write_to_candidate(full.Access(True), f"K-{c.id}", approved=False)
    assert out["done"] is True and out["status"] == OutreachStatus.APPROVED
    msg = OutreachMessage.objects.get(candidate=c)
    assert msg.hozir_at is not None
    assert RecruitingEvent.objects.filter(kind="outreach.hozir", message_id=msg.id, detail="agent").exists()
    assert outreach.send_due(FakeAccount({}), at(23, 40)) == "sent"


def test_hr_switches_the_quiet_hours_and_the_hard_night_and_the_caps_still_hold(started):
    """HR decides when the recruiter writes (27.11): any window, the window off, the hard night off."""
    msg = person(20)
    outreach.approve([msg.id], None)                                     # an ordinary approval, not «now»
    hr = account("hr_sw", "hr.recruitment.view", "hr.recruitment.edit")
    web = browser("hr_sw")
    got = post(web, "bot/settings", {"quietFrom": "13:00", "quietTo": "14:00"}).json()   # one hour is fine now
    assert got["quietOn"] is True and got["hardNightOn"] is True and hr.id
    acc = FakeAccount({})
    assert outreach.send_due(acc, at(13, 30)) == "quiet hours"           # inside HR's own short window
    assert outreach.send_due(acc, at(23)) == "quiet hours"               # the hard night, on by default
    assert post(web, "bot/settings", {"quietOn": "no"}).status_code == 400
    got = post(web, "bot/settings", {"hardNightOn": False}).json()
    assert got["hardNightOn"] is False and records.settings().hard_night_on is False
    assert outreach.send_due(acc, at(23)) == "sent"                      # the night off, 23:00 outside the window
    assert AuditEntry.objects.filter(kind="hr.recruitment.settings_saved").exists()

    other = person(21)
    outreach.approve([other.id], None)
    assert post(web, "bot/settings", {"quietOn": False}).json()["quietOn"] is False
    s = records.settings()
    s.per_hour = 1
    s.save()
    sent_at = OutreachMessage.objects.get(status=OutreachStatus.SENT).sent_at
    assert outreach.send_due(acc, sent_at + timedelta(minutes=10)) == "limit"   # the caps and the gap stay
    s.per_hour = 10
    s.save()
    assert outreach.send_due(acc, sent_at + timedelta(seconds=30)) == "gap"
    s.per_hour = 1
    s.save()
    assert outreach.send_due(acc, sent_at + timedelta(hours=1, minutes=1)) == "sent"   # 00:01: nothing holds it now
    assert outreach.counts(sent_at + timedelta(hours=2))["quietNow"] is False
