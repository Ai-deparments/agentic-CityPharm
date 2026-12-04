"""A company's HR bot with `candidates: false` on its main front (2026-11-26: candidates are taken only by the recruiter
through the company Telegram account, never by the bot): a stranger who writes to the bot or presses an old interview
button gets no interview, reaches no agent, leaves no candidate, bot chat or interview behind, and hears only the polite
«your request reached the company» note, at most once a day. Every name and id here is invented."""

from __future__ import annotations

import pytest

from hrapp.apps.hr.recruitment.models import Candidate
from hrapp.apps.hr.recruitment.yollash_models import BotChat, InterviewSession
from hrapp.catalog import load_catalog
from hrapp.onboard import finalize
from hrapp.resolver import resolve
from hrapp.runtime.telegram import TelegramGateway
from hrapp.schema import CompanyConfig
from test_permissions import MARKET, OWNER, PEOPLE, company

STRANGER = {"id": 900_777, "is_bot": False, "first_name": "Begona", "username": "begona_odam", "language_code": "uz"}
FRONT = {"main": {"type": "telegram", "label": "HR bot", "entry": "hr", "reach": ["hr"], "candidates": False}}


def update(uid, text):
    return {"update_id": uid, "message": {"message_id": uid, "chat": {"id": STRANGER["id"], "type": "private"},
                                          "from": STRANGER, "text": text}}


def press(uid, data):
    return {"update_id": uid, "callback_query": {"id": f"q{uid}", "from": STRANGER, "data": data,
                                                 "message": {"message_id": 1, "chat": {"id": STRANGER["id"],
                                                                                       "type": "private"}}}}


@pytest.mark.django_db       # first: the session's test database exists before the company's Store below needs it
def test_the_plan_keeps_candidates_off_on_the_main_front():
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Namuna HR", "industry_pack": "general"}}, cat)
    cfg["people"], cfg["fronts"] = PEOPLE, FRONT
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    assert not plan.fronts["main"].get("candidates")


def test_a_stranger_gets_no_interview_no_agent_no_record_only_the_polite_note_once(tmp_path):
    api, engine, _ = company(tmp_path, fronts=FRONT)
    sent = []
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api, front="main")
    gw.me = {"username": "namuna_hr_bot"}
    gw.call = lambda method, **p: sent.append((method, p.get("text"))) or {"message_id": 1}
    assert gw.candidates is None                                        # the runtime takes candidates only when on
    assert not gw._for_candidates(update(1, "/start"))
    gw.handle_updates([update(1, "/start"), update(2, "Ishga kirmoqchiman, vakansiya bormi?"), press(3, "c:ok:uz")],
                      wait=True)
    texts = [t for m, t in sent if m == "sendMessage" and t]
    assert len(texts) == 1 and texts[0].startswith("Salom!")           # the access note, once (once a day)
    assert not engine.llm.calls                                         # no agent was asked
    with engine.store.using():
        assert Candidate.objects.count() == 0 and BotChat.objects.count() == 0 and InterviewSession.objects.count() == 0
    sent.clear()
    gw.handle_updates([update(4, "Salom, rezyume yuboraymi?")], wait=True)
    assert not [t for m, t in sent if m == "sendMessage" and t]         # the same day: silence
    assert not engine.llm.calls
