"""«Rekruter jonli» (yollash/live.py, live_views.py): the snapshot by stage within the candidates section's rights and
without a phone or a Telegram identity; emit → NOTIFY → the page's server-sent events; emit never fails a conversation.
Every name here is invented."""

from __future__ import annotations

import json

import psycopg
import pytest

from hrapp.apps.hr.access import HrCaller
from hrapp.apps.hr.recruitment.models import Candidate
from hrapp.apps.hr.recruitment.yollash import dialog, live, live_views, records
from hrapp.apps.hr.recruitment.yollash_models import (BotChat, CandidateCard, InterviewInvite, InterviewSession,
                                                        OutreachContact, OutreachMessage, Origin)

from test_recruitment import _fresh_throttle, account, browser, employee, new_candidate, new_job  # noqa: F401

API = "/api/hr/recruitment/"
PHONE, TG_ID, USERNAME = "+998901234567", 777000111, "jasur_secret"


def _card(cand_id: int, origin=Origin.BOT, tg=TG_ID) -> CandidateCard:
    return CandidateCard.objects.create(candidate_id=cand_id, origin=origin, telegram_user_id=tg,
                                        telegram_username=USERNAME)


def _session(cand_id: int, status="ACTIVE", position=2, total=7) -> InterviewSession:
    return InterviewSession.objects.create(candidate_id=cand_id, status=status, position=position,
                                           questions=[{"uz": f"Savol {i}"} for i in range(total)],
                                           started_at=records.now())


@pytest.fixture
def team(db):
    editor_user = account("hr_editor", "hr.recruitment.view", "hr.recruitment.edit")
    editor = browser("hr_editor")
    member = employee("emp-007", "Jamshid", "Sinovchi", account("teammate", "hr.pages"))
    employee("emp-008", "Chet", "Odam", account("outsider", "hr.pages"))
    mine = new_job(editor, title="Kassir", hiringTeamIds=[member.id])
    other = new_job(editor, title="Dizayner")
    a = new_candidate(editor, mine, firstName="Jasur", lastName="Pulatov", phone=PHONE)          # in the conversation
    b = new_candidate(editor, other, firstName="Dilnoza", lastName="Karimova", email="d@example.uz")  # waits for HR
    c = new_candidate(editor, other, firstName="Bekzod", lastName="Aliyev", email="b@example.uz")    # invited
    d = new_candidate(editor, other, firstName="Malika", lastName="", email="m@example.uz")          # waits for a reply
    for x in (a, b, c):
        _card(x["id"], tg=TG_ID + x["id"])
    _card(d["id"], Origin.TELEGRAM, tg=TG_ID + d["id"])
    _session(a["id"])
    _session(b["id"], status="DONE", position=7)
    _session(c["id"], status="DONE", position=7)
    InterviewInvite.objects.create(candidate_id=c["id"], status="SENT", sent_at=records.now())
    contact = OutreachContact.objects.create(key="k-malika", candidate_id=d["id"])
    OutreachMessage.objects.create(candidate_id=d["id"], contact=contact, text="Salom", status="SENT", sent_at=records.now())
    BotChat.objects.create(telegram_user_id=TG_ID + a["id"], chat_id=TG_ID + a["id"], consent_at=records.now(),
                           candidate_id=a["id"], data={"talk": [
                               dialog.turn(dialog.BOT, "Qayerda ishlagansiz?"),
                               dialog.turn(dialog.PERSON, f"Chilonzorda, raqamim {PHONE}, @{USERNAME} ga yozing")]})
    records.event("bot.interview_done", candidate=Candidate.objects.get(id=b["id"]))
    return {"editor": editor, "editor_user": editor_user, "member": member,
            "ids": {"a": a["id"], "b": b["id"], "c": c["id"], "d": d["id"]}}


def test_the_snapshot_draws_each_candidate_in_its_stage_without_a_phone_or_telegram(team):
    r = team["editor"].get(API + "live")
    assert r.status_code == 200, r.content
    body = r.json()
    ids = team["ids"]
    sector = {n["id"]: n["sector"] for n in body["nodes"]}
    assert sector == {ids["a"]: "talk", ids["b"]: "hr", ids["c"]: "invited", ids["d"]: "waiting"}
    jasur = next(n for n in body["nodes"] if n["id"] == ids["a"])
    assert (jasur["name"], jasur["job"], jasur["q"], jasur["of"]) == ("Jasur P.", "Kassir", 2, 7)
    assert body["counts"] == {"talk": 1, "waiting": 1, "hr": 1, "invited": 1}
    assert [f["kind"] for f in body["feed"]] == ["bot.interview_done"]
    raw = r.content.decode()
    for secret in (PHONE, "901234567", USERNAME, str(TG_ID), "Pulatov", "@example.uz"):
        assert secret not in raw, secret

    panel = team["editor"].get(API + f"live/{ids['a']}")
    assert panel.status_code == 200
    text = panel.content.decode()
    assert "Chilonzorda" in text and PHONE not in text and "901234567" not in text and USERNAME not in text
    assert str(TG_ID) not in text
    assert [line["by"] for line in panel.json()["lines"]] == ["bot", "person"]


def test_the_feed_is_newest_first_whatever_order_the_events_were_written_in(team):
    from datetime import timedelta
    from hrapp.apps.hr.recruitment.yollash_models import RecruitingEvent
    ids = team["ids"]
    base = records.now()
    RecruitingEvent.objects.all().delete()
    for minutes, kind, who in ((120, "invite.sent", "c"), (30, "outreach.sent", "d"), (60, "bot.interview_done", "b"),
                               (5, "bot.applied", "a"), (90, "outreach.sent", "d")):
        e = records.event(kind, candidate=Candidate.objects.get(id=ids[who]))
        RecruitingEvent.objects.filter(id=e.id).update(at=base - timedelta(minutes=minutes))
    feed = team["editor"].get(API + "live").json()["feed"]
    stamps = [f["at"] for f in feed]
    assert len(stamps) == 5 and stamps == sorted(stamps, reverse=True)
    assert [f["kind"] for f in feed][0] == "bot.applied"


def test_a_hiring_team_member_sees_only_their_vacancy_and_others_nothing(team):
    ids = team["ids"]
    teammate = browser("teammate")
    body = teammate.get(API + "live").json()
    assert [n["id"] for n in body["nodes"]] == [ids["a"]]
    assert body["feed"] == []
    assert teammate.get(API + f"live/{ids['b']}").status_code == 404
    assert teammate.get(API + f"live/{ids['a']}").status_code == 200
    outsider = browser("outsider")
    for path in ("live", f"live/{ids['a']}", "live/stream"):
        assert outsider.get(API + path).status_code == 403, path
    assert browser().get(API + "live").status_code == 401


def test_a_team_members_stream_hears_only_their_candidates(team):
    ids = team["ids"]
    seeing = live_views.Visibility(HrCaller(None, team["member"], "SELF", False), False, "default")
    assert seeing.sees(ids["a"]) and not seeing.sees(ids["b"]) and not seeing.sees(None)
    assert live_views.Visibility(HrCaller(None, None, "ALL", False), True, "default").sees(None)


def test_the_payload_is_small_and_names_nobody():
    body = live.payload({"k": "typing", "c": 5, "q": 3, "of": 7, "at": 1.0})
    data = json.loads(body)
    assert set(data) == {"k", "c", "q", "of", "at", "t", "way", "eph"} and data["eph"] is True
    assert len(body.encode()) <= live.LIMIT
    assert live.read(body)["c"] == 5 and live.read("{bad") is None and live.read('{"k": "nope"}') is None
    assert live_views.mask(f"tel {PHONE}, @{USERNAME}, a@b.uz, https://t.me/x") == "tel •••, @•••, •••, •••"


def test_emit_never_fails_without_a_database(monkeypatch):
    monkeypatch.setenv("HR_LIVE", "on")

    def down(alias="default"):
        raise psycopg.OperationalError("no database")
    monkeypatch.setattr(live, "connect", down)
    live._sender().down_until.clear()
    live.emit("typing", chat=1)                      # no candidate known, no database: dropped quietly
    live.emit("graded", candidate="x", q=None)       # a bad id: dropped quietly
    live.emit("nope", candidate=1)                   # an unknown kind
    live.emit("sent")                                # about nobody
    assert live.flush(5)
    monkeypatch.setenv("HR_LIVE", "off")
    live.emit("sent", candidate=1)
    live._sender().down_until.clear()


@pytest.mark.django_db(transaction=True)
def test_emit_reaches_the_pages_stream_through_notify(monkeypatch):
    from django.db import connections
    monkeypatch.setenv("HR_LIVE", "on")
    live._sender().down_until.clear()
    account("hr_live", "hr.recruitment.view")
    client = browser("hr_live")
    response = client.get(API + "live/stream")
    assert response.status_code == 200 and response["Content-Type"].startswith("text/event-stream")
    chunks = iter(response.streaming_content)
    try:
        first = next(chunks).decode()
        assert "retry: 10000" in first and '"hello"' in first
        live.emit("graded", candidate=4242, q=3, of=7)
        assert live.flush(5)
        got = next(chunks).decode()
        event = json.loads(got.split("data: ", 1)[1])
        assert (event["type"], event["k"], event["c"], event["q"], event["of"]) == ("live", "graded", 4242, 3, 7)
        assert event["way"] == "" and event["t"] == "Javob baholandi"

        # a call site that knows only the Telegram chat: the sender finds its candidate; the chat id never leaves
        cand = Candidate.objects.create(first_name="Jasur", last_name="", applied_at=records.now().date(),
                                        stage=records.applied_stage())
        BotChat.objects.create(telegram_user_id=TG_ID, chat_id=TG_ID, consent_at=records.now(), candidate=cand)
        live.emit("typing", chat=TG_ID)
        assert live.flush(5)
        got = next(chunks).decode()
        assert str(TG_ID) not in got
        assert json.loads(got.split("data: ", 1)[1])["c"] == cand.id
    finally:
        response.close()
        live.close()
        for connection in connections.all():
            connection.close()
