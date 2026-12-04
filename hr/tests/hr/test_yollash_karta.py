"""01.12: the candidate's card says everything in one place (holat.py), finds a Telegram by the phone through the
recruiter account (topish.py) and names the other cards of the same person (read only).

The owner's words: «почему тут не видно, что рекрутер написал ему и проводит собеседование, где его телеграм и
контакты … и на каком этапе он сейчас, и в реальном времени что делает с ним рекрутер … всё в одном месте»."""

from __future__ import annotations

import sys
import types
from datetime import date, time, timedelta

import pytest

from hrapp.apps.hr.recruitment.models import Candidate, Job, JobStatus
from hrapp.apps.hr.recruitment.yollash import cards, dialog, holat, outreach, records, topish
from hrapp.apps.hr.recruitment.yollash.tg_account import TelethonAccount
from hrapp.apps.hr.recruitment.yollash_models import (BotChat, CandidateCard, InterviewAnswer, InterviewInvite,
                                                        InterviewSession, InviteStatus, OutreachContact, OutreachMessage,
                                                        OutreachStatus, Origin, RecruitingEvent)

from test_recruitment import _fresh_throttle, account, browser, get, post  # noqa: F401 (an autouse fixture)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _company_clock(monkeypatch):
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")


def person(first="Sardorbek", phone="", origin=Origin.MANUAL, username="", uid=None, job=None, card=True):
    from hrapp.apps.hr.recruitment.services import today
    c = Candidate.objects.create(first_name=first, last_name="Buriboyev", phone=phone, email=f"{first.lower()}@example.uz",
                                 applied_at=today(), stage=records.applied_stage(), job=job)
    if card:
        CandidateCard.objects.create(candidate=c, origin=origin, telegram_username=username, telegram_user_id=uid)
    return c


@pytest.fixture
def job():
    return Job.objects.create(title="Sotuvchi", status=JobStatus.ACTIVE)


# ------------------------------------------------------------------ the API and its rights

def test_the_live_card_is_for_hr_viewers_only_and_any_candidate():
    c = person(phone="+998 90 123-45-67")
    bare = person(first="Qolda", phone="", card=False)            # added on the pipeline by hand: no recruiting card
    account("hr_view", "hr.recruitment.view")
    account("nobody", "hr.employees.view")
    seen = get(browser("hr_view"), f"cards/{c.id}/live")
    assert seen.status_code == 200, seen.content
    body = seen.json()
    assert body["contacts"]["phone"] == "+998 90 123-45-67" and body["contacts"]["email"] == "sardorbek@example.uz"
    assert body["status"]["code"] == "no_telegram" and body["contacts"]["lookupPossible"] is True
    assert body["refreshSeconds"] == holat.LIVE_SECONDS and body["hasCard"] is True
    assert get(browser("hr_view"), f"cards/{bare.id}/live").json()["hasCard"] is False
    assert get(browser("nobody"), f"cards/{c.id}/live").status_code == 403
    assert get(browser(), f"cards/{c.id}/live").status_code in (401, 403)
    assert get(browser("hr_view"), "cards/999999/live").status_code == 404


def test_find_telegram_needs_the_edit_right_and_a_phone():
    c = person(phone="901234567")
    no_phone = person(first="Telefonsiz")
    account("hr_view", "hr.recruitment.view")
    account("hr_edit", "hr.recruitment.view", "hr.recruitment.edit")
    assert post(browser("hr_view"), f"cards/{c.id}/telegram").status_code == 403
    editor = browser("hr_edit")
    r = post(editor, f"cards/{c.id}/telegram")
    assert r.status_code == 200, r.content
    assert r.json()["asked"] == "asked" and r.json()["status"]["code"] == "lookup"
    assert post(editor, f"cards/{c.id}/telegram").json()["asked"] == "already"
    assert post(editor, f"cards/{no_phone.id}/telegram").status_code == 409
    asked = RecruitingEvent.objects.get(kind=topish.ASKED, candidate=c)
    assert "901234567" not in asked.detail                       # never a phone in the log


# ------------------------------------------------------------------ the one status line

def test_the_status_line_follows_the_recruiters_work(job):
    c = person(phone="+998901112233", origin=Origin.TELEGRAM, username="sardorbek_b", uid=5501, job=job)
    card = c.card
    assert holat.overview(c)["status"]["code"] == "not_written"
    contact = outreach._contact(card)
    msg = OutreachMessage.objects.create(candidate=c, contact=contact, text="Salom", status=OutreachStatus.DRAFT)
    assert holat.overview(c)["status"]["code"] == "draft"
    OutreachMessage.objects.filter(id=msg.id).update(status=OutreachStatus.APPROVED, approved_at=records.now())
    assert holat.overview(c)["status"]["code"] == "queued"
    sent_at = records.now() - timedelta(hours=2)
    OutreachMessage.objects.filter(id=msg.id).update(status=OutreachStatus.SENT, sent_at=sent_at)
    now = holat.overview(c)
    assert now["status"]["code"] == "waiting_reply" and now["status"]["at"] == sent_at.isoformat()
    assert now["contacts"]["channel"] == "ACCOUNT" and now["contacts"]["telegramUsername"] == "sardorbek_b"

    talk = [dialog.turn(dialog.BOT, "Assalomu alaykum"), dialog.turn(dialog.PERSON, "Ha, qiziq", heard="x")]
    BotChat.objects.create(telegram_user_id=5501, chat_id=5501, consent_at=records.now(), state="ASK_JOB",
                           candidate=c, data={"talk": talk})
    now = holat.overview(c)
    assert now["status"]["code"] == "talking" and now["lastTurn"]["by"] == "person"
    assert [t["by"] for t in now["dialog"]] == ["bot", "person"] and now["dialog"][0]["channel"] == "ACCOUNT"

    session = InterviewSession.objects.create(candidate=c, job=job, started_at=records.now(), position=1, questions=[
        {"text": "Tajribangiz?", "criterion": "tajriba", "weight": 2}, {"text": "Qachon chiqasiz?"}, {"text": "Maosh?"}])
    InterviewAnswer.objects.create(session=session, position=0, question="Tajribangiz?", answer="2 yil savdo",
                                   points=3, max_points=4, rationale="Aniq")
    now = holat.overview(c)
    assert now["status"] == {"code": "interviewing", "k": 2, "n": 3, "at": session.started_at.isoformat()}
    rows = now["interview"]["questions"]
    assert [(q["position"], q["answered"], q["points"]) for q in rows] == [(1, True, 3), (2, False, None), (3, False, None)]
    assert rows[0]["answer"] == "2 yil savdo" and rows[0]["rationale"] == "Aniq" and rows[0]["criterion"] == "tajriba"

    InterviewSession.objects.filter(id=session.id).update(status="DONE", finished_at=records.now())
    assert holat.overview(c)["status"]["code"] == "interview_done"
    invite = InterviewInvite.objects.create(candidate=c, status=InviteStatus.TOLD)
    assert holat.overview(c)["status"]["code"] == "invite_pending"
    from hrapp.apps.hr.core.models import Office
    office = Office.objects.create(name="Chilonzor filiali")
    InterviewInvite.objects.filter(id=invite.id).update(status=InviteStatus.SENT, office=office, day=date(2026, 12, 3),
                                                        at=time(11, 30), sent_at=records.now())
    st = holat.overview(c)["status"]
    assert (st["code"], st["date"], st["time"], st["office"]) == ("invited", "2026-12-03", "11:30", "Chilonzor filiali")
    CandidateCard.objects.filter(id=card.id).update(decision="HIRED", decided_at=records.now())
    assert holat.overview(c)["status"]["code"] == "hired"


def test_the_card_page_carries_the_same_first_screen():
    c = person(phone="+998901112244")
    detail = cards.card_detail(c.id)
    assert detail["now"]["status"]["code"] == "no_telegram" and detail["dialog"] == []


def test_where_they_live_the_recruiter_s_view_and_a_moved_day_are_on_the_card():
    """The recruiter's own fields (merged 01.12): home_area, prefers, opinion (opinion.py: recommend + why) and an
    invitation the candidate asked to move (MOVE with wish_day)."""
    c = person(origin=Origin.TELEGRAM, username="onlayn_b", uid=5502)
    assert holat.overview(c)["opinion"] is None and holat.overview(c)["contacts"]["residence"] == ""
    CandidateCard.objects.filter(candidate=c).update(
        home_area="Sergeli", prefers="ONLINE",
        opinion={"strengths": ["Sotuv tajribasi"], "risks": ["Uzoqda yashaydi"], "recommend": "invite",
                 "why": "Kassada 2 yil ishlagan"})
    now = holat.overview(c)
    assert now["opinion"]["strengths"] == ["Sotuv tajribasi"] and now["opinion"]["risks"] == ["Uzoqda yashaydi"]
    assert now["opinion"]["recommendation"] == "invite" and now["opinion"]["summary"] == "Kassada 2 yil ishlagan"
    assert now["contacts"]["residence"] == "Sergeli" and now["contacts"]["prefers"] == "ONLINE"


# ------------------------------------------------------------------ duplicates

def test_the_same_phone_or_telegram_on_another_card_is_named_never_merged():
    bot_card = person(first="Sardorbek", phone="998901234567", origin=Origin.BOT, uid=7701)
    hr_card = person(first="Sardorbek", phone="+998 (90) 123-45-67")
    by_tg = person(first="Boshqa", origin=Origin.TELEGRAM, uid=7701)
    stranger = person(first="Begona", phone="+998 91 000 00 00")
    dups = holat.overview(hr_card)["duplicates"]
    assert [(d["id"], d["by"]) for d in dups] == [(bot_card.id, ["phone"])]
    mine = {d["id"]: d["by"] for d in holat.overview(bot_card)["duplicates"]}
    assert mine == {hr_card.id: ["phone"], by_tg.id: ["telegram"]}
    assert stranger.id not in mine and Candidate.objects.count() == 4          # nothing merged or deleted


# ------------------------------------------------------------------ the Telegram by phone

class FakeAccount:
    def __init__(self, answers):
        self.answers, self.asked = list(answers), []

    def find_by_phone(self, phone):
        self.asked.append(phone)
        out = self.answers.pop(0)
        if isinstance(out, BaseException):
            raise out
        return out


def test_a_lookup_finds_the_username_and_keeps_it_on_the_card(job):
    c = person(phone="90 123 45 67", job=job)
    assert topish.ask(c, by_user=None) == "asked"
    acc = FakeAccount([{"id": 4242, "username": "sardorbek_b"}])
    assert topish.tick(acc) == "found"
    assert acc.asked == ["+998901234567"]
    card = CandidateCard.objects.get(candidate=c)
    assert (card.telegram_username, card.telegram_user_id, card.origin) == ("sardorbek_b", 4242, Origin.TELEGRAM)
    ev = RecruitingEvent.objects.get(kind=topish.FOUND, candidate=c)
    assert ev.detail == "@sardorbek_b"
    assert any(e["detail"] == "@sardorbek_b" for e in cards.card_detail(c.id)["events"])
    assert topish.state(c.id)["state"] == "found" and topish.ask(c) == "known"
    assert topish.tick(acc) == "nothing"
    assert holat.overview(c)["contacts"]["telegramKnown"] is True


def test_a_candidate_without_a_card_gets_one_and_nobody_found_is_said():
    c = person(phone="+998935556677", card=False)
    other = person(first="Topilmadi", phone="+998935556600")
    topish.ask(c)
    topish.ask(other)
    acc = FakeAccount([{"id": 99, "username": ""}, None])
    assert topish.tick(acc) == "found"
    card = CandidateCard.objects.get(candidate=c)
    assert card.telegram_user_id == 99 and card.origin == Origin.TELEGRAM and card.retain_until is not None
    assert topish.tick(acc) == "gap"                               # GAP_SECONDS between two lookups
    later = records.now() + timedelta(seconds=topish.GAP_SECONDS + 1)
    assert topish.tick(acc, moment=later) == "not_found"
    assert topish.state(other.id)["state"] == "not_found"
    for e in RecruitingEvent.objects.filter(kind__in=topish.KINDS):
        assert "5556677" not in e.detail and "5556600" not in e.detail


def test_a_refusal_or_flood_is_skipped_quietly_and_pauses_the_lookups(monkeypatch):
    class FloodWait(Exception):
        code, seconds = 420, 7200
    a, b = person(phone="+998901000001"), person(first="Ikkinchi", phone="+998901000002")
    topish.ask(a)
    topish.ask(b)
    acc = FakeAccount([FloodWait(), {"id": 1, "username": "x_user"}])
    assert topish.tick(acc) == "skipped"
    assert RecruitingEvent.objects.get(kind=topish.SKIPPED).detail == "flood 7200"
    assert topish.state(a.id)["state"] == "skipped"
    an_hour_later = records.now() + timedelta(seconds=topish.PAUSE_SECONDS + 5)
    assert topish.tick(acc, moment=an_hour_later) == "paused"       # the flood wait is longer than the pause
    two_hours_later = records.now() + timedelta(seconds=7300)
    assert topish.tick(acc, moment=two_hours_later) == "found"
    assert CandidateCard.objects.get(candidate=b).telegram_username == "x_user"


def test_the_day_has_a_limit(monkeypatch):
    monkeypatch.setenv(topish.PER_DAY_ENV, "2")
    people = [person(first=f"N{i}", phone=f"+99890200000{i}") for i in range(3)]
    for p in people:
        topish.ask(p)
    acc = FakeAccount([None, None, None])
    moment = records.now()
    assert topish.tick(acc, moment=moment) == "not_found"
    assert topish.tick(acc, moment=moment + timedelta(minutes=2)) == "not_found"
    assert topish.tick(acc, moment=moment + timedelta(minutes=4)) == "limit"
    assert len(acc.asked) == 2
    monkeypatch.setenv(topish.PER_DAY_ENV, "500")
    assert topish.per_day() == topish.HARD_PER_DAY
    monkeypatch.delenv(topish.PER_DAY_ENV)
    assert topish.per_day() == topish.DEFAULT_PER_DAY


def test_no_account_does_nothing_and_a_known_telegram_closes_the_request():
    c = person(phone="+998901000003")
    topish.ask(c)
    assert topish.tick(None) == "no account"
    CandidateCard.objects.filter(candidate=c).update(telegram_username="already_here")
    acc = FakeAccount([])
    assert topish.tick(acc) == "nothing" and acc.asked == []
    assert topish.state(c.id)["state"] == "closed"


def test_the_cabinets_first_message_asks_for_the_telegram_when_only_a_phone_is_known():
    c = person(phone="+998901000004")
    account("hr_edit", "hr.recruitment.view", "hr.recruitment.edit")
    r = post(browser("hr_edit"), f"cards/{c.id}/draft")
    assert r.status_code == 409 and r.json()["code"] == "lookup_asked", r.content
    assert topish.state(c.id)["state"] == "asked"


# ------------------------------------------------------------------ the real account's import → read → delete

class FakeClient:
    def __init__(self, contacts=(), found=()):
        self.contacts, self.found, self.calls = list(contacts), list(found), []

    def __call__(self, request):
        self.calls.append(request)
        name = type(request).__name__
        if name == "GetContactsRequest":
            return types.SimpleNamespace(users=self.contacts)
        if name == "ImportContactsRequest":
            return types.SimpleNamespace(users=self.found, imported=[])
        return True


@pytest.fixture
def fake_telethon(monkeypatch):
    def request(name):
        return type(name, (), {"__init__": lambda self, *a, **kw: setattr(self, "args", (a, kw))})
    contacts = types.ModuleType("telethon.tl.functions.contacts")
    for name in ("GetContactsRequest", "ImportContactsRequest", "DeleteContactsRequest"):
        setattr(contacts, name, request(name))
    tl_types = types.ModuleType("telethon.tl.types")
    tl_types.InputPhoneContact = request("InputPhoneContact")
    for mod in ("telethon", "telethon.tl", "telethon.tl.functions"):
        monkeypatch.setitem(sys.modules, mod, types.ModuleType(mod))
    monkeypatch.setitem(sys.modules, "telethon.tl.functions.contacts", contacts)
    monkeypatch.setitem(sys.modules, "telethon.tl.types", tl_types)


def _account(client):
    acc = TelethonAccount.__new__(TelethonAccount)
    acc.client = client
    return acc


def test_the_account_imports_reads_and_deletes_the_contact(fake_telethon):
    user = types.SimpleNamespace(id=777, username="topildi", phone="998901234567")
    client = FakeClient(found=[user])
    assert _account(client).find_by_phone("+998901234567") == {"id": 777, "username": "topildi"}
    names = [type(r).__name__ for r in client.calls]
    assert names == ["GetContactsRequest", "ImportContactsRequest", "DeleteContactsRequest"]
    imported = client.calls[1].args[0][0][0]
    assert imported.args[1]["phone"] == "+998901234567" and imported.args[1]["first_name"] == "Nomzod"
    assert client.calls[2].args[1]["id"] == [user]


def test_an_own_contact_is_only_read_never_imported_over_or_deleted(fake_telethon):
    mine = types.SimpleNamespace(id=555, username="dost", phone="998901234567")
    client = FakeClient(contacts=[mine])
    assert _account(client).find_by_phone("+998 90 123 45 67") == {"id": 555, "username": "dost"}
    assert [type(r).__name__ for r in client.calls] == ["GetContactsRequest"]


def test_nobody_by_that_number_deletes_nothing(fake_telethon):
    client = FakeClient()
    assert _account(client).find_by_phone("+998901234567") is None
    assert [type(r).__name__ for r in client.calls] == ["GetContactsRequest", "ImportContactsRequest"]


def test_the_drawers_live_answer_carries_the_first_messages_and_takes_the_candidates_key():
    c = person(phone="+998901112255", origin=Origin.TELEGRAM, username="birinchi_x", uid=5601)
    contact = outreach._contact(c.card)
    OutreachMessage.objects.create(candidate=c, contact=contact, text="Salom, vakansiya bor", status=OutreachStatus.SENT,
                                   sent_at=records.now())
    out = cards.live(str(c.id))
    assert out["origin"] == Origin.TELEGRAM and [m["text"] for m in out["outreach"]] == ["Salom, vakansiya bor"]
    Candidate.objects.filter(id=c.id).update(legacy_id="cand-legacy-7")
    assert cards.live("cand-legacy-7")["id"] == c.id
