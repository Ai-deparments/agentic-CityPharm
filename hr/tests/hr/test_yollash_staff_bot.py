"""The candidate bot is the ONLY door for strangers (decisions/018): the staff bots — the main one and HR's own — answer a
stranger who wants a job exactly as before (one notice, no agent, no candidate made), and a candidate bot whose token
is also a staff bot's is never started. Every name here is invented."""

from __future__ import annotations

from hrapp.apps.hr.recruitment.yollash import runner
from hrapp.apps.hr.recruitment.yollash_models import BotChat, CandidateCard
from hrapp.runtime.telegram import TelegramGateway
from test_permissions import OWNER, company

STRANGER = {"id": 900_123, "is_bot": False, "first_name": "Kimdir", "username": "kimdir", "language_code": "uz"}


def dm(gw, text):
    return gw.route({"message_id": 3, "chat": {"id": STRANGER["id"], "type": "private"}, "from": STRANGER, "text": text})


def test_a_stranger_who_wants_a_job_gets_nothing_from_a_staff_bot(tmp_path):
    api, engine, _ = company(tmp_path, fronts={"hr": {"type": "telegram", "token_env": "HR_BOT_TOKEN", "entry": "hr"}})
    for front in ("main", "hr"):
        gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api, front=front)
        gw.me, gw.call = {"username": f"{front}_bot"}, (lambda method, **p: {"message_id": 1})
        engine.store.execute("DELETE FROM telegram_contacts")            # each bot's first notice, as for a new person
        assert dm(gw, "/start ishga").startswith("Salom!")                 # the one notice that a request arrived
        assert dm(gw, "Ishga kirmoqchiman, vakansiya bormi?") is None
        assert "yaroqsiz" in dm(gw, "/start emp_notarealtoken")            # a wrong staff link: refused as before
    assert not engine.llm.calls                                           # no agent was asked
    with engine.store.using():
        assert engine.store.manager(BotChat).count() == 0 and engine.store.manager(CandidateCard).count() == 0


def test_a_candidate_bot_sharing_a_staff_token_is_never_started(monkeypatch):
    monkeypatch.setenv("HR_CANDIDATE_BOT_TOKEN", "123:same")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:same")
    fronts = {"main": {"type": "telegram", "token_env": "TELEGRAM_BOT_TOKEN"}}
    no_hr = type("E", (), {"agents": {}, "org": {}})()
    assert runner.start(no_hr, fronts) == []
    assert runner.staff_tokens(fronts) == {"123:same"}
    monkeypatch.setenv("HR_CANDIDATE_BOT_TOKEN", "")
    assert runner.start(no_hr, fronts) == []                              # no token: no bot; no recruiter: no outbound
